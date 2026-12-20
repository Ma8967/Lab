"""DAgger: label the student's own states with the teacher.

Behavioural cloning on teacher trajectories suffers from distribution shift:
the student makes a mistake, reaches a board the teacher never visited, and
then has no idea what to do.  DAgger fixes this by rolling out the *student*
and asking the teacher for the correct action at every visited state.
"""

from __future__ import annotations

import asyncio
import json
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Protocol

from ..agents.heuristic import ExpectimaxAgent
from ..encoding import value_to_symbol
from ..engine import ACTIONS, Game2048, legal_actions
from ..utils.logging import JsonlWriter, utc_now


@dataclass
class DaggerConfig:
    student_adapter: str
    out_dir: Path
    games: int = 10
    seed_offset: int = 100_000
    max_steps: int = 3000
    teacher_depth: int = 2
    teacher_sample_cells: int = 3
    student_temperature: float = 0.0
    min_final_tile: int = 0
    include_legal: bool = True
    max_seq_length: int = 160

    def __post_init__(self) -> None:
        self.out_dir = Path(self.out_dir)


@dataclass
class Label:
    action: str | None
    raw: str = ""
    model: str = ""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    error: str | None = None


class Labeler(Protocol):
    name: str

    def act(self, game: Game2048) -> Label: ...

    def close(self) -> None: ...


class HeuristicLabeler:
    def __init__(self, depth: int = 2, sample_cells: int = 3) -> None:
        self.agent = ExpectimaxAgent(depth=depth, sample_cells=sample_cells)
        self.name = self.agent.name

    def act(self, game: Game2048) -> Label:
        action = self.agent.choose(game)
        return Label(action, raw=action, model=self.name)

    def close(self) -> None:
        pass


class ApiLabeler:
    def __init__(self, **kwargs: Any) -> None:
        from ..agents.api_teacher import DeepSeekTeacher

        self.loop = asyncio.new_event_loop()
        self.teacher = DeepSeekTeacher(**kwargs)
        self.name = self.teacher.name

    def act(self, game: Game2048) -> Label:
        resp = self.loop.run_until_complete(
            self.teacher.act(game.board, game.score, game.steps, include_legal=True)
        )
        return Label(
            resp.action,
            raw=resp.raw,
            model=resp.model,
            prompt_tokens=resp.prompt_tokens,
            completion_tokens=resp.completion_tokens,
            error=resp.error,
        )

    def close(self) -> None:
        self.loop.close()


@dataclass
class DaggerStats:
    games: int = 0
    states: int = 0
    written: int = 0
    teacher_errors: int = 0
    teacher_illegal: int = 0
    agreement: int = 0
    compared: int = 0
    seconds: float = 0.0
    final_tiles: list[int] = field(default_factory=list)
    action_counts: dict[str, int] = field(default_factory=lambda: {a: 0 for a in ACTIONS})
    prompt_tokens: int = 0
    completion_tokens: int = 0


def board_key(board: tuple[int, ...]) -> str:
    return " ".join(value_to_symbol(v) for v in board)


def generate_dagger(
    config: DaggerConfig,
    labeler: Labeler,
    policy: Any,
    agent: Any,
) -> DaggerStats:
    """``policy``/``agent`` come from ``training.grpo`` (fast forward path)."""
    config.out_dir.mkdir(parents=True, exist_ok=True)
    stats = DaggerStats()
    started = time.perf_counter()
    seen: set[str] = set()

    states_path = config.out_dir / "states.jsonl"
    games_path = config.out_dir / "games.jsonl"
    states_writer = JsonlWriter(states_path)
    games_writer = JsonlWriter(games_path)
    try:
        for i in range(config.games):
            seed = config.seed_offset + i
            game = Game2048(seed=seed, max_steps=config.max_steps)
            records: list[dict[str, Any]] = []
            game_id = f"dagger:{seed}"
            stats.games += 1

            while not game.done:
                legal = game.legal_actions
                if not legal:
                    break
                label = labeler.act(game)
                stats.states += 1
                stats.prompt_tokens += label.prompt_tokens
                stats.completion_tokens += label.completion_tokens
                if label.error:
                    stats.teacher_errors += 1
                teacher_ok = label.action in ACTIONS and label.action in legal
                if label.action is not None and not teacher_ok:
                    stats.teacher_illegal += 1

                student_action = agent.choose(game)
                stats.compared += 1
                stats.agreement += int(student_action == label.action)

                if teacher_ok:
                    records.append(
                        {
                            "game_id": game_id,
                            "seed": seed,
                            "step": game.steps,
                            "board": board_key(game.board),
                            "score": game.score,
                            "legal": "".join(legal),
                            "action": label.action,
                            "action_legal": True,
                            "teacher_raw": label.raw,
                            "teacher_model": label.model,
                            "heuristic_gap": None,
                            "include_legal": config.include_legal,
                            "source": "dagger",
                        }
                    )
                game.step(student_action)

            stats.final_tiles.append(game.best_tile)
            if game.best_tile < config.min_final_tile:
                continue
            games_writer.write(
                {
                    "game_id": game_id,
                    "seed": seed,
                    "score": game.score,
                    "max_tile": game.best_tile,
                    "steps": game.steps,
                    "illegal": game.illegal_moves,
                    "teacher": labeler.name,
                    "source": "dagger",
                }
            )
            for record in records:
                key = record["board"]
                if key in seen:
                    continue
                seen.add(key)
                record["final_max_tile"] = game.best_tile
                record["final_score"] = game.score
                record["game_steps"] = game.steps
                stats.written += 1
                stats.action_counts[record["action"]] = stats.action_counts.get(record["action"], 0) + 1
                states_writer.write(record)
    finally:
        states_writer.close()
        games_writer.close()
        labeler.close()
        stats.seconds = time.perf_counter() - started
        payload = asdict(stats)
        payload["agreement_rate"] = stats.agreement / max(1, stats.compared)
        payload["final_tile_hist"] = _hist(stats.final_tiles)
        payload["finished_at"] = utc_now()
        (config.out_dir / "stats.json").write_text(
            json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8"
        )
    return stats


def _hist(values: list[int]) -> dict[int, int]:
    out: dict[int, int] = {}
    for v in values:
        out[v] = out.get(v, 0) + 1
    return dict(sorted(out.items()))
