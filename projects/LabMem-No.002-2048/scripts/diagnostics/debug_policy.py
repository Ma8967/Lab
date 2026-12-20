"""Inspect the trained policy on a real game and on held-out data."""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("HF_HOME", str(ROOT / ".hf"))
os.environ["NO_PROXY"] = "localhost,127.0.0.1,::1"

import unsloth  # noqa: E402,F401

from game2048.agents.heuristic import GreedyAgent  # noqa: E402
from game2048.agents.llm import LocalLLMAgent, load_for_inference  # noqa: E402
from game2048.encoding import format_board  # noqa: E402
from game2048.engine import Game2048  # noqa: E402
from game2048.training.sft import action_accuracy, build_examples, load_records  # noqa: E402


def main() -> None:
    adapter = sys.argv[1] if len(sys.argv) > 1 else str(ROOT / "outputs" / "checkpoints" / "sft" / "sft_v5")
    model, tokenizer = load_for_inference(adapter, max_seq_length=160)
    agent = LocalLLMAgent(model, tokenizer, temperature=0.0)
    greedy = GreedyAgent()

    game = Game2048(seed=12345)
    agree = total = 0
    for i in range(40):
        if game.done:
            break
        action = agent.choose(game)
        teacher = greedy.choose(game)
        total += 1
        agree += action == teacher
        print(f"\nstep {i} score={game.score}")
        print(format_board(game.board))
        print(f"model={action} probs={agent.last_meta['action_probs']} greedy={teacher}")
        game.step(action)
    print(f"\nagreement with greedy over {total} moves: {agree}/{total}")

    val_path = ROOT / "data" / "smoke" / "sft_4k" / "val.jsonl"
    if val_path.exists():
        examples, _ = build_examples(tokenizer, load_records(val_path), 160)
        print("held-out action accuracy:", action_accuracy(model, tokenizer, examples))


if __name__ == "__main__":
    main()
