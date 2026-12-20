"""Quantitative evaluation of a checkpoint against fixed seeds."""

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
import torch  # noqa: E402

from game2048.agents.heuristic import ExpectimaxAgent, GreedyAgent, RandomAgent  # noqa: E402
from game2048.evaluation.harness import default_seeds, evaluate, format_summary, save_json  # noqa: E402


def make_agent(args):
    if args.agent == "random":
        return RandomAgent(seed=args.seed)
    if args.agent == "greedy":
        return GreedyAgent()
    if args.agent == "expectimax":
        return ExpectimaxAgent(depth=args.depth, sample_cells=args.sample_cells)
    if args.agent in ("llm", "hybrid"):
        from game2048.agents.llm import LocalLLMAgent, load_for_inference

        model, tokenizer = load_for_inference(args.model, max_seq_length=args.max_seq)
        model_agent = LocalLLMAgent(
            model,
            tokenizer,
            temperature=args.temperature,
            constrain=not args.no_constrain,
            symmetry_ensemble=args.symmetry_ensemble,
        )
        if args.agent == "hybrid":
            from game2048.agents.hybrid import HybridAgent

            return HybridAgent(
                model_agent,
                ExpectimaxAgent(depth=args.depth, sample_cells=args.sample_cells),
                threshold=args.hybrid_threshold,
            )
        return model_agent
    raise ValueError(args.agent)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--agent", choices=["random", "greedy", "expectimax", "llm", "hybrid"], default="llm")
    p.add_argument(
        "--model",
        default=str(ROOT / "models" / "deployed" / "Qwen3.5-0.8B-2048-Best"),
    )
    p.add_argument("--games", type=int, default=20)
    p.add_argument("--seed-offset", type=int, default=0)
    p.add_argument("--max-steps", type=int, default=5000)
    p.add_argument("--temperature", type=float, default=0.0)
    p.add_argument("--no-constrain", action="store_true")
    p.add_argument("--symmetry-ensemble", action="store_true")
    p.add_argument("--hybrid-threshold", type=float, default=0.55)
    p.add_argument("--max-seq", type=int, default=160)
    p.add_argument("--depth", type=int, default=2)
    p.add_argument("--sample-cells", type=int, default=4)
    p.add_argument("--seed", type=int, default=3407)
    p.add_argument("--label", default=None)
    p.add_argument("--out", default=None)
    args = p.parse_args()

    label = args.label or f"{args.agent}-{Path(args.model).name}"
    agent = make_agent(args)
    log_path = args.out or (ROOT / "outputs" / "eval" / f"{label}.jsonl")
    records, summary = evaluate(
        agent,
        games=args.games,
        seeds=default_seeds(args.games, offset=args.seed_offset),
        max_steps=args.max_steps,
        log_path=log_path,
        label=label,
    )
    summary["label"] = label
    summary["agent"] = args.agent
    print("\n" + format_summary(summary))
    out = Path(args.out).with_suffix(".summary.json") if args.out else ROOT / "outputs" / "eval" / f"{label}.summary.json"
    save_json(out, summary)
    print(f"\nsaved {out}")


if __name__ == "__main__":
    main()


