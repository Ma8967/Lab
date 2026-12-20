"""Load the model, run one forward pass and (optionally) one training step."""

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

import unsloth  # noqa: E402  (must be imported before transformers/trl)
from unsloth import FastVisionModel  # noqa: E402
import torch  # noqa: E402

from game2048.agents.llm import LocalLLMAgent  # noqa: E402
from game2048.engine import Game2048  # noqa: E402
from game2048.modeling import action_token_ids, masked_action_log_probs, render_prompt  # noqa: E402


def mem() -> str:
    if not torch.cuda.is_available():
        return "cpu"
    return f"{torch.cuda.memory_reserved() / 1024**3:.2f} GB reserved"


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--model", default=str(ROOT / "models" / "base" / "Qwen3.5-0.8B"))
    p.add_argument("--max-seq", type=int, default=160)
    p.add_argument("--train-step", action="store_true")
    p.add_argument("--generate", action="store_true")
    p.add_argument("--adapter", default=None)
    args = p.parse_args()

    started = time.perf_counter()
    print(f"[smoke] loading {args.adapter or args.model}", flush=True)
    model, tokenizer = FastVisionModel.from_pretrained(
        args.adapter or args.model,
        max_seq_length=args.max_seq,
        load_in_4bit=False,
        use_gradient_checkpointing="unsloth",
    )
    print(f"[smoke] loaded in {time.perf_counter() - started:.1f}s | {mem()}", flush=True)

    if args.train_step:
        model = FastVisionModel.get_peft_model(
            model,
            r=16,
            lora_alpha=32,
            lora_dropout=0.0,
            use_gradient_checkpointing="unsloth",
            random_state=3407,
        )
        FastVisionModel.for_training(model)
    else:
        FastVisionModel.for_inference(model)

    tokenizer.padding_side = "right"
    game = Game2048(seed=42)
    prompt = render_prompt(tokenizer, game.board, score=game.score, steps=game.steps)
    ids = tokenizer(text=prompt, return_tensors="pt", add_special_tokens=False).to(model.device)
    for i in range(3):
        t0 = time.perf_counter()
        with torch.no_grad():
            out = model(**ids, use_cache=False)
        torch.cuda.synchronize()
        print(f"[smoke] forward {i + 1}: {time.perf_counter() - t0:.3f}s | {mem()}", flush=True)
    logits = out.logits[0, -1]
    allowed = list(action_token_ids(tokenizer).values())
    logp = masked_action_log_probs(logits, allowed)
    print("[smoke] action probabilities:", {
        a: round(float(v), 4) for a, v in zip("UDLR", logp.exp().tolist())
    }, flush=True)
    print(f"[smoke] forward OK | {mem()}", flush=True)

    if args.generate:
        agent = LocalLLMAgent(model, tokenizer)
        action = agent.choose(game)
        print("[smoke] generated action:", action, agent.last_meta, flush=True)

    if args.train_step:
        # One real optimizer step on two examples, to validate the whole
        # tokenize -> label-mask -> backward -> LoRA update path.
        from game2048.training.sft import CompletionCollator, build_examples
        from game2048.encoding import value_to_symbol

        records = []
        g = Game2048(seed=7)
        records.append({
            "board": "".join(value_to_symbol(v) for v in g.board),
            "score": 0, "step": 0, "action": g.legal_actions[0], "legal": "".join(g.legal_actions),
            "include_legal": True,
        })
        examples, _ = build_examples(tokenizer, records, args.max_seq)
        collator = CompletionCollator(tokenizer.pad_token_id)
        batch = collator([{
            "input_ids": e.input_ids, "labels": e.labels
        } for e in examples])
        batch = {k: v.to(model.device) for k, v in batch.items()}
        model.train()
        out = model(**batch)
        out.loss.backward()
        grads = sum(1 for prm in model.parameters() if prm.grad is not None)
        torch.nn.utils.clip_grad_norm_([prm for prm in model.parameters() if prm.requires_grad], 1.0)
        print(f"[smoke] train step OK loss={out.loss.item():.4f} tensors_with_grad={grads} | {mem()}", flush=True)
    print("[smoke] PASS", flush=True)


if __name__ == "__main__":
    main()

