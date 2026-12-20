"""Filter, deduplicate, balance and split teacher trajectories.

Splitting is done by *game*, never by state, otherwise near-duplicate boards
from the same game leak into the validation set.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from game2048.encoding import parse_board  # noqa: E402
from game2048.engine import empty_cells  # noqa: E402


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser()
    p.add_argument("inputs", nargs="+", help="states.jsonl files or run directories")
    p.add_argument("--out", default="data/datasets/sft_run")
    p.add_argument("--min-final-tile", type=int, default=256)
    p.add_argument("--max-gap", type=float, default=None, help="drop states whose 2-ply heuristic gap exceeds this")
    p.add_argument("--min-empty", type=int, default=2)
    p.add_argument("--max-share", type=float, default=0.55, help="cap for any single action")
    p.add_argument("--balance-step", action="store_true", default=True, help="equalise game phases")
    p.add_argument("--no-balance-step", dest="balance_step", action="store_false")
    p.add_argument("--target-per-bucket", type=int, default=4000)
    p.add_argument("--dagger-share", type=float, default=0.25,
                   help="max share of DAgger records inside each step bucket")
    p.add_argument("--val-games", type=float, default=0.02)
    p.add_argument("--seed", type=int, default=3407)
    return p.parse_args()


def find_state_files(inputs: list[str]) -> list[Path]:
    files: list[Path] = []
    for raw in inputs:
        path = Path(raw)
        if path.is_dir():
            candidate = path / "states.jsonl"
            if candidate.exists():
                files.append(candidate)
            else:
                files.extend(sorted(path.glob("*/states.jsonl")))
        elif path.exists():
            files.append(path)
    return files


def main() -> None:
    args = parse_args()
    files = find_state_files(args.inputs)
    if not files:
        raise SystemExit("no states.jsonl found")

    best_by_board: dict[str, dict] = {}
    dropped = Counter()
    total = 0
    for path in files:
        with path.open("r", encoding="utf-8") as fh:
            for line in fh:
                total += 1
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError:
                    dropped["bad_json"] += 1
                    continue
                if not rec.get("action_legal", True):
                    dropped["illegal_teacher"] += 1
                    continue
                if int(rec.get("final_max_tile", 0)) < args.min_final_tile:
                    dropped["weak_game"] += 1
                    continue
                gap = rec.get("heuristic_gap")
                if args.max_gap is not None and gap is not None and gap < -args.max_gap:
                    dropped["heuristic_gap"] += 1
                    continue
                try:
                    board = parse_board(rec["board"])
                except (KeyError, ValueError):
                    dropped["bad_board"] += 1
                    continue
                if empty_cells(board) < args.min_empty:
                    dropped["crowded"] += 1
                    continue
                key = rec["board"]
                previous = best_by_board.get(key)
                if previous is None or int(rec.get("final_max_tile", 0)) > int(previous.get("final_max_tile", 0)):
                    if previous is not None:
                        dropped["duplicate"] += 1
                    best_by_board[key] = rec
                else:
                    dropped["duplicate"] += 1

    records = list(best_by_board.values())
    if not records:
        raise SystemExit("all records were filtered out")

    # Cap any single action's share by downsampling it.
    by_action: dict[str, list[dict]] = defaultdict(list)
    for rec in records:
        by_action[rec["action"]].append(rec)
    cap = int(len(records) * args.max_share)
    rng = random.Random(args.seed)
    balanced: list[dict] = []
    for action, items in by_action.items():
        rng.shuffle(items)
        balanced.extend(items[:cap] if len(items) > cap else items)
        if len(items) > cap:
            dropped[f"balance_{action}"] += len(items) - cap
    rng.shuffle(balanced)

    # Equalise game phases.  A strong teacher spends most moves in the late
    # game, so raw trajectories are ~95% late-game states; a model trained on
    # that distribution dies in the opening.  Oversample early buckets and cap
    # late buckets to the same target.
    step_hist: dict[str, int] = {}
    if args.balance_step:
        edges = [0, 25, 50, 100, 200, 400, 800, 10**9]
        labels = [f"{edges[i]}-{'inf' if edges[i+1] >= 10**9 else edges[i+1]}" for i in range(len(edges) - 1)]
        buckets: dict[str, list[dict]] = {label: [] for label in labels}
        for rec in balanced:
            step = int(rec.get("step", 0))
            for i, label in enumerate(labels):
                if edges[i] <= step < edges[i + 1]:
                    buckets[label].append(rec)
                    break
        target = max(1, args.target_per_bucket)
        result: list[dict] = []
        for label in labels:
            items = buckets[label]
            rng.shuffle(items)
            if not items:
                step_hist[label] = 0
                continue
            # Keep DAgger from dominating any phase: it is useful for covering
            # the student's own states, but too much of it dilutes the teacher
            # signal (measured: 26% mix dropped the model from 3396 to 2807).
            dagger = [r for r in items if r.get("source") == "dagger"]
            other = [r for r in items if r.get("source") != "dagger"]
            rng.shuffle(dagger)
            rng.shuffle(other)
            n_dagger = min(len(dagger), int(target * args.dagger_share))
            n_other = target - n_dagger
            chosen = dagger[:n_dagger]
            if len(other) >= n_other:
                chosen += other[:n_other]
            elif other:
                chosen += other
                chosen += rng.choices(other, k=n_other - len(other))
            else:
                chosen += rng.choices(dagger, k=n_other)
            result.extend(chosen)
            step_hist[label] = len(chosen)
        balanced = result
        rng.shuffle(balanced)

    # Split by game id.
    games = sorted({str(r.get("game_id", r.get("seed"))) for r in balanced})
    rng.shuffle(games)
    n_val = max(1, int(len(games) * args.val_games))
    val_games = set(games[:n_val])
    train = [r for r in balanced if str(r.get("game_id", r.get("seed"))) not in val_games]
    val = [r for r in balanced if str(r.get("game_id", r.get("seed"))) in val_games]

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for name, rows in (("train", train), ("val", val)):
        with (out / f"{name}.jsonl").open("w", encoding="utf-8") as fh:
            for row in rows:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")

    stats = {
        "files": [str(f) for f in files],
        "raw_records": total,
        "kept": len(balanced),
        "train": len(train),
        "val": len(val),
        "games": len(games),
        "train_games": len(games) - n_val,
        "val_games": n_val,
        "action_dist": dict(Counter(r["action"] for r in balanced)),
        "step_hist_balanced": step_hist,
        "dagger_share_cap": args.dagger_share,
        "final_tile_hist": dict(sorted(Counter(int(r.get("final_max_tile", 0)) for r in balanced).items())),
        "dropped": dict(dropped),
    }
    (out / "stats.json").write_text(json.dumps(stats, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(stats, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
