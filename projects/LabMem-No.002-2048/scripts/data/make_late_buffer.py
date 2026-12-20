"""Build a late-game GRPO start-state buffer from an SFT JSONL file.

GRPO learns from short 32-move episodes.  If most start states are early game,
the update signal is dominated by moves the SFT model already plays well.  This
script keeps boards that already contain a large tile and still have room to
move, so training focuses on the 512 -> 1024 -> 2048 transition.

Example:
    python scripts/data/make_late_buffer.py \
        --input data/datasets/sft_42k_more/train.jsonl \
        --output data/buffers/late_512plus.jsonl \
        --min-symbol 9 --min-empty 3
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--input", default="data/datasets/sft_42k_more/train.jsonl")
    p.add_argument("--output", default="data/buffers/late_512plus.jsonl")
    p.add_argument(
        "--min-symbol",
        type=int,
        default=9,
        help="minimum log2 tile (9 = 512, 10 = 1024, 11 = 2048)",
    )
    p.add_argument("--min-empty", type=int, default=3)
    p.add_argument("--max-records", type=int, default=0, help="0 keeps every match")
    p.add_argument("--min-step", type=int, default=0)
    args = p.parse_args()

    source = Path(args.input)
    if not source.is_absolute():
        source = ROOT / source
    target = Path(args.output)
    if not target.is_absolute():
        target = ROOT / target
    target.parent.mkdir(parents=True, exist_ok=True)

    total = kept = 0
    tile_hist: Counter[int] = Counter()
    step_hist: Counter[str] = Counter()
    with source.open("r", encoding="utf-8") as fh, target.open("w", encoding="utf-8") as out:
        for line in fh:
            total += 1
            try:
                rec = json.loads(line)
                cells = [int(x) for x in str(rec["board"]).split()]
                if len(cells) != 16:
                    continue
                top = max(cells)
                empty = sum(1 for x in cells if x == 0)
                step = int(rec.get("step", 0))
            except (json.JSONDecodeError, KeyError, ValueError):
                continue
            if top < args.min_symbol or empty < args.min_empty or step < args.min_step:
                continue
            out.write(json.dumps(rec, ensure_ascii=False) + "\n")
            kept += 1
            tile_hist[1 << top] += 1
            bucket = (
                "0-25" if step < 25 else "25-50" if step < 50 else "50-100"
                if step < 100 else "100-200" if step < 200 else "200-400"
                if step < 400 else "400-800" if step < 800 else "800+"
            )
            step_hist[bucket] += 1
            if args.max_records and kept >= args.max_records:
                break

    print(f"input={source} total={total} kept={kept}")
    print(f"output={target}")
    print("max_tile_hist=" + json.dumps(dict(sorted(tile_hist.items()))))
    print("step_hist=" + json.dumps(dict(step_hist)))


if __name__ == "__main__":
    main()
