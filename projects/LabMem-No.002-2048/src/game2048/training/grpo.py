"""GRPO for a stateless 2048 policy, built on an Unsloth model.

Why a custom loop instead of ``trl.GRPOTrainer``: TRL's environment API is
tool-call based and would require the model to emit function calls.  Our policy
answers one letter per board, so the natural formulation is:

  * a *group* = G rollouts that start from the same board,
  * each rollout is an episode of H moves,
  * the policy is stateless (it only sees the current board),
  * the GRPO advantage is computed from episode returns inside the group.

Because the policy is stateless, every turn is an independent forward pass and
no KV cache / conversation history is needed.  That is what makes long
episodes affordable on a 10 GB GPU.
"""

from __future__ import annotations

import json
import math
import os
import random
import time
from collections import defaultdict
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Sequence

import torch
import torch.nn.functional as F

from ..engine import ACTIONS, Board, Game2048, empty_cells, is_game_over, max_tile, tile_counts
from ..heuristics import potential
from ..modeling import (
    action_entropy,
    action_token_ids,
    masked_action_log_probs,
    pad_prompts,
    render_prompt,
    tokenize_prompt,
)


# ---------------------------------------------------------------------------
# Config / data
# ---------------------------------------------------------------------------


@dataclass
class GrpoConfig:
    model_name: str = "unsloth/Qwen3.5-0.8B"
    sft_adapter: str | None = None
    out_dir: Path = Path("outputs/checkpoints/grpo")
    seed: int = 3407

    group_size: int = 8
    prompts_per_iter: int = 4
    horizon: int = 32
    fresh_start_ratio: float = 0.35
    max_seq_length: int = 160

    gamma: float = 0.99
    score_weight: float = 0.01
    potential_weight: float = 0.5
    illegal_penalty: float = 0.5
    terminal_weight: float = 1.0
    win_bonus: float = 2.0
    truncation_bootstrap: float = 0.5

    learning_rate: float = 3e-5
    num_iterations: int = 300
    ppo_epochs: int = 1
    micro_batch_size: int = 16
    clip_eps: float = 0.2
    kl_coef: float = 0.01
    entropy_coef: float = 0.0
    max_grad_norm: float = 1.0
    temperature: float = 1.0
    advantage_mode: str = "step"  # "step" | "episode"

    eval_every: int = 50
    eval_games: int = 5
    eval_max_steps: int = 3000
    save_every: int = 50
    log_every: int = 1
    buffer_size: int = 50_000
    buffer_path: str | None = None


@dataclass
class StepSample:
    prompt_ids: list[int]
    allowed_actions: tuple[str, ...]
    action: str
    token_id: int
    old_logp: float
    entropy: float
    reward: float
    r_score: float
    r_potential: float
    r_illegal: float
    r_terminal: float
    illegal: bool


@dataclass
class Episode:
    env: Game2048
    group: int
    seed: int
    start_max_tile: int
    start_score: int
    samples: list[StepSample] = field(default_factory=list)
    total_return: float = 0.0
    advantage: float = 0.0
    truncated: bool = False
    done: bool = False

    @property
    def score_gain(self) -> int:
        return self.env.score - self.start_score

    @property
    def final_max_tile(self) -> int:
        return max(self.env.best_tile, max_tile(self.env.board))

    @property
    def steps(self) -> int:
        return self.env.steps

    @property
    def illegal_moves(self) -> int:
        return self.env.illegal_moves

    @property
    def final_tile_hist(self) -> dict[int, int]:
        return tile_counts(self.env.board)

    @property
    def action_counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for sample in self.samples:
            if not sample.illegal:
                counts[sample.action] = counts.get(sample.action, 0) + 1
        return counts


@dataclass(frozen=True)
class StartState:
    board: Board
    score: int
    steps: int


class StateBuffer:
    """Replay buffer of mid-game boards used as GRPO starting points."""

    def __init__(self, capacity: int = 50_000) -> None:
        self.capacity = capacity
        self._states: list[StartState] = []
        self._seen: set[Board] = set()

    def __len__(self) -> int:
        return len(self._states)

    def add(self, state: StartState) -> None:
        if state.board in self._seen:
            return
        if len(self._states) >= self.capacity:
            # reservoir-style replacement keeps the buffer diverse
            idx = random.randrange(self.capacity)
            self._seen.discard(self._states[idx].board)
            self._states[idx] = state
        else:
            self._states.append(state)
        self._seen.add(state.board)

    def sample(self, rng: random.Random) -> StartState:
        return rng.choice(self._states)

    def load_sft(self, path: Path | str, limit: int | None = None) -> int:
        from ..encoding import parse_board

        path = Path(path)
        if not path.exists():
            return 0
        loaded = 0
        with path.open("r", encoding="utf-8") as fh:
            for line in fh:
                if limit and loaded >= limit:
                    break
                try:
                    rec = json.loads(line)
                    board = parse_board(rec["board"])
                    if empty_cells(board) < 2:
                        continue
                    self.add(StartState(board, int(rec.get("score", 0)), int(rec.get("step", 0))))
                    loaded += 1
                except (json.JSONDecodeError, KeyError, ValueError):
                    continue
        return len(self._states)


# ---------------------------------------------------------------------------
# Policy
# ---------------------------------------------------------------------------


class ActionPolicy:
    def __init__(self, model: Any, tokenizer: Any, max_seq_length: int = 512) -> None:
        self.model = model
        self.tokenizer = tokenizer
        self.max_seq_length = max_seq_length
        self.device = next(model.parameters()).device
        self.action_ids = action_token_ids(tokenizer)
        self.allowed_all = list(self.action_ids.values())
        self.pad_id = tokenizer.pad_token_id if tokenizer.pad_token_id is not None else tokenizer.eos_token_id

    def _batch_prompts(self, states: Sequence[tuple[Board, int, int]]) -> tuple[torch.Tensor, torch.Tensor, list[list[int]]]:
        prompt_ids = [
            tokenize_prompt(
                self.tokenizer,
                render_prompt(self.tokenizer, board, score=score, steps=steps, include_legal=True),
            )
            for board, score, steps in states
        ]
        ids, mask = pad_prompts(prompt_ids, self.pad_id, pad_to=self.max_seq_length)
        return ids.to(self.device), mask.to(self.device), prompt_ids

    def _last_logits(self, ids: torch.Tensor, mask: torch.Tensor) -> torch.Tensor:
        outputs = self.model(input_ids=ids, attention_mask=mask, use_cache=False)
        logits = outputs.logits
        last = mask.sum(dim=1) - 1
        rows = torch.arange(ids.shape[0], device=ids.device)
        return logits[rows, last]

    @torch.inference_mode()
    def act_batch(
        self,
        states: Sequence[tuple[Board, int, int]],
        legal: Sequence[tuple[str, ...]],
        sample: bool = True,
        temperature: float = 1.0,
    ) -> list[dict[str, Any]]:
        ids, mask, prompt_ids = self._batch_prompts(states)
        logits = self._last_logits(ids, mask)
        results: list[dict[str, Any]] = []
        for row, (legal_actions, prompt) in enumerate(zip(legal, prompt_ids)):
            actions = tuple(a for a in legal_actions if a in self.action_ids) or ACTIONS
            allowed = [self.action_ids[a] for a in actions]
            logp = masked_action_log_probs(logits[row], allowed) / max(temperature, 1e-6)
            logp = torch.log_softmax(logp, dim=-1)
            if sample:
                choice = torch.multinomial(logp.exp(), 1).item()
            else:
                choice = int(torch.argmax(logp).item())
            results.append(
                {
                    "action": actions[choice],
                    "token_id": allowed[choice],
                    "logp": float(logp[choice].item()),
                    "entropy": float(action_entropy(logp).item()),
                    "prompt_ids": prompt,
                    "allowed_actions": actions,
                    "action_logps": {a: float(p) for a, p in zip(actions, logp.exp().tolist())},
                }
            )
        return results

    def logprob_batch(
        self,
        prompt_ids: Sequence[Sequence[int]],
        allowed_actions: Sequence[Sequence[str]],
        actions: Sequence[str],
        temperature: float = 1.0,
    ) -> torch.Tensor:
        ids, mask = pad_prompts(prompt_ids, self.pad_id, pad_to=self.max_seq_length)
        ids, mask = ids.to(self.device), mask.to(self.device)
        logits = self._last_logits(ids, mask)
        values = []
        for row, (allowed, action) in enumerate(zip(allowed_actions, actions)):
            ids_allowed = [self.action_ids[a] for a in allowed]
            logp = masked_action_log_probs(logits[row], ids_allowed) / max(temperature, 1e-6)
            logp = torch.log_softmax(logp, dim=-1)
            values.append(logp[list(allowed).index(action)])
        return torch.stack(values)

    @contextmanager
    def adapter(self, name: str | None):
        if name is None:
            yield
            return
        previous = self.model.active_adapter
        self.model.set_adapter(name)
        try:
            yield
        finally:
            self.model.set_adapter(previous)

    def save(self, path: Path | str) -> None:
        path = Path(path)
        path.mkdir(parents=True, exist_ok=True)
        self.model.save_pretrained(str(path))
        self.tokenizer.save_pretrained(str(path))


# ---------------------------------------------------------------------------
# Rollout
# ---------------------------------------------------------------------------


def make_start_state(rng: random.Random) -> StartState:
    game = Game2048(seed=rng.randrange(2**31))
    return StartState(game.board, 0, 0)


def build_episodes(
    starts: Sequence[StartState],
    group_size: int,
    rng: random.Random,
    cfg: GrpoConfig,
) -> list[Episode]:
    episodes: list[Episode] = []
    for group, start in enumerate(starts):
        for _ in range(group_size):
            seed = rng.randrange(2**31)
            env = Game2048(seed=seed, max_steps=None, illegal_penalty=cfg.illegal_penalty)
            env.board = start.board
            env.score = start.score
            env.steps = start.steps
            env.best_tile = max_tile(start.board)
            env.illegal_moves = 0
            env.consecutive_illegal = 0
            env.done = is_game_over(start.board)
            env.rng.seed(seed)
            episodes.append(
                Episode(
                    env=env,
                    group=group,
                    seed=seed,
                    start_max_tile=max_tile(start.board),
                    start_score=start.score,
                )
            )
    return episodes


def collect_rollouts(
    policy: ActionPolicy,
    episodes: list[Episode],
    cfg: GrpoConfig,
    buffer: StateBuffer | None = None,
) -> None:
    for t in range(cfg.horizon):
        active = [ep for ep in episodes if not ep.done]
        if not active:
            break
        # Always forward the full group, even for finished episodes.  A
        # shrinking batch would invalidate the compiled graph and cost far more
        # than the wasted forward passes.
        states = [(ep.env.board, ep.env.score, ep.env.steps) for ep in episodes]
        legal = [
            ep.env.legal_actions if not ep.done else ACTIONS
            for ep in episodes
        ]
        outputs = policy.act_batch(states, legal, sample=True, temperature=cfg.temperature)

        for ep, out in zip(episodes, outputs):
            if ep.done:
                continue
            before = potential(ep.env.board)
            result = ep.env.step(out["action"])
            after = potential(ep.env.board)

            r_score = cfg.score_weight * result.info.gained
            r_pot = cfg.potential_weight * (cfg.gamma * after - before)
            r_ill = -cfg.illegal_penalty if result.info.illegal else 0.0

            natural_end = result.done and is_game_over(ep.env.board)
            r_term = 0.0
            if natural_end:
                r_term = cfg.terminal_weight * (ep.env.best_tile / 2048.0)
                if ep.env.best_tile >= 2048:
                    r_term += cfg.win_bonus
            elif t == cfg.horizon - 1 or result.done:
                ep.truncated = not natural_end
                r_term = cfg.truncation_bootstrap * after

            reward = r_score + r_pot + r_ill + r_term
            ep.samples.append(
                StepSample(
                    prompt_ids=out["prompt_ids"],
                    allowed_actions=tuple(out["allowed_actions"]),
                    action=out["action"],
                    token_id=out["token_id"],
                    old_logp=out["logp"],
                    entropy=out["entropy"],
                    reward=reward,
                    r_score=r_score,
                    r_potential=r_pot,
                    r_illegal=r_ill,
                    r_terminal=r_term,
                    illegal=result.info.illegal,
                )
            )
            ep.total_return += reward
            if result.done or t == cfg.horizon - 1:
                ep.done = True

        if buffer is not None and t % 4 == 0:
            for ep in active:
                if 8 <= ep.env.steps <= 600 and empty_cells(ep.env.board) >= 3:
                    buffer.add(StartState(ep.env.board, ep.env.score, ep.env.steps))


# ---------------------------------------------------------------------------
# Advantages
# ---------------------------------------------------------------------------


def compute_advantages(episodes: list[Episode], cfg: GrpoConfig) -> None:
    groups: dict[int, list[Episode]] = defaultdict(list)
    for ep in episodes:
        groups[ep.group].append(ep)

    if cfg.advantage_mode == "episode":
        for eps in groups.values():
            returns = torch.tensor([e.total_return for e in eps], dtype=torch.float32)
            mean = returns.mean()
            std = returns.std(unbiased=False).clamp_min(1e-4)
            for ep, value in zip(eps, ((returns - mean) / std).tolist()):
                ep.advantage = value
        for ep in episodes:
            for sample in ep.samples:
                setattr(sample, "advantage", ep.advantage)
        return

    # step-wise return-to-go, normalised per group at each time index
    max_len = max((len(e.samples) for e in episodes), default=0)
    for t in range(max_len):
        for eps in groups.values():
            members = [e for e in eps if len(e.samples) > t]
            if not members:
                continue
            g_values = [
                sum((cfg.gamma ** (k - t)) * e.samples[k].reward for k in range(t, len(e.samples)))
                for e in members
            ]
            tensor = torch.tensor(g_values, dtype=torch.float32)
            mean = tensor.mean()
            std = tensor.std(unbiased=False).clamp_min(1e-4)
            adv = ((tensor - mean) / std).tolist()
            for ep, value in zip(members, adv):
                setattr(ep.samples[t], "advantage", value)


# ---------------------------------------------------------------------------
# Update
# ---------------------------------------------------------------------------


def _sample_advantage(sample: StepSample) -> float:
    return float(getattr(sample, "advantage", 0.0))


def grpo_update(
    policy: ActionPolicy,
    episodes: list[Episode],
    optimizer: torch.optim.Optimizer,
    scheduler: torch.optim.lr_scheduler.LRScheduler,
    cfg: GrpoConfig,
    ref_adapter: str | None,
    rng: random.Random,
) -> dict[str, float]:
    samples = [s for ep in episodes for s in ep.samples]
    if not samples:
        return {
            "loss": 0.0, "policy_loss": 0.0, "kl": 0.0,
            "clip_frac": 0.0, "grad_norm": 0.0, "dropped": 0,
        }

    # Keep every micro-batch the same shape, otherwise Unsloth's compiled graph
    # is invalidated and a 0.5 s step becomes tens of seconds.
    rng.shuffle(samples)
    mb = cfg.micro_batch_size
    usable = (len(samples) // mb) * mb or len(samples)
    dropped = len(samples) - usable
    samples = samples[:usable]

    prompt_ids = [s.prompt_ids for s in samples]
    allowed = [s.allowed_actions for s in samples]
    actions = [s.action for s in samples]
    rollout_logps = torch.tensor([s.old_logp for s in samples], dtype=torch.float32, device=policy.device)
    advantages = torch.tensor([_sample_advantage(s) for s in samples], dtype=torch.float32, device=policy.device)

    ref_logps: torch.Tensor | None = None
    if ref_adapter is not None and cfg.kl_coef > 0:
        with policy.adapter(ref_adapter), torch.no_grad():
            ref_logps = _logps_in_chunks(policy, prompt_ids, allowed, actions, cfg.temperature)
        if os.environ.get("GRPO_DEBUG"):
            print(
                f"[debug] ref_logp mean={ref_logps.mean().item():.4f} "
                f"std={ref_logps.std().item():.4f} min={ref_logps.min().item():.4f}",
                flush=True,
            )

    probe = None
    if os.environ.get("GRPO_DEBUG"):
        for name, param in policy.model.named_parameters():
            if "language_model" in name and "lora_B" in name and ".default." in name:
                probe = (name, param, param.detach().clone())
                break
        print(
            f"[debug] trainable={sum(p.numel() for p in policy.model.parameters() if p.requires_grad)} "
            f"probe={probe[0] if probe else None} lr0={scheduler.get_last_lr()[0]:.3e}",
            flush=True,
        )

    order = list(range(len(samples)))
    stats = {
        "loss": 0.0, "policy_loss": 0.0, "kl": 0.0,
        "clip_frac": 0.0, "grad_norm": 0.0, "dropped": dropped,
    }
    n_batches = 0
    policy.model.train()

    first_logps: dict[int, torch.Tensor] = {}
    for epoch in range(cfg.ppo_epochs):
        rng.shuffle(order)
        for start in range(0, len(order), cfg.micro_batch_size):
            idx = order[start : start + cfg.micro_batch_size]
            b_prompts = [prompt_ids[i] for i in idx]
            b_allowed = [allowed[i] for i in idx]
            b_actions = [actions[i] for i in idx]
            b_adv = advantages[idx]

            new_logps = policy.logprob_batch(b_prompts, b_allowed, b_actions, cfg.temperature)
            # The rollout forward runs with a different batch size, which shifts
            # bf16/FLA log-probs by ~0.05.  Defining the PPO reference as the
            # first update-time forward removes that numerical mismatch; after
            # epoch 0 the reference is frozen, so later epochs are true PPO.
            if epoch == 0:
                b_old = new_logps.detach()
                for i, value in zip(idx, new_logps.detach()):
                    first_logps[i] = value
            else:
                b_old = torch.stack([first_logps[i] for i in idx])
            if os.environ.get("GRPO_DEBUG") and n_batches == 0:
                print(
                    f"[debug] new_logp mean={new_logps.mean().item():.4f} "
                    f"std={new_logps.std().item():.4f} min={new_logps.min().item():.4f} "
                    f"rollout_mean={rollout_logps[idx].mean().item():.4f} "
                    f"ref_diff_max={(ref_logps[idx] - new_logps).abs().max().item() if ref_logps is not None else -1:.4f}",
                    flush=True,
                )
            ratio = torch.exp(new_logps - b_old)
            unclipped = ratio * b_adv
            clipped = torch.clamp(ratio, 1.0 - cfg.clip_eps, 1.0 + cfg.clip_eps) * b_adv
            policy_loss = -torch.min(unclipped, clipped).mean()

            kl = torch.tensor(0.0, device=policy.device)
            if ref_logps is not None:
                b_ref = ref_logps[idx]
                log_ratio = b_ref - new_logps
                kl = (torch.exp(log_ratio) - log_ratio - 1.0).mean()
            if os.environ.get("GRPO_DEBUG"):
                print(
                    f"[debug] batch {n_batches}: new_min={new_logps.min().item():.3f} "
                    f"new_max={new_logps.max().item():.3f} ratio_max={ratio.max().item():.3f} "
                    f"kl={float(kl):.4f}",
                    flush=True,
                )
            loss = policy_loss + cfg.kl_coef * kl
            loss.backward()

            if (n_batches + 1) % 1 == 0:
                grad_norm = torch.nn.utils.clip_grad_norm_(
                    [p for p in policy.model.parameters() if p.requires_grad], cfg.max_grad_norm
                )
                optimizer.step()
                scheduler.step()
                optimizer.zero_grad(set_to_none=True)
                stats["grad_norm"] = float(grad_norm)
                if os.environ.get("GRPO_DEBUG") and n_batches == 0 and probe is not None:
                    name, param, before = probe
                    print(
                        f"[debug] after step 0: active={policy.model.active_adapter} "
                        f"probe_delta={(param.detach() - before).abs().max().item():.3e} "
                        f"probe_norm={param.detach().norm().item():.3f}",
                        flush=True,
                    )

            stats["loss"] += float(loss.item())
            stats["policy_loss"] += float(policy_loss.item())
            stats["kl"] += float(kl.item())
            stats["clip_frac"] += float((torch.abs(ratio - 1.0) > cfg.clip_eps).float().mean().item())
            n_batches += 1

    for key in stats:
        stats[key] /= max(1, n_batches)
    return stats


@torch.no_grad()
def _logps_in_chunks(
    policy: ActionPolicy,
    prompt_ids: Sequence[Sequence[int]],
    allowed: Sequence[Sequence[str]],
    actions: Sequence[str],
    temperature: float = 1.0,
    chunk: int = 16,
) -> torch.Tensor:
    out = []
    for start in range(0, len(prompt_ids), chunk):
        out.append(
            policy.logprob_batch(
                prompt_ids[start : start + chunk],
                allowed[start : start + chunk],
                actions[start : start + chunk],
                temperature=temperature,
            )
        )
    return torch.cat(out) if out else torch.empty(0)


# ---------------------------------------------------------------------------
# Evaluation agent
# ---------------------------------------------------------------------------


class PolicyAgent:
    """Fast greedy agent that reuses the training forward path."""

    def __init__(self, policy: ActionPolicy, temperature: float = 0.0) -> None:
        self.policy = policy
        self.temperature = temperature
        self.name = "policy"
        self.last_meta: dict[str, Any] = {}

    def choose(self, game: Game2048) -> str:
        out = self.policy.act_batch(
            [(game.board, game.score, game.steps)],
            [game.legal_actions],
            sample=self.temperature > 0,
            temperature=self.temperature or 1.0,
        )[0]
        self.last_meta = {"action_probs": out["action_logps"], "entropy": out["entropy"]}
        return out["action"]


# ---------------------------------------------------------------------------
# Model loading
# ---------------------------------------------------------------------------


def load_policy(cfg: GrpoConfig) -> tuple[ActionPolicy, str | None]:
    from unsloth import FastVisionModel

    source = cfg.sft_adapter or cfg.model_name
    model, tokenizer = FastVisionModel.from_pretrained(
        source,
        max_seq_length=cfg.max_seq_length,
        load_in_4bit=False,
        use_gradient_checkpointing="unsloth",
    )
    if not cfg.sft_adapter:
        model = FastVisionModel.get_peft_model(
            model,
            r=16,
            lora_alpha=32,
            lora_dropout=0.0,
            use_gradient_checkpointing="unsloth",
            random_state=cfg.seed,
        )
    FastVisionModel.for_training(model)

    active_name = model.active_adapter
    ref_adapter: str | None = None
    if cfg.kl_coef > 0 and cfg.sft_adapter:
        try:
            model.load_adapter(cfg.sft_adapter, adapter_name="ref", is_trainable=False)
            for name, param in model.named_parameters():
                if "lora_A.ref" in name or "lora_B.ref" in name:
                    param.requires_grad_(False)
            model.set_adapter(active_name)
            ref_adapter = "ref"
        except Exception as exc:  # noqa: BLE001
            print(f"[grpo] reference adapter unavailable, KL disabled: {exc}", flush=True)
            try:
                model.set_adapter(active_name)
            except Exception:
                pass
    return ActionPolicy(model, tokenizer, cfg.max_seq_length), ref_adapter


def train(cfg: GrpoConfig, sft_data: str | None = None) -> None:
    from ..evaluation.harness import default_seeds, evaluate, save_json
    from .monitor import TrainingMonitor

    torch.manual_seed(cfg.seed)
    rng = random.Random(cfg.seed)
    cfg.out_dir = Path(cfg.out_dir)
    cfg.out_dir.mkdir(parents=True, exist_ok=True)

    policy, ref_adapter = load_policy(cfg)
    trainable = [p for p in policy.model.parameters() if p.requires_grad]
    optimizer = torch.optim.AdamW(trainable, lr=cfg.learning_rate, weight_decay=0.01)
    samples_per_iter = cfg.group_size * cfg.prompts_per_iter * cfg.horizon
    total_steps = max(1, cfg.num_iterations * cfg.ppo_epochs * math.ceil(samples_per_iter / cfg.micro_batch_size))
    warmup_steps = max(1, int(total_steps * 0.03))

    def lr_lambda(step: int) -> float:
        if step < warmup_steps:
            return (step + 1) / warmup_steps
        progress = (step - warmup_steps) / max(1, total_steps - warmup_steps)
        return 0.5 * (1.0 + math.cos(math.pi * min(1.0, progress)))

    scheduler = torch.optim.lr_scheduler.LambdaLR(optimizer, lr_lambda)

    buffer = StateBuffer(cfg.buffer_size)
    sft_data = sft_data or cfg.buffer_path
    if sft_data:
        loaded = buffer.load_sft(sft_data)
        print(f"[grpo] loaded {loaded} starting states from {sft_data}", flush=True)

    monitor = TrainingMonitor(cfg.out_dir / "logs")
    best_eval_score = -math.inf
    try:
        for iteration in range(1, cfg.num_iterations + 1):
            started = time.perf_counter()
            n_prompts = cfg.prompts_per_iter
            starts: list[StartState] = []
            for _ in range(n_prompts):
                if buffer and rng.random() >= cfg.fresh_start_ratio:
                    starts.append(buffer.sample(rng))
                else:
                    starts.append(make_start_state(rng))

            episodes = build_episodes(starts, cfg.group_size, rng, cfg)
            collect_rollouts(policy, episodes, cfg, buffer)
            compute_advantages(episodes, cfg)

            metrics = grpo_update(policy, episodes, optimizer, scheduler, cfg, ref_adapter, rng)
            metrics["lr"] = scheduler.get_last_lr()[0]
            metrics["entropy"] = (
                sum(s.entropy for ep in episodes for s in ep.samples)
                / max(1, sum(len(ep.samples) for ep in episodes))
            )
            tokens = sum(len(s.prompt_ids) + 1 for ep in episodes for s in ep.samples)
            seconds = time.perf_counter() - started
            if iteration % cfg.log_every == 0:
                monitor.log_iteration(
                    iteration, metrics, episodes, len(buffer), seconds, tokens
                )

            if iteration % cfg.eval_every == 0:
                agent = PolicyAgent(policy)
                records, summary = evaluate(
                    agent,
                    games=cfg.eval_games,
                    seeds=default_seeds(cfg.eval_games, offset=777),
                    max_steps=cfg.eval_max_steps,
                    label=f"grpo-it{iteration}",
                )
                summary["iteration"] = iteration
                save_json(cfg.out_dir / f"eval_it{iteration}.json", summary)
                monitor.log_eval(iteration, summary)
                if summary["score_mean"] > best_eval_score:
                    best_eval_score = summary["score_mean"]
                    policy.save(cfg.out_dir / "best")
                    print(f"[grpo] new best eval score {best_eval_score:.1f}", flush=True)

            if iteration % cfg.save_every == 0:
                policy.save(cfg.out_dir / f"checkpoint-{iteration}")

            if monitor.should_stop():
                print(f"[grpo] stopping: {monitor.stop_reason}", flush=True)
                break
    finally:
        policy.save(cfg.out_dir / "last")
        monitor.close()
