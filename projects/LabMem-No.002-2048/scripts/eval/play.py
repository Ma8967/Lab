"""Watch the trained model play 2048 in the terminal."""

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
import torch  # noqa: E402

from game2048.agents.heuristic import GreedyAgent  # noqa: E402,F401
from game2048.agents.llm import LocalLLMAgent, load_for_inference  # noqa: E402
from game2048.encoding import format_board_values  # noqa: E402
from game2048.engine import Game2048  # noqa: E402


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument(
        "--model",
        default=str(ROOT / "models" / "deployed" / "Qwen3.5-0.8B-2048-Best"),
    )
    p.add_argument("--seed", type=int, default=None)
    p.add_argument("--temperature", type=float, default=0.0)
    p.add_argument("--delay", type=float, default=0.3)
    p.add_argument("--step", action="store_true", help="press Enter between moves")
    p.add_argument("--max-steps", type=int, default=5000)
    p.add_argument("--max-seq", type=int, default=160)
    p.add_argument("--symmetry-ensemble", action="store_true")
    p.add_argument("--hybrid", action="store_true", help="model + expectimax hybrid")
    p.add_argument("--depth", type=int, default=2)
    p.add_argument("--sample-cells", type=int, default=4)
    p.add_argument("--hybrid-threshold", type=float, default=0.55)
    args = p.parse_args()

    model, tokenizer = load_for_inference(args.model, max_seq_length=args.max_seq)
    agent = LocalLLMAgent(
        model,
        tokenizer,
        temperature=args.temperature,
        symmetry_ensemble=args.symmetry_ensemble,
    )
    if args.hybrid:
        from game2048.agents.heuristic import ExpectimaxAgent
        from game2048.agents.hybrid import HybridAgent

        agent = HybridAgent(
            agent,
            ExpectimaxAgent(depth=args.depth, sample_cells=args.sample_cells),
            threshold=args.hybrid_threshold,
        )

    seed = args.seed if args.seed is not None else int(time.time()) % 100000
    game = Game2048(seed=seed, max_steps=args.max_steps)
    mode = "hybrid" if args.hybrid else "model"
    print(f"seed={seed}  mode={mode}  model={args.model}\n")
    try:
        while not game.done:
            print("\033[2J\033[H", end="")  # clear screen
            print(format_board_values(game.board))
            print(f"\nscore={game.score}  moves={game.steps}  max_tile={game.best_tile}")
            action = agent.choose(game)
            probs = agent.last_meta.get("action_probs", {})
            source = agent.last_meta.get("source")
            confidence = agent.last_meta.get("confidence")
            print(f"action: {action}   source={source}   confidence={confidence}   probs={probs}")
            if args.step:
                input("press Enter...")
            elif args.delay:
                time.sleep(args.delay)
            game.step(action)
    except KeyboardInterrupt:
        pass
    print("\n" + format_board_values(game.board))
    print(f"final score={game.score} moves={game.steps} max_tile={game.best_tile}")


if __name__ == "__main__":
    main()


