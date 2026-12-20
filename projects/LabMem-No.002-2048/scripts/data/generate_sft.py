"""Generate on-policy SFT data with the DeepSeek teacher (or expectimax).

Examples
--------
  .\\run.ps1 scripts\\generate_sft.py --teacher api --games 100 --concurrency 16
  .\\run.ps1 scripts\\generate_sft.py --teacher heuristic --games 200 --out data\\sft\\raw\\heuristic
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("HF_HOME", str(ROOT / ".hf"))
os.environ["NO_PROXY"] = "localhost,127.0.0.1,::1"

from game2048.training.sft_data import GenerationStats, SftConfig, generate_sft, make_teacher  # noqa: E402


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser()
    p.add_argument("--teacher", choices=["api", "heuristic"], default="api")
    p.add_argument("--out", default="data/raw/api")
    p.add_argument("--games", type=int, default=100)
    p.add_argument("--concurrency", type=int, default=16)
    p.add_argument("--max-steps", type=int, default=2000)
    p.add_argument("--min-final-tile", type=int, default=256)
    p.add_argument("--max-calls", type=int, default=None)
    p.add_argument("--seed-offset", type=int, default=0)
    p.add_argument("--verify-depth", type=int, default=0)
    p.add_argument("--no-dedupe", action="store_true")
    p.add_argument("--no-resume", action="store_true")
    p.add_argument("--model", default="deepseek-flash")
    p.add_argument("--base-url", default="https://api.deepseek.com")
    p.add_argument("--api-key", default=None)
    p.add_argument("--thinking", action="store_true", help="keep the teacher's thinking mode on")
    p.add_argument("--price-in", type=float, default=0.0, help="USD per 1M prompt tokens")
    p.add_argument("--price-out", type=float, default=0.0, help="USD per 1M completion tokens")
    p.add_argument("--teacher-depth", type=int, default=2)
    return p.parse_args()


async def run(args: argparse.Namespace) -> GenerationStats:
    cfg = SftConfig(
        out_dir=Path(args.out),
        max_games=args.games,
        max_steps=args.max_steps,
        concurrency=args.concurrency,
        min_final_tile=args.min_final_tile,
        dedupe=not args.no_dedupe,
        max_calls=args.max_calls,
        verify_depth=args.verify_depth,
        seed_offset=args.seed_offset,
        resume=not args.no_resume,
        price_in_per_mtok=args.price_in,
        price_out_per_mtok=args.price_out,
    )
    if args.teacher == "api":
        teacher = make_teacher(
            "api",
            model=args.model,
            base_url=args.base_url,
            api_key=args.api_key,
            disable_thinking=not args.thinking,
        )
    else:
        teacher = make_teacher("heuristic", depth=args.teacher_depth)
    print(f"[sft-data] teacher={teacher.name} out={cfg.out_dir} games={cfg.max_games}", flush=True)
    stats = await generate_sft(teacher, cfg)
    payload = stats.as_dict()
    payload["estimated_cost_usd"] = (
        stats.prompt_tokens / 1e6 * args.price_in
        + stats.completion_tokens / 1e6 * args.price_out
    )
    print(json.dumps(payload, indent=2, ensure_ascii=False), flush=True)
    return stats


def main() -> None:
    args = parse_args()
    if args.teacher == "api" and not (args.api_key or os.environ.get("DEEPSEEK_API_KEY")):
        raise SystemExit(
            "DEEPSEEK_API_KEY is not set.\n"
            "  PowerShell:  $env:DEEPSEEK_API_KEY='sk-...'\n"
            "  or pass --api-key.  Use --teacher heuristic to test the pipeline for free."
        )
    asyncio.run(run(args))


if __name__ == "__main__":
    main()
