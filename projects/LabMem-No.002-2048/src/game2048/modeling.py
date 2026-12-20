"""Tokenizer/model glue shared by SFT, GRPO and evaluation.

The policy always answers with exactly one token.  Restricting the output
distribution to the four action tokens makes every rollout legal at the token
level (the environment still verifies the move) and keeps the GRPO loss
well-defined.
"""

from __future__ import annotations

from typing import Any, Sequence

import torch

from .engine import ACTIONS, Board
from .encoding import messages_for_state


def apply_chat_template(tokenizer: Any, messages: list[dict[str, str]], add_generation_prompt: bool = True) -> str:
    kwargs: dict[str, Any] = {
        "tokenize": False,
        "add_generation_prompt": add_generation_prompt,
    }
    try:
        return tokenizer.apply_chat_template(messages, enable_thinking=False, **kwargs)
    except TypeError:
        # Older templates do not know about enable_thinking.
        return tokenizer.apply_chat_template(messages, **kwargs)


def render_prompt(
    tokenizer: Any,
    board: Sequence[int],
    score: int | None = None,
    steps: int | None = None,
    include_legal: bool = True,
    legal: Sequence[str] | None = None,
    system_prompt: str | None = None,
    user_template: str | None = None,
) -> str:
    messages = messages_for_state(
        board,
        score=score,
        steps=steps,
        include_legal=include_legal,
        legal=legal,
        system_prompt=system_prompt,
        user_template=user_template,
    )
    return apply_chat_template(tokenizer, messages)


def base_tokenizer(tokenizer: Any) -> Any:
    """FastVisionModel returns a processor; the raw tokenizer is nested."""
    return getattr(tokenizer, "tokenizer", tokenizer)


def action_token_ids(tokenizer: Any) -> dict[str, int]:
    """Map U/D/L/R to a single token id. Raises if the tokenizer splits them."""
    raw = base_tokenizer(tokenizer)
    result: dict[str, int] = {}
    for action in ACTIONS:
        for text in (action, " " + action):
            ids = raw.encode(text, add_special_tokens=False)
            if len(ids) == 1:
                result[action] = ids[0]
                break
        if action not in result:
            raise RuntimeError(f"action {action!r} is not a single token: {tokenizer.encode(action, add_special_tokens=False)}")
    if len(set(result.values())) != len(ACTIONS):
        raise RuntimeError(f"action tokens are not unique: {result}")
    return result


def masked_action_log_probs(logits: torch.Tensor, allowed_ids: Sequence[int]) -> torch.Tensor:
    """Log-probabilities over the four allowed actions.

    ``logits`` is [..., vocab]. Returns [..., 4] in ACTIONS order.
    """
    index = torch.tensor(list(allowed_ids), dtype=torch.long, device=logits.device)
    selected = logits.index_select(-1, index)
    return torch.log_softmax(selected.float(), dim=-1)


def action_entropy(log_probs: torch.Tensor) -> torch.Tensor:
    return -(log_probs.exp() * log_probs).sum(dim=-1)


def tokenize_prompt(tokenizer: Any, text: str) -> list[int]:
    # FastVisionModel returns a multimodal processor. Without `return_tensors`
    # it yields nested lists ([[id, ...]]); the raw tokenizer gives a flat list.
    raw = base_tokenizer(tokenizer)
    ids = raw(text=text, add_special_tokens=False)["input_ids"]
    return ids[0] if ids and isinstance(ids[0], list) else ids


def pad_prompts(
    prompts: Sequence[Sequence[int]],
    pad_id: int,
    pad_to: int | None = None,
) -> tuple[torch.Tensor, torch.Tensor]:
    """Right-pad prompts; returns (input_ids, attention_mask).

    ``pad_to`` should be a fixed value during training.  Unsloth compiles the
    transformer blocks, and a changing sequence length invalidates the compile
    cache (which turns a 0.5 s step into tens of seconds).
    """
    lengths = [len(p) for p in prompts]
    max_len = pad_to or max(lengths)
    max_len = max(max_len, max(lengths))
    ids = torch.full((len(prompts), max_len), pad_id, dtype=torch.long)
    mask = torch.zeros((len(prompts), max_len), dtype=torch.long)
    for row, prompt in enumerate(prompts):
        ids[row, : len(prompt)] = torch.tensor(prompt, dtype=torch.long)
        mask[row, : len(prompt)] = 1
    return ids, mask
