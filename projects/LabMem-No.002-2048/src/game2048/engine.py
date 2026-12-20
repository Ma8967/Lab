"""Canonical, dependency-free 2048 rules engine.

The engine is the single source of truth for the whole project: SFT data
generation, GRPO environments and evaluation all call these functions.

Conventions
-----------
* A board is a tuple of 16 ints (row-major), each 0 or a power of two.
* Actions are the single letters ``U``, ``D``, ``L``, ``R``.
* Score follows the official rules: merging two tiles adds the merged value.
* A move that does not change the board is *illegal*: no tile is spawned.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Iterable, Sequence

SIZE = 4
N_CELLS = SIZE * SIZE
ACTIONS: tuple[str, str, str, str] = ("U", "D", "L", "R")
ACTION_SET = frozenset(ACTIONS)

Board = tuple[int, ...]
EMPTY_BOARD: Board = (0,) * N_CELLS


# ---------------------------------------------------------------------------
# Moves
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class MoveResult:
    board: Board
    gained: int
    moved: bool
    merges: tuple[int, ...]  # values produced by merges on this move


def _line_indices(action: str) -> list[list[int]]:
    """Return cell indices for each line, ordered in the direction of travel."""
    if action == "L":
        return [[r * SIZE + c for c in range(SIZE)] for r in range(SIZE)]
    if action == "R":
        return [[r * SIZE + c for c in range(SIZE - 1, -1, -1)] for r in range(SIZE)]
    if action == "U":
        return [[r * SIZE + c for r in range(SIZE)] for c in range(SIZE)]
    if action == "D":
        return [[r * SIZE + c for r in range(SIZE - 1, -1, -1)] for c in range(SIZE)]
    raise ValueError(f"unknown action: {action!r}")


_LINE_IDX = {a: _line_indices(a) for a in ACTIONS}


def _collapse_left(line: Sequence[int]) -> tuple[list[int], int, list[int]]:
    """Slide/merge one line towards index 0. Each tile merges at most once."""
    values = [v for v in line if v]
    out: list[int] = []
    merges: list[int] = []
    gained = 0
    i = 0
    while i < len(values):
        if i + 1 < len(values) and values[i] == values[i + 1]:
            merged = values[i] * 2
            out.append(merged)
            merges.append(merged)
            gained += merged
            i += 2
        else:
            out.append(values[i])
            i += 1
    out.extend([0] * (SIZE - len(out)))
    return out, gained, merges


def move(board: Sequence[int], action: str) -> MoveResult:
    """Apply ``action`` to ``board`` and return the resulting board."""
    if action not in ACTION_SET:
        raise ValueError(f"unknown action: {action!r}")
    src = tuple(board)
    if len(src) != N_CELLS:
        raise ValueError(f"board must have {N_CELLS} cells, got {len(src)}")

    dst = [0] * N_CELLS
    gained = 0
    merges: list[int] = []
    for indices in _LINE_IDX[action]:
        line = [src[i] for i in indices]
        new_line, g, m = _collapse_left(line)
        for pos, value in zip(indices, new_line):
            dst[pos] = value
        gained += g
        merges.extend(m)

    out = tuple(dst)
    return MoveResult(board=out, gained=gained, moved=out != src, merges=tuple(merges))


def legal_actions(board: Sequence[int]) -> tuple[str, ...]:
    """Actions that would change the board (state-dependent action mask)."""
    return tuple(a for a in ACTIONS if move(board, a).moved)


def is_game_over(board: Sequence[int]) -> bool:
    return not legal_actions(board)


# ---------------------------------------------------------------------------
# Spawning
# ---------------------------------------------------------------------------


def spawn_tile(
    board: Sequence[int],
    rng: random.Random,
    p_four: float = 0.1,
) -> Board:
    """Place a 2 (``1 - p_four``) or 4 (``p_four``) in a uniformly random empty cell."""
    empties = [i for i, v in enumerate(board) if v == 0]
    if not empties:
        return tuple(board)
    cell = rng.choice(empties)
    value = 4 if rng.random() < p_four else 2
    out = list(board)
    out[cell] = value
    return tuple(out)


# ---------------------------------------------------------------------------
# Statistics used by rewards, heuristics and logging
# ---------------------------------------------------------------------------


def max_tile(board: Sequence[int]) -> int:
    return max(board) if board else 0


def empty_cells(board: Sequence[int]) -> int:
    return sum(1 for v in board if v == 0)


def tile_counts(board: Sequence[int]) -> dict[int, int]:
    counts: dict[int, int] = {}
    for v in board:
        if v:
            counts[v] = counts.get(v, 0) + 1
    return dict(sorted(counts.items()))


def log2_tile(value: int) -> int:
    return 0 if value <= 0 else value.bit_length() - 1


def board_sum(board: Sequence[int]) -> int:
    return sum(board)


# ---------------------------------------------------------------------------
# Environment
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class StepInfo:
    action: str
    illegal: bool
    gained: int
    merged: tuple[int, ...]
    spawned: int
    max_tile: int
    empty_cells: int
    score: int
    steps: int


@dataclass(frozen=True)
class StepResult:
    board: Board
    reward: float
    done: bool
    info: StepInfo


class Game2048:
    """Stateful episode wrapper.

    Illegal moves are counted and returned with a small negative reward but do
    not advance the game (no spawn). The episode can optionally terminate after
    too many consecutive illegal moves, which prevents a policy from stalling.
    """

    def __init__(
        self,
        seed: int | None = None,
        p_four: float = 0.1,
        illegal_penalty: float = 1.0,
        max_consecutive_illegal: int = 5,
        max_steps: int | None = None,
    ) -> None:
        self.seed = seed
        self.p_four = p_four
        self.illegal_penalty = illegal_penalty
        self.max_consecutive_illegal = max_consecutive_illegal
        self.max_steps = max_steps
        self.rng = random.Random(seed)
        self.reset(seed)

    # -- lifecycle ---------------------------------------------------------
    def reset(self, seed: int | None = None) -> Board:
        if seed is not None:
            self.seed = seed
        self.rng.seed(self.seed)
        board: Board = EMPTY_BOARD
        board = spawn_tile(board, self.rng, self.p_four)
        board = spawn_tile(board, self.rng, self.p_four)
        self.board = board
        self.score = 0
        self.steps = 0
        self.illegal_moves = 0
        self.consecutive_illegal = 0
        self.best_tile = max_tile(board)
        self.done = is_game_over(board)
        return self.board

    def step(self, action: str) -> StepResult:
        if self.done:
            raise RuntimeError("step() called on a finished episode")

        action = action.strip().upper()[:1]
        result = move(self.board, action) if action in ACTION_SET else None

        if result is None or not result.moved:
            self.illegal_moves += 1
            self.consecutive_illegal += 1
            done = self.consecutive_illegal >= self.max_consecutive_illegal
            info = StepInfo(
                action=action,
                illegal=True,
                gained=0,
                merged=(),
                spawned=0,
                max_tile=max_tile(self.board),
                empty_cells=empty_cells(self.board),
                score=self.score,
                steps=self.steps,
            )
            self.done = done
            return StepResult(self.board, -self.illegal_penalty, done, info)

        self.consecutive_illegal = 0
        self.board = result.board
        self.score += result.gained
        self.steps += 1
        spawned = spawn_tile(self.board, self.rng, self.p_four)
        self.board = spawned
        self.best_tile = max(self.best_tile, max_tile(self.board))
        self.done = is_game_over(self.board)
        if self.max_steps is not None and self.steps >= self.max_steps:
            self.done = True

        info = StepInfo(
            action=action,
            illegal=False,
            gained=result.gained,
            merged=result.merges,
            spawned=1,
            max_tile=max_tile(self.board),
            empty_cells=empty_cells(self.board),
            score=self.score,
            steps=self.steps,
        )
        return StepResult(self.board, float(result.gained), self.done, info)

    # -- observation -------------------------------------------------------
    @property
    def legal_actions(self) -> tuple[str, ...]:
        return legal_actions(self.board)

    def clone(self) -> "Game2048":
        other = Game2048.__new__(Game2048)
        other.__dict__ = self.__dict__.copy()
        other.rng = random.Random()
        other.rng.setstate(self.rng.getstate())
        return other


# ---------------------------------------------------------------------------
# Deterministic replay helper (used for seeds and evaluation)
# ---------------------------------------------------------------------------


def play_actions(seed: int, actions: Iterable[str], p_four: float = 0.1) -> Game2048:
    game = Game2048(seed=seed, p_four=p_four)
    for action in actions:
        if game.done:
            break
        game.step(action)
    return game
