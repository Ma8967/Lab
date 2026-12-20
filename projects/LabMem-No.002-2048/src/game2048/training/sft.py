"""Cold-start SFT with Unsloth.

Data comes from the teacher (DeepSeek API or expectimax) as JSONL records with
``board``/``score``/``step``/``action``.  We rebuild the exact prompt at training
time, tokenize prompt and answer separately and mask the prompt labels so the
loss only trains the one-token action.
"""

from __future__ import annotations

import json
import math
import os
import random
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Sequence

import torch
from torch.utils.data import Dataset

os.environ.setdefault("UNSLOTH_RETURN_LOGITS", "1")

from ..encoding import parse_board
from ..engine import ACTIONS
from ..modeling import (
    action_token_ids,
    apply_chat_template,
    base_tokenizer,
    masked_action_log_probs,
    pad_prompts,
    tokenize_prompt,
)
from ..encoding import messages_for_state


@dataclass
class SftConfig:
    model_name: str = "unsloth/Qwen3.5-0.8B"
    init_adapter: str | None = None
    data_path: str = "data/datasets/sft_run/train.jsonl"
    out_dir: str = "outputs/checkpoints/sft"
    max_seq_length: int = 160
    num_epochs: float = 1.0
    max_steps: int = -1
    augment: bool = True
    batch_size: int = 8
    grad_accum: int = 2
    learning_rate: float = 2e-4
    weight_decay: float = 0.01
    warmup_ratio: float = 0.03
    lora_r: int = 16
    lora_alpha: int = 32
    lora_dropout: float = 0.0
    seed: int = 3407
    logging_steps: int = 10
    eval_ratio: float = 0.03
    accuracy_every: int = 50
    accuracy_probes: int = 512
    save_steps: int = 200


@dataclass
class Example:
    input_ids: list[int]
    labels: list[int]
    prompt_ids: list[int]
    gold_action: str
    legal_actions: tuple[str, ...]
    board: tuple[int, ...] = ()
    score: int = 0
    step: int = 0
    include_legal: bool = True


class SftDataset(Dataset):
    def __init__(self, examples: Sequence[Example]) -> None:
        self.examples = list(examples)

    def __len__(self) -> int:
        return len(self.examples)

    def __getitem__(self, index: int) -> dict[str, Any]:
        ex = self.examples[index]
        return {
            "input_ids": ex.input_ids,
            "labels": ex.labels,
            "prompt_ids": ex.prompt_ids,
            "gold_action": ex.gold_action,
            "legal_actions": ex.legal_actions,
        }


class CompletionCollator:
    def __init__(self, pad_id: int, max_length: int | None = None) -> None:
        self.pad_id = pad_id
        self.max_length = max_length

    def __call__(self, features: list[dict[str, Any]]) -> dict[str, torch.Tensor]:
        max_len = max(len(f["input_ids"]) for f in features)
        if self.max_length:
            max_len = self.max_length
        input_ids = torch.full((len(features), max_len), self.pad_id, dtype=torch.long)
        labels = torch.full((len(features), max_len), -100, dtype=torch.long)
        attention = torch.zeros((len(features), max_len), dtype=torch.long)
        for row, f in enumerate(features):
            n = len(f["input_ids"])
            input_ids[row, :n] = torch.tensor(f["input_ids"], dtype=torch.long)
            labels[row, :n] = torch.tensor(f["labels"], dtype=torch.long)
            attention[row, :n] = 1
        return {
            "input_ids": input_ids,
            "labels": labels,
            "attention_mask": attention,
            # Qwen3.5 is a multimodal model; text tokens are modality 0.
            "mm_token_type_ids": torch.zeros_like(input_ids),
        }


def load_records(path: Path | str) -> list[dict[str, Any]]:
    records = []
    with Path(path).open("r", encoding="utf-8") as fh:
        for line in fh:
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return records


def build_examples(
    tokenizer: Any,
    records: Sequence[dict[str, Any]],
    max_seq_length: int,
    seed: int = 3407,
) -> tuple[list[Example], dict[str, int]]:
    rng = random.Random(seed)
    eos = tokenizer.eos_token_id
    examples: list[Example] = []
    skipped = {"bad_board": 0, "bad_action": 0, "too_long": 0}
    for rec in records:
        try:
            board = parse_board(rec["board"])
        except (KeyError, ValueError):
            skipped["bad_board"] += 1
            continue
        action = str(rec.get("action", "")).upper()
        legal = tuple(str(rec.get("legal", "UDLR")))
        if action not in ACTIONS or (legal and action not in legal):
            skipped["bad_action"] += 1
            continue
        messages = messages_for_state(
            board,
            score=int(rec.get("score", 0)),
            steps=int(rec.get("step", 0)),
            include_legal=bool(rec.get("include_legal", True)),
        )
        prompt = apply_chat_template(tokenizer, messages, add_generation_prompt=True)
        prompt_ids = tokenize_prompt(tokenizer, prompt)
        answer_ids = base_tokenizer(tokenizer)(text=action, add_special_tokens=False)["input_ids"]
        if len(answer_ids) != 1:
            skipped["bad_action"] += 1
            continue
        answer_ids = answer_ids + [eos]
        if len(prompt_ids) + len(answer_ids) > max_seq_length:
            skipped["too_long"] += 1
            continue
        examples.append(
            Example(
                input_ids=prompt_ids + answer_ids,
                labels=[-100] * len(prompt_ids) + answer_ids,
                prompt_ids=prompt_ids,
                gold_action=action,
                legal_actions=tuple(a for a in legal if a in ACTIONS) or ACTIONS,
                board=board,
                score=int(rec.get("score", 0)),
                step=int(rec.get("step", 0)),
                include_legal=bool(rec.get("include_legal", True)),
            )
        )
    rng.shuffle(examples)
    return examples, skipped


def encode_example(tokenizer: Any, ex: Example, k: int, max_seq_length: int) -> dict[str, list[int]] | None:
    """Re-render one example under symmetry ``k`` (0 = identity)."""
    from ..augment import transform_action, transform_board, transform_legal

    if k % 8:
        board = transform_board(ex.board, k)
        action = transform_action(ex.gold_action, k)
        legal = transform_legal(ex.legal_actions, k)
    else:
        board, action, legal = ex.board, ex.gold_action, ex.legal_actions

    messages = messages_for_state(
        board,
        score=ex.score,
        steps=ex.step,
        include_legal=ex.include_legal,
    )
    prompt = apply_chat_template(tokenizer, messages, add_generation_prompt=True)
    prompt_ids = tokenize_prompt(tokenizer, prompt)
    answer_ids = base_tokenizer(tokenizer)(text=action, add_special_tokens=False)["input_ids"]
    if len(answer_ids) != 1:
        return None
    answer_ids = answer_ids + [tokenizer.eos_token_id]
    if len(prompt_ids) + len(answer_ids) > max_seq_length:
        return None
    return {
        "input_ids": prompt_ids + answer_ids,
        "labels": [-100] * len(prompt_ids) + answer_ids,
    }


@torch.no_grad()
def action_accuracy(
    model: Any,
    tokenizer: Any,
    examples: Sequence[Example],
    batch_size: int = 16,
) -> dict[str, float]:
    if not examples:
        return {"action_acc": 0.0, "legal_rate": 0.0, "entropy": 0.0}
    action_ids = action_token_ids(tokenizer)
    model.eval()
    correct = legal = 0
    entropy_sum = 0.0
    device = next(model.parameters()).device
    for start in range(0, len(examples), batch_size):
        chunk = examples[start : start + batch_size]
        ids, mask = pad_prompts([ex.prompt_ids for ex in chunk], tokenizer.pad_token_id or tokenizer.eos_token_id)
        ids, mask = ids.to(device), mask.to(device)
        logits = model(input_ids=ids, attention_mask=mask, use_cache=False).logits
        last = mask.sum(dim=1) - 1
        rows = torch.arange(ids.shape[0], device=device)
        last_logits = logits[rows, last]
        for row, ex in enumerate(chunk):
            allowed = [action_ids[a] for a in ex.legal_actions]
            logp = masked_action_log_probs(last_logits[row], allowed)
            pred = ex.legal_actions[int(torch.argmax(logp).item())]
            correct += pred == ex.gold_action
            legal += pred in ex.legal_actions
            entropy_sum += float(-(logp.exp() * logp).sum().item())
    n = len(examples)
    model.train()
    return {
        "action_acc": correct / n,
        "legal_rate": legal / n,
        "entropy": entropy_sum / n,
    }


def _eval_loss(model: Any, collator: CompletionCollator, examples: Sequence[Example], batch_size: int) -> float:
    if not examples:
        return 0.0
    model.eval()
    device = next(model.parameters()).device
    total, count = 0.0, 0
    with torch.no_grad():
        for start in range(0, len(examples), batch_size):
            chunk = examples[start : start + batch_size]
            batch = collator([{"input_ids": e.input_ids, "labels": e.labels} for e in chunk])
            batch = {k: v.to(device) for k, v in batch.items()}
            total += float(model(**batch).loss.item()) * len(chunk)
            count += len(chunk)
    model.train()
    return total / count


def train(cfg: SftConfig) -> None:
    """Custom loop.

    HF ``Trainer`` + Unsloth's compiled Qwen3.5 produced 1e4-1e5 gradient norms
    and diverged; the same model with the same batches in a plain loop is
    stable (see ``scripts/diagnostics/debug_overfit.py``).  We therefore keep the loop
    explicit and log every step ourselves.
    """
    from unsloth import FastVisionModel
    from ..utils.logging import JsonlWriter

    started = time.perf_counter()
    torch.manual_seed(cfg.seed)
    out_dir = Path(cfg.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    source = cfg.init_adapter or cfg.model_name
    model, tokenizer = FastVisionModel.from_pretrained(
        source,
        max_seq_length=cfg.max_seq_length,
        load_in_4bit=False,
        use_gradient_checkpointing="unsloth",
    )
    if not cfg.init_adapter:
        model = FastVisionModel.get_peft_model(
            model,
            r=cfg.lora_r,
            lora_alpha=cfg.lora_alpha,
            lora_dropout=cfg.lora_dropout,
            use_gradient_checkpointing="unsloth",
            random_state=cfg.seed,
        )
    FastVisionModel.for_training(model)

    records = load_records(cfg.data_path)
    if not records:
        raise RuntimeError(f"no SFT records in {cfg.data_path}")
    examples, skipped = build_examples(tokenizer, records, cfg.max_seq_length, cfg.seed)
    if not examples:
        raise RuntimeError("all SFT records were rejected; check encoding and action labels")
    rng = random.Random(cfg.seed)
    rng.shuffle(examples)
    n_eval = max(1, int(len(examples) * cfg.eval_ratio))
    eval_examples = examples[:n_eval]
    train_examples = examples[n_eval:]
    probes = examples[: cfg.accuracy_probes]

    collator = CompletionCollator(
        tokenizer.pad_token_id or tokenizer.eos_token_id,
        max_length=cfg.max_seq_length,
    )
    device = next(model.parameters()).device
    trainable = [p for p in model.parameters() if p.requires_grad]
    optimizer = torch.optim.AdamW(trainable, lr=cfg.learning_rate, weight_decay=cfg.weight_decay)

    steps_per_epoch = math.ceil(len(train_examples) / cfg.batch_size)
    if cfg.max_steps and cfg.max_steps > 0:
        total_steps = cfg.max_steps
    else:
        total_steps = max(1, math.ceil(steps_per_epoch * cfg.num_epochs / cfg.grad_accum))
    warmup_steps = max(1, int(total_steps * cfg.warmup_ratio))

    def lr_lambda(step: int) -> float:
        if step < warmup_steps:
            return (step + 1) / warmup_steps
        progress = (step - warmup_steps) / max(1, total_steps - warmup_steps)
        return 0.5 * (1.0 + math.cos(math.pi * min(1.0, progress)))

    scheduler = torch.optim.lr_scheduler.LambdaLR(optimizer, lr_lambda)
    writer = JsonlWriter(out_dir / "sft_metrics.jsonl")

    print(
        f"[sft] {len(train_examples)} train / {len(eval_examples)} eval examples "
        f"(skipped {skipped}); {total_steps} optimizer steps",
        flush=True,
    )

    global_step = 0
    micro = 0
    seen = 0
    running_loss = 0.0
    running_count = 0
    last_log = time.perf_counter()
    model.train()

    while global_step < total_steps:
        order = list(range(len(train_examples)))
        rng.shuffle(order)
        for start in range(0, len(order), cfg.batch_size):
            chunk = order[start : start + cfg.batch_size]
            items = []
            for i in chunk:
                ex = train_examples[i]
                item = None
                if cfg.augment:
                    item = encode_example(tokenizer, ex, rng.randrange(8), cfg.max_seq_length)
                items.append(item or {"input_ids": ex.input_ids, "labels": ex.labels})
            batch = collator(items)
            batch = {k: v.to(device) for k, v in batch.items()}
            loss = model(**batch).loss
            (loss / cfg.grad_accum).backward()
            running_loss += float(loss.item())
            running_count += 1
            micro += 1
            seen += len(chunk)

            if micro % cfg.grad_accum != 0:
                continue

            grad_norm = torch.nn.utils.clip_grad_norm_(trainable, 1.0)
            optimizer.step()
            scheduler.step()
            optimizer.zero_grad(set_to_none=True)
            global_step += 1

            if global_step % cfg.logging_steps == 0:
                elapsed = time.perf_counter() - last_log
                lr = scheduler.get_last_lr()[0]
                mean_loss = running_loss / max(1, running_count)
                s = seen / max(1e-9, elapsed)
                print(
                    f"[sft] step {global_step}/{total_steps} loss={mean_loss:.4f} "
                    f"grad={float(grad_norm):.3f} lr={lr:.2e} {s:.0f} samples/s",
                    flush=True,
                )
                writer.write(
                    {
                        "step": global_step,
                        "loss": mean_loss,
                        "grad_norm": float(grad_norm),
                        "lr": lr,
                        "samples_per_sec": s,
                    }
                )
                running_loss = 0.0
                running_count = 0
                seen = 0
                last_log = time.perf_counter()

            if cfg.accuracy_every and global_step % cfg.accuracy_every == 0 and probes:
                metrics = action_accuracy(model, tokenizer, probes)
                print(
                    f"[sft] step {global_step}: action_acc={metrics['action_acc']:.3f} "
                    f"legal={metrics['legal_rate']:.3f} entropy={metrics['entropy']:.2f}",
                    flush=True,
                )

            if cfg.save_steps and global_step % cfg.save_steps == 0:
                model.save_pretrained(str(out_dir / f"checkpoint-{global_step}"))

            if global_step >= total_steps:
                break

    if micro % cfg.grad_accum != 0:
        torch.nn.utils.clip_grad_norm_(trainable, 1.0)
        optimizer.step()
        optimizer.zero_grad(set_to_none=True)

    writer.close()
    metrics = action_accuracy(model, tokenizer, probes)
    eval_loss = _eval_loss(model, collator, eval_examples, cfg.batch_size)
    summary = {
        "train_examples": len(train_examples),
        "eval_examples": len(eval_examples),
        "skipped": skipped,
        "optimizer_steps": global_step,
        "final_probe": metrics,
        "final_eval_loss": eval_loss,
        "elapsed_seconds": round(time.perf_counter() - started, 1),
    }
    model.save_pretrained(str(out_dir))
    tokenizer.save_pretrained(str(out_dir))
    (out_dir / "sft_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"[sft] done: {json.dumps(metrics)} eval_loss={eval_loss:.4f}", flush=True)
