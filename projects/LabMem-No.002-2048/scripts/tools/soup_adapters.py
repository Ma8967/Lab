"""Average several LoRA adapters that share the same base model.

Model soup is a cheap way to combine runs without more training.  All inputs
must have identical parameter names and shapes (same LoRA rank and target
modules).  Weights are averaged in float32 and cast back to the source dtype.

Example:
    python scripts/tools/soup_adapters.py \
        --out outputs/checkpoints/grpo/grpo_soup_rejected \
        --weights outputs/checkpoints/grpo/grpo_more/best=0.65 \
                  outputs/checkpoints/grpo/grpo_polish_rejected/best=0.35
"""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path

import torch
from safetensors.torch import load_file, save_file


def parse_spec(spec: str) -> tuple[Path, float]:
    if "=" in spec:
        path, weight = spec.rsplit("=", 1)
        return Path(path), float(weight)
    return Path(spec), 1.0


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--out", required=True)
    p.add_argument(
        "--weights",
        nargs="+",
        required=True,
        help="adapter_dir=weight, e.g. outputs/checkpoints/grpo/grpo_more/best=0.65",
    )
    args = p.parse_args()

    specs = [parse_spec(s) for s in args.weights]
    total = sum(w for _, w in specs)
    if total <= 0:
        raise SystemExit("weights must sum to a positive value")

    first_dir, _ = specs[0]
    first_file = first_dir / "adapter_model.safetensors"
    if not first_file.exists():
        raise SystemExit(f"missing {first_file}")
    first_state = load_file(str(first_file))
    dtype = first_state[next(iter(first_state))].dtype

    acc: dict[str, torch.Tensor] = {}
    for directory, weight in specs:
        path = directory / "adapter_model.safetensors"
        if not path.exists():
            raise SystemExit(f"missing {path}")
        state = load_file(str(path))
        if set(state) != set(first_state):
            raise SystemExit(f"parameter names differ: {directory}")
        for key, value in state.items():
            if value.shape != first_state[key].shape:
                raise SystemExit(f"shape mismatch for {key}: {directory}")
            contribution = value.float() * (weight / total)
            acc[key] = contribution if key not in acc else acc[key] + contribution

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for source in first_dir.iterdir():
        if source.is_file() and source.name not in ("adapter_model.safetensors", "adapter_model.bin"):
            shutil.copy2(source, out / source.name)
    save_file({key: value.to(dtype) for key, value in acc.items()}, str(out / "adapter_model.safetensors"))

    print(f"out={out.resolve()}")
    for directory, weight in specs:
        print(f"  {directory}  weight={weight / total:.3f}")
    print(f"tensors={len(acc)} dtype={dtype}")


if __name__ == "__main__":
    main()
