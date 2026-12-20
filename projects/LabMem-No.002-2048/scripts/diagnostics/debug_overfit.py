"""Can the model overfit a single batch?  Checks loss/label alignment."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("HF_HOME", str(ROOT / ".hf"))
os.environ["NO_PROXY"] = "localhost,127.0.0.1,::1"
os.environ["UNSLOTH_RETURN_LOGITS"] = "1"

import unsloth  # noqa: E402,F401
from unsloth import FastVisionModel  # noqa: E402
import torch  # noqa: E402
import torch.nn.functional as F  # noqa: E402

from game2048.training.sft import CompletionCollator, build_examples, load_records  # noqa: E402


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--stream", action="store_true")
    p.add_argument("--lr", type=float, default=1e-3)
    p.add_argument("--steps", type=int, default=60)
    args = p.parse_args()

    model, tokenizer = FastVisionModel.from_pretrained(
        str(ROOT / "models" / "base" / "Qwen3.5-0.8B"),
        max_seq_length=160,
        load_in_4bit=False,
        use_gradient_checkpointing="unsloth",
    )
    model = FastVisionModel.get_peft_model(
        model, r=16, lora_alpha=32, lora_dropout=0.0,
        use_gradient_checkpointing="unsloth", random_state=3407,
    )
    FastVisionModel.for_training(model)

    records = load_records(ROOT / "data" / "smoke" / "sft_4k" / "train.jsonl")
    examples, _ = build_examples(tokenizer, records, 160)
    collator = CompletionCollator(tokenizer.pad_token_id, max_length=160)
    batch = collator([{"input_ids": e.input_ids, "labels": e.labels} for e in examples[:8]])
    batch = {k: v.to(model.device) for k, v in batch.items()}

    model.train()
    out = model(**batch)
    print("model.loss:", out.loss.item())
    shift_logits = out.logits[:, :-1, :]
    shift_labels = batch["labels"][:, 1:]
    mask = shift_labels != -100
    manual = F.cross_entropy(shift_logits[mask].float(), shift_labels[mask])
    print("manual ce :", manual.item(), " supervised tokens:", int(mask.sum()))

    opt = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=args.lr)
    if args.stream:
        batches = []
        for start in range(0, len(examples) - 8 + 1, 8):
            b = collator([
                {"input_ids": e.input_ids, "labels": e.labels}
                for e in examples[start : start + 8]
            ])
            batches.append({k: v.to(model.device) for k, v in b.items()})
        print(f"stream batches: {len(batches)}", flush=True)

    for step in range(args.steps + 1):
        train_batch = batches[step % len(batches)] if args.stream else batch
        out = model(**train_batch)
        loss = out.loss
        loss.backward()
        grad_norm = torch.nn.utils.clip_grad_norm_(
            [p for p in model.parameters() if p.requires_grad], 1.0
        )
        opt.step()
        opt.zero_grad(set_to_none=True)
        if step % 10 == 0:
            print(
                f"step {step:3d} loss {loss.item():.4f} grad_norm {grad_norm.item():.3e}",
                flush=True,
            )


if __name__ == "__main__":
    main()
