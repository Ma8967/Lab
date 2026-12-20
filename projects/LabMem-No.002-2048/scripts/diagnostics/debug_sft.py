"""Inspect SFT label alignment and per-parameter gradient norms."""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("HF_HOME", str(ROOT / ".hf"))
os.environ["NO_PROXY"] = "localhost,127.0.0.1,::1"

import unsloth  # noqa: E402,F401
from unsloth import FastVisionModel  # noqa: E402
import torch  # noqa: E402

from game2048.training.sft import CompletionCollator, build_examples, load_records  # noqa: E402


def main() -> None:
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
    batch = collator([{"input_ids": e.input_ids, "labels": e.labels} for e in examples[:4]])
    batch = {k: v.to(model.device) for k, v in batch.items()}

    labels = batch["labels"]
    kept = labels[labels != -100]
    print("label tokens:", kept.tolist())
    print("decoded:", repr(tokenizer.decode(kept.tolist())))
    print("prompt_len:", int((labels[0] != -100).nonzero()[0].item()), "seq_len:", labels.shape[1])

    model.train()
    out = model(**batch)
    print("loss:", out.loss.item())
    out.loss.backward()

    grads = []
    for name, param in model.named_parameters():
        if param.grad is not None:
            grads.append((float(param.grad.norm().item()), float(param.norm().item()), name))
    grads.sort(reverse=True)
    print("\ntop gradients:")
    for g, n, name in grads[:15]:
        print(f"  grad={g:12.4e}  weight={n:10.4e}  {name}")
    total = torch.sqrt(sum(g * g for g, _, _ in grads))
    print(f"\ntotal grad norm: {total.item():.4e}  tensors: {len(grads)}")


if __name__ == "__main__":
    main()

