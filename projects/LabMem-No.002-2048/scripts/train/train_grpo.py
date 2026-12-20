"""GRPO launcher."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("HF_HOME", str(ROOT / ".hf"))
os.environ["NO_PROXY"] = "localhost,127.0.0.1,::1"

import unsloth  # noqa: E402,F401  (must precede transformers)
import yaml  # noqa: E402

from game2048.training.grpo import GrpoConfig, train  # noqa: E402


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--config", default="configs/grpo/grpo_base.yaml")
    p.add_argument("--sft-adapter", default=None)
    p.add_argument("--buffer", default=None, help="SFT jsonl used to seed mid-game start states")
    p.add_argument("--out", default=None)
    p.add_argument("--iterations", type=int, default=None)
    p.add_argument("--horizon", type=int, default=None)
    p.add_argument("--fresh-ratio", type=float, default=None)
    p.add_argument("--group-size", type=int, default=None)
    p.add_argument("--prompts-per-iter", type=int, default=None)
    p.add_argument("--micro-batch", type=int, default=None)
    p.add_argument("--lr", type=float, default=None)
    p.add_argument("--no-kl", action="store_true")
    args = p.parse_args()

    raw = {}
    cfg_path = Path(args.config)
    if cfg_path.exists():
        raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
    allowed = set(GrpoConfig.__dataclass_fields__)
    cfg = GrpoConfig(**{k: v for k, v in raw.items() if k in allowed})
    if args.sft_adapter:
        cfg.sft_adapter = args.sft_adapter
    if args.buffer:
        cfg.buffer_path = args.buffer
    if args.out:
        cfg.out_dir = Path(args.out)
    if args.iterations is not None:
        cfg.num_iterations = args.iterations
    if args.horizon is not None:
        cfg.horizon = args.horizon
    if args.fresh_ratio is not None:
        cfg.fresh_start_ratio = args.fresh_ratio
    if args.group_size is not None:
        cfg.group_size = args.group_size
    if args.prompts_per_iter is not None:
        cfg.prompts_per_iter = args.prompts_per_iter
    if args.micro_batch is not None:
        cfg.micro_batch_size = args.micro_batch
    if args.lr is not None:
        cfg.learning_rate = args.lr
    if args.no_kl:
        cfg.kl_coef = 0.0

    print(
        f"[grpo] init={cfg.sft_adapter or cfg.model_name} out={cfg.out_dir} "
        f"iters={cfg.num_iterations} horizon={cfg.horizon}",
        flush=True,
    )
    train(cfg)


if __name__ == "__main__":
    main()
