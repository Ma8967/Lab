"""Classical baselines on identical seeds (random / greedy / expectimax)."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
os.environ["NO_PROXY"] = "localhost,127.0.0.1,::1"

from game2048.agents.heuristic import ExpectimaxAgent, GreedyAgent, RandomAgent  # noqa: E402
from game2048.evaluation.harness import default_seeds, evaluate  # noqa: E402


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--games", type=int, default=5)
    p.add_argument("--expectimax-depth", type=int, default=2)
    p.add_argument("--sample-cells", type=int, default=4)
    p.add_argument("--out", default="outputs/eval/baselines.json")
    args = p.parse_args()

    agents = [
        RandomAgent(seed=3407),
        GreedyAgent(),
        ExpectimaxAgent(depth=args.expectimax_depth, sample_cells=args.sample_cells),
    ]
    results = {}
    for agent in agents:
        print(f"\n=== {agent.name} ===", flush=True)
        started = time.perf_counter()
        _, summary = evaluate(
            agent,
            games=args.games,
            seeds=default_seeds(args.games, offset=0),
            label=agent.name,
        )
        results[agent.name] = summary
        print(
            f"{agent.name}: score {summary['score_mean']:.0f} "
            f"tile {summary['max_tile_mean']:.0f} "
            f"reach2048 {summary['reach_2048']:.0%} "
            f"({time.perf_counter() - started:.1f}s)",
            flush=True,
        )

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"\nsaved {out}")


if __name__ == "__main__":
    main()
