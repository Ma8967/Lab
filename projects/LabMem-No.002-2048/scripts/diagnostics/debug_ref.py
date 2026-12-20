"""Check that the frozen reference adapter really matches the SFT policy."""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("HF_HOME", str(ROOT / ".hf"))
os.environ["NO_PROXY"] = "localhost,127.0.0.1,::1"

import unsloth  # noqa: E402,F401
from unsloth import FastVisionModel  # noqa: E402
import torch  # noqa: E402

from game2048.training.grpo import ActionPolicy, GrpoConfig, load_policy  # noqa: E402


def main() -> None:
    cfg = GrpoConfig(
        sft_adapter=str(ROOT / "outputs" / "checkpoints" / "sft" / "sft_v5"),
        kl_coef=0.01,
        max_seq_length=160,
    )
    policy, ref = load_policy(cfg)
    print("active adapter:", policy.model.active_adapter, "ref:", ref)

    sd = policy.model.state_dict()
    diffs = []
    for key, tensor in sd.items():
        if ".default." in key:
            ref_key = key.replace(".default.", ".ref.")
            if ref_key in sd:
                diffs.append(float((tensor - sd[ref_key]).abs().max().item()))
    print(f"adapter tensors compared: {len(diffs)}  max_diff={max(diffs):.6g}  mean_diff={sum(diffs)/len(diffs):.6g}")

    # Same prompt, both adapters -> logits must be identical if ref == policy.
    from game2048.engine import Game2048
    from game2048.modeling import action_token_ids, masked_action_log_probs, render_prompt, tokenize_prompt

    game = Game2048(seed=1)
    prompt = render_prompt(policy.tokenizer, game.board, 0, 0)
    ids = torch.tensor([tokenize_prompt(policy.tokenizer, prompt)], device=policy.device)
    mask = torch.ones_like(ids)

    def logits_with(adapter):
        ctx = policy.adapter(adapter)
        with ctx, torch.no_grad():
            out = policy.model(input_ids=ids, attention_mask=mask, use_cache=False)
        return out.logits[0, -1]

    a = logits_with(None)
    b = logits_with("ref")
    print("logits max diff:", float((a - b).abs().max()))
    allowed = list(action_token_ids(policy.tokenizer).values())
    pa = masked_action_log_probs(a, allowed).exp()
    pb = masked_action_log_probs(b, allowed).exp()
    print("policy probs:", [round(float(x), 4) for x in pa])
    print("ref    probs:", [round(float(x), 4) for x in pb])


if __name__ == "__main__":
    main()

