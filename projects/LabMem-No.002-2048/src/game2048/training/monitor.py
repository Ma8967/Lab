"""Training telemetry: per-iteration metrics, flags and divergence guards."""

from __future__ import annotations

import math
import statistics
from pathlib import Path
from typing import Any

from ..utils.logging import CsvWriter, JsonlWriter

FIELDS = [
    "iteration", "lr", "loss", "policy_loss", "kl", "clip_frac", "grad_norm",
    "entropy", "mean_return", "mean_score_gain", "mean_max_tile", "mean_steps",
    "illegal_rate", "trunc_rate", "act_U", "act_D", "act_L", "act_R",
    "r_score", "r_potential", "r_illegal", "r_terminal",
    "buffer_size", "seconds", "tokens_per_sec", "flags",
]


class TrainingMonitor:
    def __init__(self, out_dir: Path | str, verbose: bool = True) -> None:
        self.out_dir = Path(out_dir)
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.csv = CsvWriter(self.out_dir / "metrics.csv", FIELDS)
        self.episodes = JsonlWriter(self.out_dir / "episodes.jsonl")
        self.verbose = verbose

        self.history: list[dict[str, Any]] = []
        self.best_return = -math.inf
        self.best_max_tile = 0
        self.bad_entropy_streak = 0
        self.bad_return_streak = 0
        self.stop_reason: str | None = None

    # -- iteration logging -------------------------------------------------
    def log_iteration(
        self,
        iteration: int,
        metrics: dict[str, Any],
        episodes: list[Any],
        buffer_size: int,
        seconds: float,
        tokens: int,
    ) -> dict[str, Any]:
        returns = [e.total_return for e in episodes]
        gains = [e.score_gain for e in episodes]
        tiles = [e.final_max_tile for e in episodes]
        steps = [e.steps for e in episodes]
        actions: dict[str, int] = {a: 0 for a in "UDLR"}
        illegal = 0
        truncated = 0
        comp = {"score": 0.0, "potential": 0.0, "illegal": 0.0, "terminal": 0.0}
        for ep in episodes:
            illegal += ep.illegal_moves
            truncated += int(ep.truncated)
            actions["U"] += ep.action_counts.get("U", 0)
            actions["D"] += ep.action_counts.get("D", 0)
            actions["L"] += ep.action_counts.get("L", 0)
            actions["R"] += ep.action_counts.get("R", 0)
            for key in comp:
                comp[key] += sum(getattr(s, f"r_{key}") for s in ep.samples)

        n_games = max(1, len(episodes))
        n_moves = max(1, sum(steps))
        row: dict[str, Any] = {
            "iteration": iteration,
            "lr": metrics.get("lr", math.nan),
            "loss": metrics.get("loss", math.nan),
            "policy_loss": metrics.get("policy_loss", math.nan),
            "kl": metrics.get("kl", math.nan),
            "clip_frac": metrics.get("clip_frac", math.nan),
            "grad_norm": metrics.get("grad_norm", math.nan),
            "entropy": metrics.get("entropy", math.nan),
            "mean_return": statistics.fmean(returns) if returns else math.nan,
            "mean_score_gain": statistics.fmean(gains) if gains else math.nan,
            "mean_max_tile": statistics.fmean(tiles) if tiles else 0,
            "mean_steps": statistics.fmean(steps) if steps else 0,
            "illegal_rate": illegal / n_moves,
            "trunc_rate": truncated / n_games,
            "act_U": actions["U"] / n_moves,
            "act_D": actions["D"] / n_moves,
            "act_L": actions["L"] / n_moves,
            "act_R": actions["R"] / n_moves,
            "r_score": comp["score"] / n_games,
            "r_potential": comp["potential"] / n_games,
            "r_illegal": comp["illegal"] / n_games,
            "r_terminal": comp["terminal"] / n_games,
            "buffer_size": buffer_size,
            "seconds": round(seconds, 3),
            "tokens_per_sec": round(tokens / seconds) if seconds > 0 else 0,
            "flags": "",
        }
        flags = self._check(row)
        row["flags"] = "|".join(flags)

        for ep in episodes:
            self.episodes.write(
                {
                    "iteration": iteration,
                    "group": ep.group,
                    "seed": ep.seed,
                    "start_max_tile": ep.start_max_tile,
                    "final_max_tile": ep.final_max_tile,
                    "score_gain": ep.score_gain,
                    "return": round(ep.total_return, 4),
                    "steps": ep.steps,
                    "illegal": ep.illegal_moves,
                    "truncated": ep.truncated,
                    "actions": ep.action_counts,
                    "tile_hist": {str(k): v for k, v in ep.final_tile_hist.items()},
                }
            )

        self.csv.write(row)
        self.history.append(row)
        if self.verbose:
            print(self._format(row, flags), flush=True)
        return row

    def _check(self, row: dict[str, Any]) -> list[str]:
        flags: list[str] = []
        if not math.isfinite(row["loss"]):
            flags.append("LOSS_NAN")
            self.stop_reason = "non-finite loss"
        if math.isfinite(row["kl"]) and row["kl"] > 0.1:
            flags.append("KL_HIGH")
        if math.isfinite(row["grad_norm"]) and row["grad_norm"] > 5.0:
            flags.append("GRAD_HIGH")
        if math.isfinite(row["entropy"]) and row["entropy"] < 0.35:
            flags.append("ENTROPY_COLLAPSE")
            self.bad_entropy_streak += 1
        else:
            self.bad_entropy_streak = 0
        if self.bad_entropy_streak >= 5:
            self.stop_reason = "action entropy collapsed"
        if row["illegal_rate"] > 0.05:
            flags.append("ILLEGAL_HIGH")
        if row["mean_return"] > self.best_return:
            self.best_return = row["mean_return"]
        # Compare against a recent median, not an all-time outlier.  A single
        # lucky 16-episode batch should not make every later batch look like a
        # collapse.
        recent_returns = [r["mean_return"] for r in self.history[-20:]] + [row["mean_return"]]
        baseline = statistics.median(recent_returns)
        if baseline > 0 and row["mean_return"] < 0.5 * baseline:
            self.bad_return_streak += 1
            flags.append("RETURN_DROP")
        else:
            self.bad_return_streak = 0
        if self.bad_return_streak >= 15:
            self.stop_reason = "return collapsed"
        if row["mean_max_tile"] > self.best_max_tile:
            self.best_max_tile = row["mean_max_tile"]

        # Reward-hacking proxy: score grows while the real objective (max tile)
        # does not. Score can be farmed by low-value merges without progress.
        if len(self.history) >= 10:
            recent = self.history[-10:]
            score_slope = _slope([r["mean_score_gain"] for r in recent])
            tile_slope = _slope([r["mean_max_tile"] for r in recent])
            if score_slope > 0.5 and tile_slope <= 0.0 and row["mean_max_tile"] < 512:
                flags.append("REWARD_HACKING?")
        if max(row["act_U"], row["act_D"], row["act_L"], row["act_R"]) > 0.85:
            flags.append("ACTION_DEGENERATE")
        return flags

    def _format(self, row: dict[str, Any], flags: list[str]) -> str:
        return (
            f"it {row['iteration']:4d} | ret {row['mean_return']:7.2f} "
            f"| score+ {row['mean_score_gain']:7.0f} | tile {row['mean_max_tile']:6.0f} "
            f"| steps {row['mean_steps']:5.1f} | ill {row['illegal_rate']:.1%} "
            f"| H {row['entropy']:.2f} | kl {row['kl']:.4f} "
            f"| loss {row['loss']:+.3f} | {row['seconds']:.1f}s"
            + (f"  [{','.join(flags)}]" if flags else "")
        )

    # -- evaluation --------------------------------------------------------
    def log_eval(self, iteration: int, summary: dict[str, Any]) -> None:
        record = {"iteration": iteration, "type": "eval", **summary}
        self.episodes.write(record)
        if self.verbose:
            print(
                f"  EVAL it {iteration}: score {summary.get('score_mean', 0):.0f} "
                f"tile {summary.get('max_tile_mean', 0):.0f} "
                f"reach2048 {summary.get('reach_2048', 0):.0%} "
                f"illegal {summary.get('illegal_rate', 0):.2%}",
                flush=True,
            )

    def should_stop(self) -> bool:
        return self.stop_reason is not None

    def close(self) -> None:
        self.csv.close()
        self.episodes.close()


def _slope(values: list[float]) -> float:
    n = len(values)
    if n < 2:
        return 0.0
    xs = list(range(n))
    mx = sum(xs) / n
    my = sum(values) / n
    denom = sum((x - mx) ** 2 for x in xs)
    if denom == 0:
        return 0.0
    return sum((x - mx) * (y - my) for x, y in zip(xs, values)) / denom
