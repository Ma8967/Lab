"""DAgger data: the student plays, the teacher labels every visited state.

  .\\run.ps1 scripts\\generate_dagger.py --student outputs\\checkpoints\\sft --games 5
  .\\run.ps1 scripts\\generate_dagger.py --teacher api --student outputs\\checkpoints\\sft --games 20
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("HF_HOME", str(ROOT / ".hf"))
os.environ["NO_PROXY"] = "localhost,127.0.0.1,::1"

import unsloth  # noqa: E402,F401

from game2048.training.dagger import (  # noqa: E402
    ApiLabeler,
    DaggerConfig,
    HeuristicLabeler,
    generate_dagger,
)
from game2048.training.grpo import GrpoConfig, PolicyAgent, load_policy  # noqa: E402


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--student", default="models/adapters/sft_more_4ep")
    p.add_argument("--teacher", choices=["heuristic", "api"], default="heuristic")
    p.add_argument("--teacher-depth", type=int, default=2)
    p.add_argument("--teacher-sample-cells", type=int, default=3)
    p.add_argument("--games", type=int, default=10)
    p.add_argument("--out", default="data/raw/dagger")
    p.add_argument("--temperature", type=float, default=0.0)
    p.add_argument("--seed-offset", type=int, default=100_000)
    p.add_argument("--max-steps", type=int, default=3000)
    p.add_argument("--min-final-tile", type=int, default=0)
    p.add_argument("--max-seq", type=int, default=160)
    p.add_argument("--model", default="deepseek-flash")
    p.add_argument("--base-url", default="https://api.deepseek.com")
    p.add_argument("--api-key", default=None)
    p.add_argument("--thinking", action="store_true")
    args = p.parse_args()

    if args.teacher == "api" and not (args.api_key or os.environ.get("DEEPSEEK_API_KEY")):
        raise SystemExit("DEEPSEEK_API_KEY is not set; use --teacher heuristic to test for free.")

    cfg = DaggerConfig(
        student_adapter=args.student,
        out_dir=Path(args.out),
        games=args.games,
        seed_offset=args.seed_offset,
        max_steps=args.max_steps,
        teacher_depth=args.teacher_depth,
        teacher_sample_cells=args.teacher_sample_cells,
        student_temperature=args.temperature,
        min_final_tile=args.min_final_tile,
        max_seq_length=args.max_seq,
    )

    if args.teacher == "api":
        labeler = ApiLabeler(
            model=args.model,
            base_url=args.base_url,
            api_key=args.api_key,
            disable_thinking=not args.thinking,
        )
    else:
        labeler = HeuristicLabeler(args.teacher_depth, args.teacher_sample_cells)

    print(f"[dagger] student={args.student} teacher={labeler.name} games={args.games}", flush=True)
    policy, _ = load_policy(
        GrpoConfig(
            sft_adapter=args.student,
            kl_coef=0.0,
            max_seq_length=args.max_seq,
        )
    )
    agent = PolicyAgent(policy, temperature=args.temperature)
    stats = generate_dagger(cfg, labeler, policy, agent)
    payload = {
        "games": stats.games,
        "states": stats.states,
        "written": stats.written,
        "teacher_errors": stats.teacher_errors,
        "teacher_illegal": stats.teacher_illegal,
        "agreement_rate": stats.agreement / max(1, stats.compared),
        "final_tile_hist": {str(k): v for k, v in _hist(stats.final_tiles).items()},
        "seconds": round(stats.seconds, 1),
        "prompt_tokens": stats.prompt_tokens,
        "completion_tokens": stats.completion_tokens,
    }
    print(json.dumps(payload, indent=2, ensure_ascii=False))


def _hist(values: list[int]) -> dict[int, int]:
    out: dict[int, int] = {}
    for v in values:
        out[v] = out.get(v, 0) + 1
    return dict(sorted(out.items()))


if __name__ == "__main__":
    main()

