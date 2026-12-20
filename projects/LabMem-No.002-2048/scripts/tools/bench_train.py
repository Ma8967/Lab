"""Benchmark one SFT train step and inspect which delta-rule kernel is used."""

from __future__ import annotations

import argparse
import os
import sys
import time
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
    p = argparse.ArgumentParser()
    p.add_argument("--model", default=str(ROOT / "models" / "base" / "Qwen3.5-0.8B"))
    p.add_argument("--data", default=str(ROOT / "data" / "smoke" / "sft_4k" / "train.jsonl"))
    p.add_argument("--batch", type=int, default=8)
    p.add_argument("--iters", type=int, default=3)
    p.add_argument("--no-gc", action="store_true")
    args = p.parse_args()

    model, tokenizer = FastVisionModel.from_pretrained(
        args.model,
        max_seq_length=160,
        load_in_4bit=False,
        use_gradient_checkpointing=not args.no_gc,
    )
    model = FastVisionModel.get_peft_model(
        model,
        r=16,
        lora_alpha=32,
        lora_dropout=0.0,
        use_gradient_checkpointing=not args.no_gc,
        random_state=3407,
    )
    FastVisionModel.for_training(model)

    # Which kernel is actually wired into the linear attention layers?
    found = 0
    for name, module in model.named_modules():
        fn = getattr(module, "chunk_gated_delta_rule", None)
        if fn is not None and found < 3:
            print(f"[bench] {name}: {getattr(fn, '__module__', '')}.{getattr(fn, '__name__', fn)}")
            found += 1
    conv = getattr(model, "causal_conv1d_fn", None)
    print("[bench] causal_conv1d_fn:", conv)

    records = load_records(args.data)
    examples, _ = build_examples(tokenizer, records, 160)
    collator = CompletionCollator(tokenizer.pad_token_id, max_length=160)
    batches = []
    for i in range(args.iters):
        chunk = examples[i * args.batch : (i + 1) * args.batch]
        batch = collator([
            {"input_ids": e.input_ids, "labels": e.labels} for e in chunk
        ])
        batches.append({k: v.to(model.device) for k, v in batch.items()})
    print(f"[bench] seq_len={batches[0]['input_ids'].shape}")

    opt = torch.optim.AdamW([x for x in model.parameters() if x.requires_grad], lr=2e-4)
    model.train()
    for i, batch in enumerate(batches):
        torch.cuda.synchronize()
        t0 = time.perf_counter()
        out = model(**batch)
        torch.cuda.synchronize()
        t_fwd = time.perf_counter() - t0
        t1 = time.perf_counter()
        out.loss.backward()
        torch.cuda.synchronize()
        t_bwd = time.perf_counter() - t1
        t2 = time.perf_counter()
        torch.nn.utils.clip_grad_norm_([x for x in model.parameters() if x.requires_grad], 1.0)
        opt.step()
        opt.zero_grad(set_to_none=True)
        torch.cuda.synchronize()
        t_opt = time.perf_counter() - t2
        print(
            f"[bench] iter {i}: loss={out.loss.item():.4f} "
            f"fwd={t_fwd:.3f}s bwd={t_bwd:.3f}s opt={t_opt:.3f}s "
            f"mem={torch.cuda.memory_reserved() / 1024**3:.2f}GB",
            flush=True,
        )


if __name__ == "__main__":
    main()


