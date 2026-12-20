"""Structured logging and metric aggregation.

Every training run writes:
  * ``episodes.jsonl``  - one record per evaluation/game
  * ``metrics.csv``     - one row per logging step
  * ``console.log``     - human-readable mirror
"""

from __future__ import annotations

import csv
import json
import logging
import math
import statistics
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def setup_logger(name: str, logfile: Path | str | None = None, level: int = logging.INFO) -> logging.Logger:
    logger = logging.getLogger(name)
    logger.setLevel(level)
    logger.propagate = False
    if logger.handlers:
        return logger
    fmt = logging.Formatter("%(asctime)s | %(levelname)-7s | %(message)s", "%H:%M:%S")
    stream = logging.StreamHandler()
    stream.setFormatter(fmt)
    logger.addHandler(stream)
    if logfile:
        Path(logfile).parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(logfile, encoding="utf-8")
        file_handler.setFormatter(fmt)
        logger.addHandler(file_handler)
    return logger


class JsonlWriter:
    """Append-only JSONL writer that flushes every record."""

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._fh = self.path.open("a", encoding="utf-8")

    def write(self, record: dict[str, Any]) -> None:
        record = {"ts": utc_now(), **record}
        self._fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        self._fh.flush()

    def close(self) -> None:
        self._fh.close()

    def __enter__(self) -> "JsonlWriter":
        return self

    def __exit__(self, *args: Any) -> None:
        self.close()


class CsvWriter:
    def __init__(self, path: Path | str, fields: Iterable[str]) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.fields = list(fields)
        self._new = not self.path.exists() or self.path.stat().st_size == 0
        self._fh = self.path.open("a", encoding="utf-8", newline="")
        self._writer = csv.DictWriter(self._fh, fieldnames=self.fields, extrasaction="ignore")
        if self._new:
            self._writer.writeheader()

    def write(self, row: dict[str, Any]) -> None:
        self._writer.writerow({k: row.get(k, "") for k in self.fields})
        self._fh.flush()

    def close(self) -> None:
        self._fh.close()

    def __enter__(self) -> "CsvWriter":
        return self

    def __exit__(self, *args: Any) -> None:
        self.close()


@dataclass
class EpisodeRecord:
    seed: int
    score: int
    max_tile: int
    steps: int
    illegal_moves: int
    seconds: float
    tiles: dict[int, int] = field(default_factory=dict)
    moves: dict[str, int] = field(default_factory=dict)
    meta: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "seed": self.seed,
            "score": self.score,
            "max_tile": self.max_tile,
            "steps": self.steps,
            "illegal_moves": self.illegal_moves,
            "seconds": round(self.seconds, 3),
            "tiles": {str(k): v for k, v in self.tiles.items()},
            "moves": self.moves,
            **self.meta,
        }


def summarize(episodes: list[EpisodeRecord]) -> dict[str, Any]:
    if not episodes:
        return {"games": 0}
    games = len(episodes)
    scores = [e.score for e in episodes]
    steps = [e.steps for e in episodes]
    tiles = [e.max_tile for e in episodes]
    illegal = sum(e.illegal_moves for e in episodes)
    moves = sum(e.steps for e in episodes)
    seconds = sum(e.seconds for e in episodes)
    tile_hist: dict[int, int] = {}
    for t in tiles:
        tile_hist[t] = tile_hist.get(t, 0) + 1
    reach = {
        f"reach_{threshold}": sum(1 for t in tiles if t >= threshold) / games
        for threshold in (256, 512, 1024, 2048, 4096, 8192)
    }
    return {
        "games": games,
        "score_mean": statistics.fmean(scores),
        "score_median": statistics.median(scores),
        "score_min": min(scores),
        "score_max": max(scores),
        "score_std": statistics.pstdev(scores) if games > 1 else 0.0,
        "max_tile_mean": statistics.fmean(tiles),
        "max_tile_median": statistics.median(tiles),
        "tile_hist": dict(sorted(tile_hist.items())),
        "steps_mean": statistics.fmean(steps),
        "seconds_total": round(seconds, 2),
        "seconds_per_game": round(seconds / games, 2),
        "seconds_per_move": round(seconds / moves, 4) if moves else math.nan,
        "illegal_rate": illegal / moves if moves else 0.0,
        **reach,
    }


class Stopwatch:
    def __init__(self) -> None:
        self._start = time.perf_counter()

    def elapsed(self) -> float:
        return time.perf_counter() - self._start

    def reset(self) -> None:
        self._start = time.perf_counter()
