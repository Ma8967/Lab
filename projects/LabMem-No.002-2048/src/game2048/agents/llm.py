"""Inference-time agent backed by a local HF/Unsloth model."""

from __future__ import annotations

import time
from typing import Any

import torch
from transformers import LogitsProcessor

from ..augment import transform_action, transform_board, transform_legal
from ..engine import ACTIONS, Game2048
from ..encoding import parse_action
from ..modeling import action_token_ids, action_entropy, render_prompt


class ActionMask(LogitsProcessor):
    """Restrict the first generated token to the four action tokens."""

    def __init__(self, allowed_ids: list[int]) -> None:
        self.allowed = torch.tensor(sorted(set(allowed_ids)), dtype=torch.long)
        self.allowed_set = set(allowed_ids)

    def __call__(self, input_ids: torch.Tensor, scores: torch.Tensor) -> torch.Tensor:
        allowed = self.allowed.to(scores.device)
        masked = torch.full_like(scores, float("-inf"))
        masked[:, allowed] = scores[:, allowed]
        return masked


class LocalLLMAgent:
    def __init__(
        self,
        model: Any,
        tokenizer: Any,
        temperature: float = 0.0,
        include_legal: bool = True,
        constrain: bool = True,
        max_new_tokens: int = 1,
        symmetry_ensemble: bool = False,
        system_prompt: str | None = None,
        user_template: str | None = None,
    ) -> None:
        self.model = model
        self.tokenizer = tokenizer
        self.temperature = temperature
        self.include_legal = include_legal
        self.constrain = constrain
        self.max_new_tokens = max_new_tokens
        self.symmetry_ensemble = symmetry_ensemble
        # None keeps the training defaults; "" drops the system message.
        self.system_prompt = system_prompt
        self.user_template = user_template
        self.name = "local-llm"
        self.last_meta: dict[str, Any] = {}
        self.action_ids = action_token_ids(tokenizer)
        self.id_to_action = {v: k for k, v in self.action_ids.items()}
        self.allowed_ids = list(self.action_ids.values())
        self._device = next(model.parameters()).device
        self._pad_id = tokenizer.pad_token_id if tokenizer.pad_token_id is not None else tokenizer.eos_token_id

    @torch.no_grad()
    def _action_probs(self, board, legal_actions, score: int, steps: int) -> dict[str, float]:
        prompt = render_prompt(
            self.tokenizer,
            board,
            score=score,
            steps=steps,
            include_legal=self.include_legal,
            legal=legal_actions,
            system_prompt=self.system_prompt,
            user_template=self.user_template,
        )
        inputs = self.tokenizer(text=prompt, return_tensors="pt", add_special_tokens=False)
        inputs = {k: v.to(self._device) for k, v in inputs.items()}
        logits = self.model(**inputs, use_cache=False).logits[0, -1]
        ids = [self.action_ids[a] for a in legal_actions]
        logp = torch.log_softmax(logits[ids].float(), dim=-1)
        return {a: float(p) for a, p in zip(legal_actions, logp.exp().tolist())}

    def _ensemble_action(self, game: Game2048, legal: tuple[str, ...]) -> tuple[str, dict[str, float]]:
        avg = {a: 0.0 for a in ACTIONS}
        for k in range(8):
            board_k = transform_board(game.board, k)
            legal_k = transform_legal(legal, k)
            probs_k = self._action_probs(board_k, legal_k, game.score, game.steps)
            for action in legal:
                avg[action] += probs_k.get(transform_action(action, k), 0.0)
        avg = {a: v / 8.0 for a, v in avg.items()}
        if self.temperature > 0:
            probs = torch.tensor([avg[a] for a in legal])
            choice = legal[int(torch.multinomial(probs / probs.sum(), 1).item())]
        else:
            choice = max(legal, key=lambda a: avg[a])
        return choice, avg

    def choose(self, game: Game2048) -> str:
        legal = game.legal_actions
        if self.symmetry_ensemble and self.constrain and legal:
            started = time.perf_counter()
            action, probs = self._ensemble_action(game, legal)
            allowed = [probs[a] for a in legal]
            probs_t = torch.tensor(allowed)
            probs_t = probs_t / probs_t.sum()
            entropy = float(-(probs_t * probs_t.log()).sum())
            self.last_meta = {
                "raw_output": action,
                "action_probs": {a: round(probs[a], 4) for a in ACTIONS},
                "action_entropy": round(entropy, 4),
                "allowed_actions": "".join(legal),
                "seconds": round(time.perf_counter() - started, 4),
                "constrained": True,
                "symmetry_ensemble": True,
            }
            return action

        # Deployment uses the same action mask as GRPO: never pick a move that
        # cannot change the board.  --no-constrain disables the mask so raw model
        # behaviour can be measured.
        allowed_actions = tuple(legal) if (self.constrain and legal) else ACTIONS
        processor = ActionMask([self.action_ids[a] for a in allowed_actions]) if self.constrain else None

        prompt = render_prompt(
            self.tokenizer,
            game.board,
            score=game.score,
            steps=game.steps,
            include_legal=self.include_legal,
            system_prompt=self.system_prompt,
            user_template=self.user_template,
        )
        started = time.perf_counter()
        inputs = self.tokenizer(text=prompt, return_tensors="pt", add_special_tokens=False)
        inputs = {k: v.to(self._device) for k, v in inputs.items()}
        do_sample = self.temperature > 0

        with torch.no_grad():
            output = self.model.generate(
                **inputs,
                max_new_tokens=self.max_new_tokens,
                do_sample=do_sample,
                temperature=self.temperature if do_sample else None,
                top_p=1.0 if do_sample else None,
                logits_processor=[processor] if processor else None,
                pad_token_id=self._pad_id,
                return_dict_in_generate=True,
                output_scores=True,
            )

        prompt_len = inputs["input_ids"].shape[1]
        new_ids = output.sequences[0, prompt_len:]
        text = self.tokenizer.decode(new_ids, skip_special_tokens=True)
        action = parse_action(text)
        raw = text
        if action is None:
            # Do not silently invent a move: the harness counts this as illegal.
            action = "X"

        probs: dict[str, float] = {}
        entropy = None
        if output.scores:
            logits = output.scores[0][0]
            all_logp = torch.log_softmax(logits.float(), dim=-1)
            probs = {a: round(float(all_logp[self.action_ids[a]].exp()), 4) for a in ACTIONS}
            allowed_logp = torch.log_softmax(logits[[self.action_ids[a] for a in allowed_actions]].float(), dim=-1)
            entropy = round(float(action_entropy(allowed_logp)), 4)

        self.last_meta = {
            "raw_output": raw,
            "action_probs": probs,
            "action_entropy": entropy,
            "allowed_actions": "".join(allowed_actions),
            "seconds": round(time.perf_counter() - started, 4),
            "constrained": self.constrain,
            "symmetry_ensemble": False,
        }
        return action


def load_for_inference(model_name: str, max_seq_length: int = 160) -> tuple[Any, Any]:
    """Load a base model or a saved LoRA adapter for evaluation."""
    from unsloth import FastVisionModel

    model, tokenizer = FastVisionModel.from_pretrained(
        model_name,
        max_seq_length=max_seq_length,
        load_in_4bit=False,
        use_gradient_checkpointing="unsloth",
    )
    FastVisionModel.for_inference(model)
    return model, tokenizer
