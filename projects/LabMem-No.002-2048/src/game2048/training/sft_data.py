"""On-policy SFT data generation.

Each game is played by the teacher; every visited state is a potential training
example.  Games run concurrently (one coroutine per game), moves inside a game
stay sequential because the next state depends on the previous action.

Two teachers are supported:
  * ``DeepSeekTeacher``  - API distillation (the primary source)
  * ``HeuristicTeacher`` - free expectimax fallback / volume filler
"""

from __future__ import annotations

import asyncio
import json
import random
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from ..agents.api_teacher import TeacherResponse
from ..encoding import value_to_symbol
from ..engine import ACTIONS, Game2048, legal_actions
from ..heuristics import heuristic_value
from ..utils.logging import JsonlWriter, utc_now


@dataclass
class SftConfig:
    out_dir: Path
    max_games: int = 50
    max_steps: int = 2000
    concurrency: int = 16
    min_final_tile: int = 256
    dedupe: bool = True
    include_legal: bool = True
    max_calls: int | None = None
    verify_depth: int = 0  # 0 disables the (slow) heuristic-gap annotation
    seed_offset: int = 0
    resume: bool = True
    price_in_per_mtok: float = 0.0
    price_out_per_mtok: float = 0.0

    def __post_init__(self) -> None:
        self.out_dir = Path(self.out_dir)


@dataclass
class GenerationStats:
    games_started: int = 0
    games_finished: int = 0
    games_kept: int = 0
    states_seen: int = 0
    states_written: int = 0
    duplicates: int = 0
    dropped_games: int = 0
    teacher_calls: int = 0
    teacher_errors: int = 0
    teacher_illegal: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    seconds: float = 0.0
    action_counts: dict[str, int] = field(default_factory=lambda: {a: 0 for a in ACTIONS})
    final_tiles: list[int] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["final_tile_hist"] = _hist(self.final_tiles)
        d["estimated_cost_usd"] = 0.0  # filled by caller with prices
        return d


def board_key(board: tuple[int, ...]) -> str:
    return " ".join(value_to_symbol(v) for v in board)


def _hist(values: list[int]) -> dict[int, int]:
    out: dict[int, int] = {}
    for v in values:
        out[v] = out.get(v, 0) + 1
    return dict(sorted(out.items()))


def _fallback_action(board: tuple[int, ...]) -> str:
    """Cheap legal move used only to keep a rollout alive after a teacher error."""
    from ..agents.heuristic import ExpectimaxAgent

    game = Game2048.__new__(Game2048)
    game.board = board
    agent = ExpectimaxAgent(depth=1, sample_cells=2)
    action = agent.choose(game)
    return action if action in legal_actions(board) else legal_actions(board)[0]


def _heuristic_gap(board: tuple[int, ...], action: str) -> float:
    """How much worse ``action`` is than the 2-ply best move (0 = best)."""
    from ..agents.heuristic import ExpectimaxAgent
    from ..engine import move

    agent = ExpectimaxAgent(depth=2, sample_cells=3)
    game = Game2048.__new__(Game2048)
    game.board = board
    values = {}
    for candidate in legal_actions(board):
        result = move(board, candidate)
        values[candidate] = agent._chance(result.board, 2)
    return round(values.get(action, float("-inf")) - max(values.values()), 4)


async def generate_sft(
    teacher: Any,
    config: SftConfig,
    stats: GenerationStats | None = None,
) -> GenerationStats:
    stats = stats or GenerationStats()
    config.out_dir.mkdir(parents=True, exist_ok=True)
    states_path = config.out_dir / "states.jsonl"
    games_path = config.out_dir / "games.jsonl"
    stats_path = config.out_dir / "stats.json"

    completed = _load_completed(games_path) if config.resume else set()
    seen: set[str] = set()
    if config.dedupe and config.resume and states_path.exists():
        with states_path.open("r", encoding="utf-8") as fh:
            for line in fh:
                try:
                    seen.add(json.loads(line)["board"])
                except (json.JSONDecodeError, KeyError):
                    continue

    seeds = list(range(config.seed_offset, config.seed_offset + config.max_games))
    queue = asyncio.Queue()
    for seed in seeds:
        if seed not in completed:
            queue.put_nowait(seed)

    lock = asyncio.Lock()
    call_count = {"n": 0}
    started = time.perf_counter()

    states_writer = JsonlWriter(states_path)
    games_writer = JsonlWriter(games_path)

    async def worker() -> None:
        while True:
            try:
                seed = queue.get_nowait()
            except asyncio.QueueEmpty:
                return
            try:
                await _play_one(
                    seed, teacher, config, stats, lock, call_count,
                    seen, states_writer, games_writer,
                )
            finally:
                queue.task_done()

    try:
        await asyncio.gather(*(worker() for _ in range(min(config.concurrency, max(1, len(seeds))))))
    finally:
        states_writer.close()
        games_writer.close()
        stats.seconds = time.perf_counter() - started
        stats.as_dict()
        payload = stats.as_dict()
        payload["estimated_cost_usd"] = (
            stats.prompt_tokens / 1e6 * config.price_in_per_mtok
            + stats.completion_tokens / 1e6 * config.price_out_per_mtok
        )
        payload["teacher"] = getattr(teacher, "name", type(teacher).__name__)
        payload["config"] = {k: str(v) if isinstance(v, Path) else v for k, v in asdict(config).items()}
        payload["finished_at"] = utc_now()
        stats_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    return stats


async def _play_one(
    seed: int,
    teacher: Any,
    config: SftConfig,
    stats: GenerationStats,
    lock: asyncio.Lock,
    call_count: dict[str, int],
    seen: set[str],
    states_writer: JsonlWriter,
    games_writer: JsonlWriter,
) -> None:
    game = Game2048(seed=seed, max_steps=config.max_steps)
    game_id = f"{getattr(teacher, 'name', 'teacher')}:{seed}"
    buffer: list[dict[str, Any]] = []

    async with lock:
        stats.games_started += 1

    while not game.done:
        if config.max_calls is not None and call_count["n"] >= config.max_calls:
            break
        board = game.board
        legal = legal_actions(board)
        response: TeacherResponse = await teacher.act(
            board,
            score=game.score,
            steps=game.steps,
            include_legal=config.include_legal,
        )
        async with lock:
            call_count["n"] += 1
            stats.teacher_calls += 1
            stats.prompt_tokens += response.prompt_tokens
            stats.completion_tokens += response.completion_tokens
            stats.states_seen += 1

        if response.error:
            async with lock:
                stats.teacher_errors += 1
            break

        action = response.action
        teacher_legal = action in ACTIONS and action in legal
        if action is None:
            async with lock:
                stats.teacher_errors += 1
            break
        if not teacher_legal:
            async with lock:
                stats.teacher_illegal += 1

        gap = _heuristic_gap(board, action) if config.verify_depth else None
        buffer.append(
            {
                "game_id": game_id,
                "seed": seed,
                "step": game.steps,
                "board": board_key(board),
                "score": game.score,
                "legal": "".join(legal),
                "action": action,
                "action_legal": teacher_legal,
                "teacher_raw": response.raw,
                "teacher_model": response.model,
                "heuristic_gap": gap,
                "include_legal": config.include_legal,
            }
        )

        if teacher_legal:
            game.step(action)
        else:
            # Keep the trajectory alive but mark the state as unusable.
            game.step(_fallback_action(board))

    if game.steps == 0:
        async with lock:
            stats.games_finished += 1
            stats.dropped_games += 1
        return

    async with lock:
        stats.games_finished += 1
        stats.final_tiles.append(game.best_tile)

    keep_game = game.best_tile >= config.min_final_tile
    if not keep_game:
        async with lock:
            stats.dropped_games += 1
        return

    async with lock:
        stats.games_kept += 1
        games_writer.write(
            {
                "game_id": game_id,
                "seed": seed,
                "score": game.score,
                "max_tile": game.best_tile,
                "steps": game.steps,
                "illegal": game.illegal_moves,
                "teacher": getattr(teacher, "name", ""),
            }
        )
        for record in buffer:
            if not record["action_legal"]:
                continue
            key = record["board"]
            if config.dedupe and key in seen:
                stats.duplicates += 1
                continue
            seen.add(key)
            record["final_max_tile"] = game.best_tile
            record["final_score"] = game.score
            record["game_steps"] = game.steps
            stats.states_written += 1
            stats.action_counts[record["action"]] = stats.action_counts.get(record["action"], 0) + 1
            states_writer.write(record)


def _load_completed(games_path: Path) -> set[int]:
    if not games_path.exists():
        return set()
    done: set[int] = set()
    with games_path.open("r", encoding="utf-8") as fh:
        for line in fh:
            try:
                done.add(int(json.loads(line)["seed"]))
            except (json.JSONDecodeError, KeyError, ValueError):
                continue
    return done


def make_teacher(kind: str, **kwargs: Any) -> Any:
    if kind == "api":
        from ..agents.api_teacher import DeepSeekTeacher

        return DeepSeekTeacher(**kwargs)
    if kind == "heuristic":
        from ..agents.api_teacher import HeuristicTeacher

        return HeuristicTeacher(**kwargs)
    raise ValueError(f"unknown teacher kind: {kind}")
