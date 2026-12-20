"""Cold-start SFT launcher."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("HF_HOME", str(ROOT / ".hf"))
os.environ["NO_PROXY"] = "localhost,127.0.0.1,::1"
# Qwen3.5 + custom response-only labels: Unsloth's logits-free fused loss does
# not learn here, while the regular HF loss (raw logits) does.  Verified by
# scripts/diagnostics/debug_overfit.py (loss 0.72 -> 0.00 on one batch).
os.environ.setdefault("UNSLOTH_RETURN_LOGITS", "1")

import unsloth  # noqa: E402,F401  (must precede transformers)
import yaml  # noqa: E402

from game2048.training.sft import SftConfig, train  # noqa: E402


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--config", default="configs/sft/sft_base.yaml")
    p.add_argument("--data", default=None)
    p.add_argument("--out", default=None)
    p.add_argument("--model", default=None)
    p.add_argument("--init-adapter", default=None, help="continue training from a saved LoRA adapter")
    p.add_argument("--epochs", type=float, default=None)
    p.add_argument("--max-steps", type=int, default=None)
    p.add_argument("--lr", type=float, default=None)
    args = p.parse_args()

    raw = {}
    cfg_path = Path(args.config)
    if cfg_path.exists():
        raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
    allowed = set(SftConfig.__dataclass_fields__)
    cfg = SftConfig(**{k: v for k, v in raw.items() if k in allowed})
    if args.data:
        cfg.data_path = args.data
    if args.out:
        cfg.out_dir = args.out
    if args.model:
        cfg.model_name = args.model
    if args.init_adapter:
        cfg.init_adapter = args.init_adapter
    if args.epochs is not None:
        cfg.num_epochs = args.epochs
    if args.max_steps is not None:
        cfg.max_steps = args.max_steps
    if args.lr is not None:
        cfg.learning_rate = args.lr

    print(f"[sft] data={cfg.data_path} out={cfg.out_dir} model={cfg.model_name}", flush=True)
    train(cfg)


if __name__ == "__main__":
    main()
