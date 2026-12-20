"""Board evaluation used by the heuristic teacher, rewards and baselines."""

from __future__ import annotations

import math
from typing import Sequence

from .engine import SIZE, Board, empty_cells, log2_tile, max_tile

# Weights follow the classic "2048 AI" heuristics, lightly retuned.
W_EMPTY = 2.7
W_MONO = 1.0
W_SMOOTH = 0.1
W_CORNER = 1.0
W_SNAKE = 0.5
W_MERGE = 0.3


def _rows(board: Sequence[int]) -> list[list[int]]:
    return [[board[r * SIZE + c] for c in range(SIZE)] for r in range(SIZE)]


def _cols(board: Sequence[int]) -> list[list[int]]:
    return [[board[r * SIZE + c] for r in range(SIZE)] for c in range(SIZE)]


def smoothness(board: Sequence[int]) -> float:
    """Sum of log2 differences between adjacent tiles (lower is better)."""
    total = 0.0
    for line in _rows(board) + _cols(board):
        for a, b in zip(line, line[1:]):
            if a and b:
                total -= abs(log2_tile(a) - log2_tile(b))
    return total


def monotonicity(board: Sequence[int]) -> float:
    """Reward lines that are consistently increasing or decreasing."""
    total = 0.0
    for line in _rows(board) + _cols(board):
        inc = dec = 0.0
        for a, b in zip(line, line[1:]):
            if a and b:
                if a > b:
                    dec += log2_tile(a) - log2_tile(b)
                else:
                    inc += log2_tile(b) - log2_tile(a)
        total -= min(inc, dec)
    return total


def corner_bonus(board: Sequence[int]) -> float:
    m = max_tile(board)
    if not m:
        return 0.0
    corners = (board[0], board[SIZE - 1], board[-SIZE], board[-1])
    if max(corners) == m:
        return log2_tile(m)
    return 0.0


def snake_value(board: Sequence[int]) -> float:
    """Weighted sum along a serpentine path; rewards keeping tiles ordered."""
    path = []
    for r in range(SIZE):
        cols = range(SIZE) if r % 2 == 0 else range(SIZE - 1, -1, -1)
        path.extend(r * SIZE + c for c in cols)
    weights = [4 ** (SIZE - 1 - (i // SIZE)) for i in range(len(path))]
    total = 0.0
    for idx, weight in zip(path, weights):
        if board[idx]:
            total += weight * (log2_tile(board[idx]) ** 2)
    return total / 1e5


def merge_potential(board: Sequence[int]) -> float:
    pairs = 0
    for line in _rows(board) + _cols(board):
        pairs += sum(1 for a, b in zip(line, line[1:]) if a and a == b)
    return float(pairs)


def heuristic_value(board: Sequence[int]) -> float:
    """Higher is better. Scale is roughly ~10-60 for playable boards."""
    empties = empty_cells(board)
    return (
        W_EMPTY * math.log(1.0 + empties)
        + W_MONO * monotonicity(board)
        + W_SMOOTH * smoothness(board)
        + W_CORNER * corner_bonus(board)
        + W_SNAKE * snake_value(board)
        + W_MERGE * merge_potential(board)
    )


def potential(board: Board) -> float:
    """Potential function for potential-based reward shaping.

    F(s, s') = gamma * phi(s') - phi(s) keeps the optimal policy unchanged.
    Normalised so a typical step contributes roughly O(0.1-1).
    """
    empties = empty_cells(board)
    m = max_tile(board)
    value = (
        0.6 * math.log(1.0 + empties)
        + 0.12 * monotonicity(board)
        + 0.02 * smoothness(board)
        + 0.15 * corner_bonus(board) / 11.0
    )
    if m:
        value += 0.35 * math.log2(m)
    return value


def tile_entropy(board: Sequence[int]) -> float:
    counts: dict[int, int] = {}
    for v in board:
        if v:
            counts[v] = counts.get(v, 0) + 1
    total = sum(counts.values())
    if total == 0:
        return 0.0
    return -sum((c / total) * math.log(c / total) for c in counts.values())
