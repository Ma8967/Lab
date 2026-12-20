"""Classical 2048 agents used for baselines and SFT data generation."""

from __future__ import annotations

import random
from typing import Sequence

from ..engine import ACTIONS, Board, Game2048, move
from ..heuristics import heuristic_value


class RandomAgent:
    name = "random"

    def __init__(self, seed: int | None = None) -> None:
        self.rng = random.Random(seed)

    def choose(self, game: Game2048) -> str:
        return self.rng.choice(game.legal_actions)


class GreedyAgent:
    """One-ply agent with expected spawn value (fast, surprisingly strong)."""

    name = "greedy"

    def choose(self, game: Game2048) -> str:
        best_action, best_value = None, float("-inf")
        for action in game.legal_actions:
            result = move(game.board, action)
            value = _spawn_expectation(result.board)
            if value > best_value:
                best_action, best_value = action, value
        return best_action or "L"


class ExpectimaxAgent:
    """Expectimax with a deterministic sample of spawn cells.

    ``depth`` counts player moves. depth=1 is greedy-with-chance, depth=2/3
    are progressively stronger. ``sample_cells`` trades accuracy for speed.
    """

    def __init__(self, depth: int = 2, sample_cells: int | None = 4) -> None:
        self.depth = depth
        self.sample_cells = sample_cells
        self.name = f"expectimax-d{depth}"

    def choose(self, game: Game2048) -> str:
        best_action, best_value = None, float("-inf")
        for action in game.legal_actions:
            result = move(game.board, action)
            value = self._chance(result.board, self.depth, root=True)
            if value > best_value:
                best_action, best_value = action, value
        return best_action or "L"

    # -- search ------------------------------------------------------------
    def _chance(self, board: Board, depth: int, root: bool = False) -> float:
        empties = [i for i, v in enumerate(board) if v == 0]
        if not empties or depth <= 0:
            return heuristic_value(board)
        if self.sample_cells and len(empties) > self.sample_cells:
            step = len(empties) / self.sample_cells
            empties = [empties[int(i * step)] for i in range(self.sample_cells)]
        total = 0.0
        for cell in empties:
            for value, prob in ((2, 0.9), (4, 0.1)):
                child = list(board)
                child[cell] = value
                total += prob * self._max(tuple(child), depth - 1)
        return total / len(empties)

    def _max(self, board: Board, depth: int) -> float:
        if depth <= 0:
            return heuristic_value(board)
        best = float("-inf")
        for action in ACTIONS:
            result = move(board, action)
            if not result.moved:
                continue
            best = max(best, self._chance(result.board, depth))
        return heuristic_value(board) if best == float("-inf") else best


def _spawn_expectation(board: Board) -> float:
    empties = [i for i, v in enumerate(board) if v == 0]
    if not empties:
        return heuristic_value(board)
    total = 0.0
    for cell in empties:
        for value, prob in ((2, 0.9), (4, 0.1)):
            child = list(board)
            child[cell] = value
            total += prob * heuristic_value(child)
    return total / len(empties)
