"""2048 expert-model toolkit: rules, agents, data generation, training, evaluation."""

from .engine import (
    ACTIONS,
    Game2048,
    MoveResult,
    board_sum,
    empty_cells,
    is_game_over,
    legal_actions,
    max_tile,
    move,
    spawn_tile,
    tile_counts,
)

__all__ = [
    "ACTIONS",
    "Game2048",
    "MoveResult",
    "board_sum",
    "empty_cells",
    "is_game_over",
    "legal_actions",
    "max_tile",
    "move",
    "spawn_tile",
    "tile_counts",
]

__version__ = "0.1.0"
