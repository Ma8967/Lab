"""Environment and model sanity check."""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("HF_HOME", str(ROOT / ".hf"))
os.environ["NO_PROXY"] = "localhost,127.0.0.1,::1"

import torch  # noqa: E402


def main() -> None:
    print("=" * 72)
    print("python      ", sys.version.split()[0], sys.executable)
    print("torch       ", torch.__version__, "cuda", torch.version.cuda)
    print("cuda avail  ", torch.cuda.is_available())
    if torch.cuda.is_available():
        props = torch.cuda.get_device_properties(0)
        print("gpu         ", props.name, f"{props.total_memory / 1024**3:.1f} GB", f"sm_{props.major}{props.minor}")
        print("bf16        ", torch.cuda.is_bf16_supported())
        free, total = torch.cuda.mem_get_info()
        print("vram free   ", f"{free / 1024**3:.2f} / {total / 1024**3:.2f} GB")
    try:
        import transformers
        import trl
        import unsloth
        print("transformers", transformers.__version__)
        print("trl         ", trl.__version__)
        print("unsloth     ", unsloth.__version__)
    except Exception as exc:  # noqa: BLE001
        print("package check failed:", exc)

    from game2048.engine import Game2048
    from game2048.encoding import format_board
    from game2048.evaluation.harness import evaluate, format_summary
    from game2048.agents.heuristic import GreedyAgent

    game = Game2048(seed=1)
    print("\nsample board:")
    print(format_board(game.board))

    records, summary = evaluate(GreedyAgent(), games=2, progress=False)
    print("\ngreedy baseline (2 games):")
    print(format_summary(summary))

    model_dir = ROOT / "models" / "base" / "Qwen3.5-0.8B"
    weights = list(model_dir.glob("*.safetensors")) if model_dir.exists() else []
    print("\nmodel dir   ", model_dir, "weights:", [w.name for w in weights] or "not downloaded")
    if weights:
        from transformers import AutoTokenizer

        tokenizer = AutoTokenizer.from_pretrained(str(model_dir))
        from game2048.modeling import action_token_ids, render_prompt

        ids = action_token_ids(tokenizer)
        print("action ids  ", ids)
        text = render_prompt(tokenizer, game.board, score=0, steps=0)
        tokens = tokenizer(text=text, add_special_tokens=False)["input_ids"]
        print("prompt tokens", len(tokens))
        print("prompt tail  ", repr(text[-80:]))
    print("=" * 72)


if __name__ == "__main__":
    main()
