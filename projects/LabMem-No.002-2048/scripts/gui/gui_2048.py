"""2048 GUI: single model in-process, or two models side by side.

Two modes:

* ``--model PATH`` loads one local model **inside the GUI process** and shows a
  single board.  No HTTP server and no external client are involved.
* Without ``--model`` the GUI talks to the HTTP model servers
  (``scripts/gui/model_server.py``): fine-tuned on 8002, pure on 8001.

Run with ``--demo`` to watch Greedy vs Random without any model.
"""

from __future__ import annotations

import argparse
import json
import queue
import random
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import tkinter as tk
from tkinter import messagebox, scrolledtext, ttk

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from game2048.engine import ACTIONS, Game2048, legal_actions, max_tile  # noqa: E402

TILE_COLORS = {
    0: ("#cdc1b4", "#776e65"),
    2: ("#eee4da", "#776e65"),
    4: ("#ede0c8", "#776e65"),
    8: ("#f2b179", "#f9f6f2"),
    16: ("#f59563", "#f9f6f2"),
    32: ("#f67c5f", "#f9f6f2"),
    64: ("#f65e3b", "#f9f6f2"),
    128: ("#edcf72", "#f9f6f2"),
    256: ("#edcc61", "#f9f6f2"),
    512: ("#edc850", "#f9f6f2"),
    1024: ("#edc53f", "#f9f6f2"),
    2048: ("#edc22e", "#f9f6f2"),
    4096: ("#3c3a32", "#f9f6f2"),
    8192: ("#2f2b25", "#f9f6f2"),
}
DEFAULT_COLOR = ("#1f1b16", "#f9f6f2")


def tile_color(value: int) -> tuple[str, str]:
    return TILE_COLORS.get(value, DEFAULT_COLOR)


def tile_font_size(value: int) -> int:
    if value < 100:
        return 30
    if value < 1000:
        return 26
    if value < 10000:
        return 21
    return 17


def make_stub(board: tuple[int, ...], score: int = 0, steps: int = 0) -> Game2048:
    game = Game2048.__new__(Game2048)
    game.board = tuple(board)
    game.score = int(score)
    game.steps = int(steps)
    game.done = False
    return game


# ---------------------------------------------------------------------------
# Backends
# ---------------------------------------------------------------------------


class Backend:
    name = "backend"

    def act(self, board: tuple[int, ...], score: int, steps: int) -> tuple[str, dict[str, Any]]:
        raise NotImplementedError


class RandomBackend(Backend):
    name = "Random"

    def __init__(self, seed: int = 0) -> None:
        self.rng = random.Random(seed)

    def act(self, board, score, steps):
        return self.rng.choice(legal_actions(board)), {}


class GreedyBackend(Backend):
    name = "Greedy"

    def __init__(self) -> None:
        from game2048.agents.heuristic import GreedyAgent

        self.agent = GreedyAgent()

    def act(self, board, score, steps):
        return self.agent.choose(make_stub(board, score, steps)), {}


class HTTPBackend(Backend):
    def __init__(self, url: str, name: str, timeout: float = 60.0) -> None:
        self.url = url
        self.name = name
        self.timeout = timeout

    def act(self, board, score, steps):
        payload = json.dumps(
            {"board": list(board), "score": int(score), "steps": int(steps)}
        ).encode("utf-8")
        req = urllib.request.Request(
            self.url, data=payload, headers={"Content-Type": "application/json"}
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError) as exc:
            raise RuntimeError(f"{self.name} server unavailable ({self.url}): {exc}") from exc
        action = data.get("action")
        if action not in ACTIONS:
            raise RuntimeError(f"{self.name} returned invalid action: {action!r}")
        # The server calls them "probs"; the panels expect "action_probs".
        data["action_probs"] = data.get("probs") or {}
        return action, data


class LocalBackend(Backend):
    """Load the model in this process; no server and no external client."""

    def __init__(self, model_path: str, temperature: float = 0.0, max_seq_length: int = 160) -> None:
        self.model_path = str(model_path)
        self.name = Path(self.model_path).name
        self.temperature = temperature
        self.max_seq_length = max_seq_length
        self.agent: Any = None
        self.error: Exception | None = None
        self.ready = threading.Event()
        self._thread = threading.Thread(target=self._load, name="model-loader", daemon=True)
        self._thread.start()

    def _load(self) -> None:
        try:
            from game2048.agents.llm import LocalLLMAgent, load_for_inference

            model, tokenizer = load_for_inference(self.model_path, max_seq_length=self.max_seq_length)
            self.agent = LocalLLMAgent(
                model,
                tokenizer,
                temperature=self.temperature,
                constrain=True,
            )
        except Exception as exc:  # noqa: BLE001
            self.error = exc
        finally:
            self.ready.set()

    def act(self, board, score, steps):
        if not self.ready.is_set():
            raise RuntimeError("model is still loading")
        if self.error is not None:
            raise RuntimeError(f"model load failed: {type(self.error).__name__}: {self.error}")
        action = self.agent.choose(make_stub(board, score, steps))
        return action, self.agent.last_meta


# ---------------------------------------------------------------------------
# One board panel
# ---------------------------------------------------------------------------


class GamePanel(ttk.Frame):
    def __init__(self, parent, title: str, subtitle: str) -> None:
        super().__init__(parent, padding=8)
        self.title = title
        self.subtitle = subtitle
        self.game = Game2048(seed=1)
        self.q: queue.Queue = queue.Queue()
        self.latencies: list[float] = []
        self.actions: list[str] = []
        self.illegal = 0
        self.gen = 0
        self.wall_start = time.perf_counter()
        self.wall_elapsed = 0.0

        header = ttk.Frame(self)
        header.pack(fill="x")
        ttk.Label(header, text=title, font=("Segoe UI", 14, "bold")).pack(anchor="w")
        self.sub = ttk.Label(header, text=subtitle, foreground="#666")
        self.sub.pack(anchor="w")

        self.canvas = tk.Canvas(self, width=404, height=404, bg="#bbada0", highlightthickness=0)
        self.canvas.pack(pady=8)

        stats = ttk.Frame(self)
        stats.pack(fill="x")
        self.vars = {
            "score": tk.StringVar(value="0"),
            "tile": tk.StringVar(value="0"),
            "moves": tk.StringVar(value="0"),
            "illegal": tk.StringVar(value="0"),
            "ms": tk.StringVar(value="-"),
            "mps": tk.StringVar(value="-"),
            "last": tk.StringVar(value="-"),
            "probs": tk.StringVar(value=""),
        }
        rows = [
            ("Score", "score", "Max tile", "tile"),
            ("Moves", "moves", "Illegal", "illegal"),
            ("ms/move", "ms", "moves/s", "mps"),
        ]
        for r, (l1, k1, l2, k2) in enumerate(rows):
            ttk.Label(stats, text=l1 + ":").grid(row=r, column=0, sticky="w")
            ttk.Label(stats, textvariable=self.vars[k1], font=("Segoe UI", 10, "bold")).grid(
                row=r, column=1, sticky="w", padx=(4, 18)
            )
            ttk.Label(stats, text=l2 + ":").grid(row=r, column=2, sticky="w")
            ttk.Label(stats, textvariable=self.vars[k2], font=("Segoe UI", 10, "bold")).grid(
                row=r, column=3, sticky="w", padx=(4, 18)
            )
        ttk.Label(stats, text="Last:").grid(row=3, column=0, sticky="w", pady=(6, 0))
        ttk.Label(stats, textvariable=self.vars["last"], font=("Segoe UI", 10, "bold")).grid(
            row=3, column=1, columnspan=3, sticky="w", pady=(6, 0)
        )
        ttk.Label(stats, textvariable=self.vars["probs"], foreground="#555").grid(
            row=4, column=0, columnspan=4, sticky="w"
        )
        self.status = ttk.Label(self, text="idle", foreground="#888")
        self.status.pack(anchor="w", pady=(6, 0))
        self.draw_board()

    # -- rendering ---------------------------------------------------------
    def draw_board(self, board: tuple[int, ...] | None = None) -> None:
        board = tuple(self.game.board) if board is None else tuple(board)
        self.canvas.delete("all")
        cell = 92
        gap = 10
        origin = 10
        for index, value in enumerate(board):
            r, c = divmod(index, 4)
            x0 = origin + c * (cell + gap)
            y0 = origin + r * (cell + gap)
            bg, fg = tile_color(value)
            self.canvas.create_rectangle(x0, y0, x0 + cell, y0 + cell, fill=bg, outline="")
            if value:
                self.canvas.create_text(
                    x0 + cell / 2,
                    y0 + cell / 2,
                    text=str(value),
                    fill=fg,
                    font=("Segoe UI", tile_font_size(value), "bold"),
                )

    def set_status(self, text: str, color: str = "#666") -> None:
        self.status.configure(text=text, foreground=color)

    def reset(self, seed: int, backend_name: str) -> None:
        self.game = Game2048(seed=seed)
        self.latencies.clear()
        self.actions.clear()
        self.illegal = 0
        self.gen += 1
        self.wall_start = time.perf_counter()
        self.wall_elapsed = 0.0
        self.sub.configure(text=f"{backend_name}  ·  seed {seed}")
        self.vars["score"].set("0")
        self.vars["tile"].set("0")
        self.vars["moves"].set("0")
        self.vars["illegal"].set("0")
        self.vars["ms"].set("-")
        self.vars["mps"].set("-")
        self.vars["last"].set("-")
        self.vars["probs"].set("")
        self.set_status("idle")
        self.draw_board()

    def apply_snapshot(self, snap: dict[str, Any]) -> None:
        if snap.get("gen", self.gen) != self.gen:
            return  # stale result from a game that has since been reset
        self.illegal = snap["illegal"]
        self.wall_elapsed = snap["elapsed"]
        self.latencies.append(snap["latency"])
        self.actions.append(snap["action"])
        self.vars["score"].set(str(snap["score"]))
        self.vars["tile"].set(str(snap["tile"]))
        self.vars["moves"].set(str(snap["steps"]))
        self.vars["illegal"].set(str(snap["illegal"]))
        window = self.latencies[-30:]
        ms = sum(window) / len(window)
        self.vars["ms"].set(f"{ms:.0f}")
        self.vars["mps"].set(f"{1000.0 / ms:.2f}" if ms > 0 else "-")
        self.vars["last"].set(f"{snap['action']}  ({snap['latency']:.0f} ms)")
        probs = snap.get("probs") or {}
        if probs:
            text = "  ".join(f"{a}:{p:.2f}" for a, p in sorted(probs.items(), key=lambda kv: -kv[1]))
            self.vars["probs"].set(text)
        else:
            self.vars["probs"].set("")
        self.draw_board(snap["board"])
        if snap["done"]:
            self.set_status(
                f"game over  ·  score {snap['score']}  ·  max {snap['tile']}", "#a33"
            )
        else:
            self.set_status("running", "#2a7")


# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------


BACKENDS = ["Fine-tuned (HTTP 8002)", "Pure (HTTP 8001)", "Greedy", "Random"]


class App:
    def __init__(
        self,
        root: tk.Tk,
        demo: bool,
        seed: int,
        model_path: str | None = None,
        temperature: float = 0.0,
        autostart: bool = False,
        delay_ms: int = 30,
    ) -> None:
        self.root = root
        self.single = model_path is not None
        self.autostart = autostart
        self.autostarted = False
        self.sides = ("A",) if self.single else ("A", "B")
        self.root.configure(bg="#faf8ef")
        self.running = False
        self.threads: list[threading.Thread] = []
        self.backends: dict[str, Backend | None] = {side: None for side in self.sides}
        self.local_backend: LocalBackend | None = None
        self.load_notified = False

        if self.single:
            name = Path(str(model_path)).name
            self.root.title(f"2048 · {name} (in-process)")
            self.display_labels = {"A": f"{name} (in-process)"}
        else:
            self.root.title("2048 · Fine-tuned vs Pure Qwen3.5-0.8B")
            self.display_labels = {}

        top = ttk.Frame(root, padding=10)
        top.pack(fill="x")
        ttk.Label(top, text="Seed").pack(side="left")
        self.seed_var = tk.StringVar(value=str(seed))
        ttk.Entry(top, textvariable=self.seed_var, width=8).pack(side="left", padx=(4, 12))
        ttk.Button(top, text="New Game", command=self.new_game).pack(side="left", padx=4)
        self.start_btn = ttk.Button(top, text="Start", command=self.start)
        self.start_btn.pack(side="left", padx=4)
        ttk.Button(top, text="Pause", command=self.stop).pack(side="left", padx=4)
        ttk.Button(top, text="Step", command=self.step_once).pack(side="left", padx=4)
        ttk.Label(top, text="Delay ms").pack(side="left", padx=(16, 4))
        self.delay_var = tk.IntVar(value=delay_ms)
        ttk.Scale(top, from_=0, to=300, variable=self.delay_var, length=120).pack(side="left")
        self.speed_label = ttk.Label(top, text=str(delay_ms))
        self.speed_label.pack(side="left", padx=4)
        self.delay_var.trace_add("write", lambda *_: self.speed_label.configure(text=str(self.delay_var.get())))

        ttk.Button(top, text="Benchmark 3 games", command=self.benchmark).pack(side="right", padx=4)

        self.side_vars: dict[str, tk.StringVar] = {}
        if self.single:
            # No backend picker: this window owns exactly one model.
            select = ttk.Frame(root, padding=(10, 0))
            select.pack(fill="x")
            ttk.Label(
                select,
                text=f"Model: {model_path}   ·   loaded in this process (no HTTP / no external client)",
                font=("Segoe UI", 10, "bold"),
            ).pack(side="left")
            self.side_vars["A"] = tk.StringVar(value=self.display_labels["A"])
        else:
            select = ttk.Frame(root, padding=(10, 0))
            select.pack(fill="x")
            defaults = (
                {"A": "Greedy", "B": "Random"}
                if demo
                else {"A": "Fine-tuned (HTTP 8002)", "B": "Pure (HTTP 8001)"}
            )
            for i, side in enumerate(self.sides):
                ttk.Label(
                    select, text=("Left: " if side == "A" else "Right: "), font=("Segoe UI", 10, "bold")
                ).pack(side="left", padx=(0 if i == 0 else 20, 4))
                self.side_vars[side] = tk.StringVar(value=defaults[side])
                combo = ttk.Combobox(
                    select, textvariable=self.side_vars[side], values=BACKENDS, state="readonly", width=24
                )
                combo.pack(side="left")
                combo.bind("<<ComboboxSelected>>", lambda _e, s=side: self.on_backend_change(s))

        content = ttk.Frame(root, padding=10)
        content.pack(fill="both", expand=True)
        if self.single:
            title = "Pure / default model" if "pure" in str(model_path).lower() else "Fine-tuned model"
            self.panels = {"A": GamePanel(content, title, "loading model in-process…")}
            self.panels["A"].pack(fill="both", expand=True)
        else:
            self.panels = {
                "A": GamePanel(content, "Fine-tuned model", "waiting"),
                "B": GamePanel(content, "Pure / default model", "waiting"),
            }
            self.panels["A"].pack(side="left", fill="both", expand=True, padx=(0, 8))
            self.panels["B"].pack(side="left", fill="both", expand=True, padx=(8, 0))

        self.status_var = tk.StringVar(value="ready")
        ttk.Label(root, textvariable=self.status_var, padding=(10, 4), foreground="#555").pack(
            fill="x", anchor="w"
        )

        if self.single:
            self.local_backend = LocalBackend(str(model_path), temperature=temperature)
            self.backends["A"] = self.local_backend
            self.start_btn.configure(state="disabled")
            self.status_var.set(f"loading {Path(str(model_path)).name} in-process… (first load 30–60s)")
        else:
            self.on_backend_change("A")
            self.on_backend_change("B")
        self.new_game()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.after(30, self.poll)

    # -- backends ----------------------------------------------------------
    def make_backend(self, side: str) -> Backend:
        if self.single:
            assert self.local_backend is not None
            return self.local_backend
        label = self.side_vars[side].get()
        seed = int(self.seed_var.get() or 0) + (0 if side == "A" else 1)
        if label.startswith("Fine"):
            return HTTPBackend("http://127.0.0.1:8002/move", "Fine-tuned")
        if label.startswith("Pure"):
            return HTTPBackend("http://127.0.0.1:8001/move", "Pure")
        if label == "Greedy":
            return GreedyBackend()
        return RandomBackend(seed)

    def on_backend_change(self, side: str) -> None:
        if self.single:
            return
        self.stop()
        try:
            self.backends[side] = self.make_backend(side)
            self.display_labels[side] = self.side_vars[side].get()
            self.panels[side].sub.configure(text=f"{self.side_vars[side].get()}  ·  seed {self.seed_var.get()}")
        except Exception as exc:  # noqa: BLE001
            self.backends[side] = None
            self.panels[side].set_status(str(exc), "#a33")

    # -- game control ------------------------------------------------------
    def new_game(self) -> None:
        self.stop()
        try:
            seed = int(self.seed_var.get())
        except ValueError:
            seed = 12345
            self.seed_var.set(str(seed))
        for side in self.sides:
            self.panels[side].reset(seed, self.display_labels.get(side, self.side_vars[side].get()))
            if self.backends[side] is None:
                self.backends[side] = self.make_backend(side)
        self.status_var.set(f"new game · seed {seed}")

    def _model_ready(self) -> bool:
        if not self.single:
            return True
        return self.local_backend is not None and self.local_backend.ready.is_set() and self.local_backend.error is None

    def start(self) -> None:
        if self.running:
            return
        if not self._model_ready():
            self.status_var.set("model is still loading — wait for 'ready'")
            return
        self.running = True
        self.start_btn.configure(text="Running…")
        self.status_var.set("running")
        delay = max(0, int(self.delay_var.get())) / 1000.0
        self.threads = [
            threading.Thread(
                target=self.worker,
                args=(side, delay, self.panels[side].gen),
                daemon=True,
            )
            for side in self.sides
        ]
        for thread in self.threads:
            thread.start()

    def stop(self) -> None:
        self.running = False
        for thread in self.threads:
            thread.join(timeout=1.0)
        self.threads = []
        self.start_btn.configure(text="Start")

    def worker(self, side: str, delay: float, gen: int) -> None:
        panel = self.panels[side]
        backend = self.backends[side]
        game = panel.game
        if backend is None:
            panel.q.put(("error", "no backend"))
            return
        while self.running and panel.gen == gen and not game.done:
            started = time.perf_counter()
            try:
                action, meta = backend.act(game.board, game.score, game.steps)
            except Exception as exc:  # noqa: BLE001
                panel.q.put(("error", str(exc)))
                return
            latency = (time.perf_counter() - started) * 1000.0
            before_illegal = game.illegal_moves
            game.step(action)
            snap = {
                "board": tuple(game.board),
                "score": game.score,
                "tile": max(game.best_tile, max_tile(game.board)),
                "steps": game.steps,
                "illegal": game.illegal_moves,
                "latency": latency,
                "action": action,
                "probs": meta.get("action_probs", {}) if isinstance(meta, dict) else {},
                "done": game.done,
                "elapsed": time.perf_counter() - panel.wall_start,
                "illegal_delta": game.illegal_moves - before_illegal,
                "gen": gen,
            }
            panel.q.put(("snap", snap))
            if delay:
                time.sleep(delay)
        panel.q.put(("done", None))

    def step_once(self) -> None:
        if not self._model_ready():
            self.status_var.set("model is still loading — wait for 'ready'")
            return

        def run():
            for side in self.sides:
                panel = self.panels[side]
                backend = self.backends[side]
                game = panel.game
                gen = panel.gen
                if backend is None or game.done:
                    continue
                started = time.perf_counter()
                try:
                    action, meta = backend.act(game.board, game.score, game.steps)
                except Exception as exc:  # noqa: BLE001
                    panel.q.put(("error", str(exc)))
                    continue
                latency = (time.perf_counter() - started) * 1000.0
                game.step(action)
                panel.q.put(("snap", {
                    "board": tuple(game.board),
                    "score": game.score,
                    "tile": max(game.best_tile, max_tile(game.board)),
                    "steps": game.steps,
                    "illegal": game.illegal_moves,
                    "latency": latency,
                    "action": action,
                    "probs": meta.get("action_probs", {}) if isinstance(meta, dict) else {},
                    "done": game.done,
                    "elapsed": time.perf_counter() - panel.wall_start,
                    "gen": gen,
                }))
        threading.Thread(target=run, daemon=True).start()

    def poll(self) -> None:
        for side in self.sides:
            panel = self.panels[side]
            while True:
                try:
                    kind, payload = panel.q.get_nowait()
                except queue.Empty:
                    break
                if kind == "snap":
                    panel.apply_snapshot(payload)
                elif kind == "error":
                    panel.set_status(str(payload), "#a33")
                    self.status_var.set(f"{side}: {payload}")
                elif kind == "done":
                    if not panel.game.done:
                        panel.set_status("paused", "#888")

        if self.single and self.local_backend is not None and not self.load_notified:
            backend = self.local_backend
            if backend.error is not None:
                self.panels["A"].set_status("model load failed", "#a33")
                self.status_var.set(f"model load failed: {type(backend.error).__name__}: {backend.error}")
                self.load_notified = True
            elif backend.ready.is_set():
                self.start_btn.configure(state="normal")
                self.panels["A"].sub.configure(
                    text=f"{backend.name} (in-process) · seed {self.seed_var.get()}"
                )
                self.status_var.set(f"model ready · {backend.name} · press Start")
                self.load_notified = True
                if self.autostart and not self.autostarted:
                    self.autostarted = True
                    self.start()

        self.root.after(30, self.poll)

    # -- benchmark ---------------------------------------------------------
    def benchmark(self) -> None:
        self.stop()
        games = 3
        win = tk.Toplevel(self.root)
        win.title("Benchmark")
        win.geometry("560x360")
        text = scrolledtext.ScrolledText(win, wrap="word", font=("Consolas", 10))
        text.pack(fill="both", expand=True)

        def append(msg: str) -> None:
            # Tk widgets may only be touched from the main thread.
            def do_insert() -> None:
                text.insert("end", msg)
                text.see("end")

            win.after(0, do_insert)

        append(f"Running {games} games per backend, sequential, seeds 10000+...\n")

        if not self._model_ready():
            append("\nModel is still loading. Wait until the main window says 'ready'.\n")
            return

        # Resolve Tk variables and build backends on the main thread.
        labels = {
            side: self.display_labels.get(side, self.side_vars[side].get()) for side in self.sides
        }
        backends: dict[str, Backend | None] = {}
        for side in self.sides:
            try:
                backends[side] = self.make_backend(side)
            except Exception as exc:  # noqa: BLE001
                backends[side] = None
                append(f"\n{labels[side]}: ERROR {exc}\n")

        def run():
            results: dict[str, dict[str, float]] = {}
            for side in self.sides:
                label = labels[side]
                backend = backends[side]
                if backend is None:
                    continue
                scores, tiles, steps, times = [], [], [], []
                for i in range(games):
                    game = Game2048(seed=10000 + i)
                    lat = 0.0
                    moves = 0
                    while not game.done:
                        t0 = time.perf_counter()
                        action, _ = backend.act(game.board, game.score, game.steps)
                        lat += time.perf_counter() - t0
                        game.step(action)
                        moves += 1
                    scores.append(game.score)
                    tiles.append(max(game.best_tile, max_tile(game.board)))
                    steps.append(game.steps)
                    times.append(lat / max(1, moves) * 1000.0)
                    append(
                        f"{label} seed {10000 + i}: score={game.score} "
                        f"tile={tiles[-1]} moves={game.steps}\n"
                    )
                results[label] = {
                    "score": sum(scores) / games,
                    "tile": sum(tiles) / games,
                    "moves": sum(steps) / games,
                    "ms": sum(times) / games,
                }
            append("\n=== SUMMARY ===\n")
            for label, r in results.items():
                append(
                    f"{label}: score {r['score']:.0f}, tile {r['tile']:.0f}, "
                    f"moves {r['moves']:.0f}, {r['ms']:.0f} ms/move\n"
                )

        threading.Thread(target=run, daemon=True).start()

    def on_close(self) -> None:
        self.stop()
        self.root.destroy()


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--demo", action="store_true", help="Greedy vs Random, no model needed")
    p.add_argument("--seed", type=int, default=12345)
    p.add_argument(
        "--model",
        default=None,
        help="load this model inside the GUI (single board, no HTTP server), e.g. models/deployed/Qwen3.5-0.8B-2048-Best",
    )
    p.add_argument("--temperature", type=float, default=0.0)
    p.add_argument(
        "--autostart",
        action="store_true",
        help="start playing automatically once an in-process model finishes loading",
    )
    p.add_argument("--delay", type=int, default=30, help="delay between visible moves, ms")
    args = p.parse_args()
    root = tk.Tk()
    root.geometry("900x780" if args.model else "1000x720")
    App(
        root,
        args.demo,
        args.seed,
        model_path=args.model,
        temperature=args.temperature,
        autostart=args.autostart,
        delay_ms=args.delay,
    )
    root.mainloop()


if __name__ == "__main__":
    main()
