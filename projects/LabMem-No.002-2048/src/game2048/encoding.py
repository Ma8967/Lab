"""Board text encoding and prompt construction.

A tile is encoded as its base-2 exponent in decimal, so a whole 4x4 board is
16 small numbers:

    0 -> empty      1 -> 2      2 -> 4      ...   10 -> 1024   11 -> 2048
    12 -> 4096      ...         17 -> 131072

This matters for a 0.8B model: large integers such as ``65536`` would be split
into several tokens and are hard to compare, while exponents stay tiny.  The
system prompt explains the mapping in one short sentence.
"""

from __future__ import annotations

from typing import Iterable, Sequence

from .engine import ACTIONS, N_CELLS, SIZE, Board, legal_actions, max_tile

MAX_EXPONENT = 17


def value_to_symbol(value: int) -> str:
    if value <= 0:
        return "0"
    exponent = value.bit_length() - 1
    if exponent > MAX_EXPONENT:
        raise ValueError(f"tile {value} is too large to encode")
    return str(exponent)


def symbol_to_value(symbol: str) -> int:
    if symbol in (".", ""):
        return 0
    exponent = int(symbol)
    if exponent < 0 or exponent > MAX_EXPONENT:
        raise ValueError(f"invalid cell symbol: {symbol!r}")
    return 0 if exponent == 0 else 1 << exponent


def format_board(board: Sequence[int]) -> str:
    rows = []
    for r in range(SIZE):
        rows.append(" ".join(value_to_symbol(board[r * SIZE + c]) for c in range(SIZE)))
    return "\n".join(rows)


def format_board_values(board: Sequence[int]) -> str:
    """Human-readable board with real tile values (for the terminal UI)."""
    rows = []
    for r in range(SIZE):
        rows.append(
            " ".join(f"{board[r * SIZE + c] if board[r * SIZE + c] else '.':>5}" for c in range(SIZE))
        )
    return "\n".join(rows)


def parse_board(text: str) -> Board:
    cells = [symbol_to_value(token) for token in text.split()]
    if len(cells) != N_CELLS:
        raise ValueError(f"expected {N_CELLS} cell symbols, got {len(cells)}")
    return tuple(cells)


SYSTEM_PROMPT = """2048. Cell = log2(tile): 0 empty, 1=2, 2=4, 3=8, 10=1024, 11=2048, 12=4096. Slide all tiles U/D/L/R; equal tiles merge once. Reply one letter."""

# Default user template.  It reproduces ``state_text`` exactly, so the model
# sees the same format it was trained on.  Custom templates may use
# {board}, {board_values}, {legal}, {steps} and {score}.
USER_PROMPT_TEMPLATE = """Board:
{board}
Legal: {legal}
Move {steps}  Score {score}"""


def board_text(board: Sequence[int]) -> str:
    return format_board(board)


def state_text(
    board: Sequence[int],
    score: int | None = None,
    steps: int | None = None,
    legal: Iterable[str] | None = None,
    include_legal: bool = True,
) -> str:
    parts = ["Board:", format_board(board)]
    if include_legal:
        moves = tuple(legal) if legal is not None else legal_actions(board)
        parts.append("Legal: " + " ".join(moves if moves else ("none",)))
    meta = []
    if steps is not None:
        meta.append(f"Move {steps}")
    if score is not None:
        meta.append(f"Score {score}")
    if meta:
        parts.append("  ".join(meta))
    return "\n".join(parts)


def user_prompt(
    board: Sequence[int],
    score: int | None = None,
    steps: int | None = None,
    include_legal: bool = True,
    legal: Iterable[str] | None = None,
    template: str | None = None,
) -> str:
    if template is None:
        return state_text(board, score=score, steps=steps, legal=legal, include_legal=include_legal)
    moves = tuple(legal) if legal is not None else legal_actions(board)
    fields = {
        "board": format_board(board),
        "board_values": format_board_values(board),
        "legal": " ".join(moves) if moves else "none",
        "steps": "" if steps is None else steps,
        "score": "" if score is None else score,
    }
    try:
        return template.format(**fields)
    except (KeyError, IndexError, ValueError) as exc:
        raise ValueError(f"invalid user prompt template: {exc}") from exc


def messages_for_state(
    board: Sequence[int],
    score: int | None = None,
    steps: int | None = None,
    include_legal: bool = True,
    legal: Iterable[str] | None = None,
    system_prompt: str | None = None,
    user_template: str | None = None,
) -> list[dict[str, str]]:
    system = SYSTEM_PROMPT if system_prompt is None else system_prompt
    messages: list[dict[str, str]] = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append(
        {
            "role": "user",
            "content": user_prompt(
                board,
                score=score,
                steps=steps,
                include_legal=include_legal,
                legal=legal,
                template=user_template,
            ),
        }
    )
    return messages


def parse_action(text: str) -> str | None:
    """Extract the first U/D/L/R from a completion, case-insensitive."""
    for ch in text:
        up = ch.upper()
        if up in ACTIONS:
            return up
    return None


def parse_action_strict(text: str) -> str | None:
    """Strict parser for teacher replies.

    Unlike ``parse_action`` this rejects ambiguous text such as "Let's think",
    where the first letter happens to be L.  Accepts "L", " Left ", "LEFT" and
    a single standalone action letter; returns None for anything ambiguous.
    """
    import re

    s = text.strip().upper()
    if s in ACTIONS:
        return s
    names = {"UP": "U", "DOWN": "D", "LEFT": "L", "RIGHT": "R"}
    if s in names:
        return names[s]
    matches = re.findall(r"(?<![A-Z])([UDLR])(?![A-Z])", s)
    return matches[0] if len(matches) == 1 else None


def action_index(action: str) -> int:
    return ACTIONS.index(action)


def board_stats(board: Sequence[int]) -> dict[str, int]:
    return {
        "max_tile": max_tile(board),
        "empty": sum(1 for v in board if v == 0),
    }
