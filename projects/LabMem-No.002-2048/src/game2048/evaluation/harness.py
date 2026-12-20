"""Quantitative evaluation of any agent (random, heuristic, LLM)."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Iterable, Protocol

from ..engine import ACTIONS, Game2048, tile_counts
from ..utils.logging import EpisodeRecord, JsonlWriter, summarize


class Agent(Protocol):
    def choose(self, game: Game2048) -> str: ...


DEFAULT_EVAL_GAMES = 20


def default_seeds(n: int, offset: int = 0) -> list[int]:
    """Fixed seeds so baselines are directly comparable across checkpoints."""
    return [10_000 + offset + i for i in range(n)]


def run_game(
    agent: Agent,
    seed: int,
    max_steps: int | None = None,
    p_four: float = 0.1,
) -> EpisodeRecord:
    game = Game2048(seed=seed, p_four=p_four, max_steps=max_steps)
    started = time.perf_counter()
    move_counts: dict[str, int] = {a: 0 for a in ACTIONS}
    while not game.done:
        action = agent.choose(game)
        if action not in ACTIONS:
            # Feed an impossible action so the env records the penalty without
            # crashing on model output such as "I choose left".
            action = "X"
        result = game.step(action)
        if not result.info.illegal:
            move_counts[result.info.action] += 1
    elapsed = time.perf_counter() - started

    meta: dict[str, Any] = {}
    last_meta = getattr(agent, "last_meta", None)
    if isinstance(last_meta, dict):
        meta.update(last_meta)

    return EpisodeRecord(
        seed=seed,
        score=game.score,
        max_tile=max(game.best_tile, max(game.board)),
        steps=game.steps,
        illegal_moves=game.illegal_moves,
        seconds=elapsed,
        tiles=tile_counts(game.board),
        moves=move_counts,
        meta=meta,
    )


def evaluate(
    agent: Agent,
    games: int = DEFAULT_EVAL_GAMES,
    seeds: Iterable[int] | None = None,
    max_steps: int | None = None,
    log_path: Path | str | None = None,
    label: str = "agent",
    progress: bool = True,
) -> tuple[list[EpisodeRecord], dict[str, Any]]:
    seed_list = list(seeds) if seeds is not None else default_seeds(games)
    if games:
        seed_list = seed_list[:games]

    writer = JsonlWriter(log_path) if log_path else None
    records: list[EpisodeRecord] = []
    try:
        for i, seed in enumerate(seed_list, 1):
            record = run_game(agent, seed, max_steps=max_steps)
            records.append(record)
            if writer:
                writer.write({"label": label, **record.as_dict()})
            if progress:
                print(
                    f"[{label}] game {i}/{len(seed_list)} seed={seed} "
                    f"score={record.score} max={record.max_tile} "
                    f"steps={record.steps} {record.seconds:.1f}s",
                    flush=True,
                )
    finally:
        if writer:
            writer.close()

    return records, summarize(records)


def format_summary(summary: dict[str, Any]) -> str:
    if not summary.get("games"):
        return "(no games)"
    lines = [
        f"games            : {summary['games']}",
        f"score mean/median: {summary['score_mean']:.1f} / {summary['score_median']:.0f}",
        f"score p10-p90    : {summary['score_min']} - {summary['score_max']}",
        f"max tile mean    : {summary['max_tile_mean']:.0f}",
        f"tile histogram   : {summary['tile_hist']}",
        f"steps mean       : {summary['steps_mean']:.1f}",
        f"illegal rate     : {summary['illegal_rate']:.2%}",
        f"time/game        : {summary['seconds_per_game']:.1f}s",
        "reach rates      : "
        + ", ".join(
            f"{k.replace('reach_', '')}={v:.0%}"
            for k, v in summary.items()
            if k.startswith("reach_")
        ),
    ]
    return "\n".join(lines)


def save_json(path: Path | str, payload: dict[str, Any]) -> None:
    import json

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
