"""Dihedral (8-fold) symmetry augmentation for 2048.

The rules are invariant under rotations and reflections of the board, provided
the action is transformed with the same symmetry.  This multiplies the teacher
data by 8 for free and is the cheapest way to improve a small model's
generalisation.
"""

from __future__ import annotations

from typing import Sequence

from .engine import ACTIONS, SIZE, Board, move
from .encoding import value_to_symbol

_ROT = {"U": "R", "R": "D", "D": "L", "L": "U"}
_FLIP = {"U": "U", "D": "D", "L": "R", "R": "L"}


def _transform_index(index: int, k: int) -> int:
    """Map an old cell index to its new index for symmetry ``k`` in 0..7."""
    r, c = divmod(index, SIZE)
    if k >= 4:
        c = SIZE - 1 - c
        k -= 4
    for _ in range(k):
        r, c = c, SIZE - 1 - r  # 90 degrees clockwise
    return r * SIZE + c


_PERMUTATIONS = [[_transform_index(i, k) for i in range(SIZE * SIZE)] for k in range(8)]


def transform_board(board: Sequence[int], k: int) -> Board:
    out = [0] * (SIZE * SIZE)
    perm = _PERMUTATIONS[k % 8]
    for old_index, value in enumerate(board):
        out[perm[old_index]] = value
    return tuple(out)


def transform_action(action: str, k: int) -> str:
    k %= 8
    if k >= 4:
        action = _FLIP[action]
        k -= 4
    for _ in range(k):
        action = _ROT[action]
    return action


def transform_legal(legal: Sequence[str], k: int) -> tuple[str, ...]:
    transformed = {transform_action(a, k) for a in legal}
    return tuple(a for a in ACTIONS if a in transformed)


def board_to_text(board: Sequence[int]) -> str:
    return " ".join(value_to_symbol(v) for v in board)


def transform_record(record: dict, k: int) -> dict:
    """Return a copy of an SFT record with board/action/legal transformed."""
    from .encoding import parse_board

    board = parse_board(record["board"])
    legal = tuple(record.get("legal", "UDLR"))
    return {
        **record,
        "board": board_to_text(transform_board(board, k)),
        "action": transform_action(record["action"], k),
        "legal": "".join(transform_legal(legal, k)),
    }


def check_consistency(board: Board, k: int) -> bool:
    """Rules must commute with the symmetry (used by the tests)."""
    for action in ACTIONS:
        lhs = move(transform_board(board, k), transform_action(action, k)).board
        rhs = transform_board(move(board, action).board, k)
        if lhs != rhs:
            return False
    return True
