"""Rule-level tests. These must stay green before any training run."""

from __future__ import annotations

import random

import pytest

from game2048.encoding import (
    SYSTEM_PROMPT,
    format_board,
    parse_action,
    parse_board,
    symbol_to_value,
    value_to_symbol,
)
from game2048.engine import (
    Game2048,
    board_sum,
    is_game_over,
    legal_actions,
    max_tile,
    move,
    spawn_tile,
)
from game2048.heuristics import heuristic_value, potential


def row(*values: int) -> tuple[int, ...]:
    cells = list(values) + [0] * (4 - len(values))
    return tuple(cells) + (0,) * 12


def test_simple_merge_left():
    r = move(row(2, 2), "L")
    assert r.board[:4] == (4, 0, 0, 0)
    assert r.gained == 4
    assert r.moved


def test_four_equal_tiles_merge_in_pairs():
    r = move(row(2, 2, 2, 2), "L")
    assert r.board[:4] == (4, 4, 0, 0)
    assert r.gained == 8
    assert sorted(r.merges) == [4, 4]


def test_tile_merges_only_once_per_move():
    r = move(row(4, 4, 8), "L")
    assert r.board[:4] == (8, 8, 0, 0)
    assert r.gained == 8
    # A second collapse would have produced 16; it must not happen.


def test_merge_order_is_direction_first():
    r = move(row(2, 2, 4, 0), "L")
    assert r.board[:4] == (4, 4, 0, 0)
    r = move(row(0, 2, 2, 4), "R")
    assert r.board[:4] == (0, 0, 4, 4)


def test_gap_is_closed():
    r = move(row(2, 0, 0, 2), "L")
    assert r.board[:4] == (4, 0, 0, 0)


def test_right_direction():
    r = move(row(2, 2, 2, 2), "R")
    assert r.board[:4] == (0, 0, 4, 4)
    assert r.gained == 8


def test_up_and_down():
    board = [0] * 16
    board[0], board[4], board[8] = 2, 2, 4
    r = move(board, "U")
    assert r.board[0] == 4 and r.board[4] == 4 and r.board[8] == 0
    r = move(board, "D")
    # bottom-up line is [0, 4, 2, 2] -> [4, 4, 0, 0]; the two 2s merge at the bottom.
    assert r.board[8] == 4 and r.board[12] == 4
    assert r.gained == 4


def test_illegal_move_does_not_change_board():
    board = row(2, 4, 8, 16)
    r = move(board, "L")
    assert not r.moved
    assert r.board == board
    assert r.gained == 0


def test_legal_actions_and_game_over():
    board = list(row(2, 4, 8, 16))
    board[4:8] = [4, 8, 16, 32]
    board[8:12] = [8, 16, 32, 64]
    board[12:16] = [16, 32, 64, 128]
    assert is_game_over(tuple(board))
    assert legal_actions(tuple(board)) == ()

    board[1] = 2  # duplicate with the left neighbour -> a merge is available
    assert "L" in legal_actions(tuple(board)) or "R" in legal_actions(tuple(board))


def test_spawn_only_on_empty_cells():
    board = (2,) * 15 + (0,)
    rng = random.Random(0)
    new = spawn_tile(board, rng)
    assert new[15] in (2, 4)
    assert sum(1 for v in new if v == 0) == 0


def test_spawn_distribution_is_roughly_90_10():
    rng = random.Random(123)
    fours = 0
    trials = 20000
    for _ in range(trials):
        board = spawn_tile((0,) * 16, rng)
        fours += sum(1 for v in board if v == 4)
    assert 0.085 < fours / trials < 0.115


def test_episode_is_deterministic():
    def run(seed):
        game = Game2048(seed=seed)
        while not game.done:
            action = game.legal_actions[0]
            game.step(action)
        return game.board, game.score, game.steps

    assert run(7) == run(7)
    assert run(7) != run(8)


def test_illegal_move_is_penalised_and_does_not_spawn():
    game = Game2048(seed=1)
    before = game.board
    # Force a known board and a move that cannot change it.
    game.board = row(2, 4, 8, 16)
    before = game.board
    game.rng.seed(1)
    result = game.step("L")
    assert result.info.illegal
    assert result.board == before
    assert game.score == 0
    assert game.steps == 0
    assert game.illegal_moves == 1


def test_score_accumulates():
    game = Game2048(seed=2)
    game.board = row(2, 2)
    game.done = False
    result = game.step("L")
    assert result.info.gained == 4
    assert game.score == 4


def test_board_encoding_roundtrip():
    rng = random.Random(5)
    for _ in range(50):
        board = tuple(0 if rng.random() < 0.5 else 1 << rng.randint(1, 16) for _ in range(16))
        assert parse_board(format_board(board)) == board
        for value in board:
            assert symbol_to_value(value_to_symbol(value)) == value


def test_action_parsing():
    assert parse_action("L") == "L"
    assert parse_action("left") == "L"  # first U/D/L/R wins
    assert parse_action("  r\n") == "R"
    assert parse_action("nothing") is None

    from game2048.encoding import parse_action_strict

    assert parse_action_strict("L") == "L"
    assert parse_action_strict(" left ") == "L"
    assert parse_action_strict("The best move is R.") == "R"
    assert parse_action_strict("Let's think about it") is None
    assert parse_action_strict("U or D") is None


def test_prompt_lists_only_legal_moves():
    from game2048.encoding import user_prompt

    board = row(2, 4, 8, 16)
    text = user_prompt(board, score=0, steps=0, include_legal=True)
    assert "Legal:" in text
    assert "Board:" in text
    assert "Your move" not in text


def test_augmentation_commutes_with_rules():
    from game2048.augment import check_consistency, transform_action

    rng = random.Random(11)
    for _ in range(60):
        board = tuple(0 if rng.random() < 0.5 else 1 << rng.randint(1, 12) for _ in range(16))
        for k in range(8):
            assert check_consistency(board, k)
    for k in range(8):
        assert sorted(transform_action(a, k) for a in "UDLR") == sorted("UDLR")


def test_heuristics_are_finite():
    rng = random.Random(9)
    for _ in range(100):
        board = tuple(0 if rng.random() < 0.5 else 1 << rng.randint(1, 11) for _ in range(16))
        assert heuristic_value(board) == heuristic_value(board)
        assert potential(board) == potential(board)
        assert abs(heuristic_value(board)) < 1e9
