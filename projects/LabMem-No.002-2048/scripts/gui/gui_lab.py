"""2048 Model Lab: import local models, edit the prompt, play one or two boards.

Everything runs in this process.  There is no HTTP model server and no external
chat client.  Each board can load any local full model or LoRA adapter, or use
Greedy / Random.  The prompt is shared by both boards and can be edited at
runtime; the training default is prefilled.

Run:
    .\\run.ps1 scripts\\gui_lab.py
    .\\run.ps1 scripts\\gui_lab.py --two --autostart --delay 200
    .\\run.ps1 scripts\\gui_lab.py --model models\\Qwen3.5-0.8B-Pure --autostart

Model paths can be typed, pasted, or chosen with "Browse…".  A model directory
must contain ``config.json`` (full model) or ``adapter_config.json`` (LoRA).
"""

from __future__ import annotations

import argparse
import gc
import os
import queue
import string
import sys
import threading
import time
import tkinter as tk
import traceback
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext, ttk
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
os.environ.setdefault("HF_HOME", str(ROOT / ".hf"))
os.environ["NO_PROXY"] = "localhost,127.0.0.1,::1"
os.environ["no_proxy"] = os.environ["NO_PROXY"]
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from game2048.encoding import SYSTEM_PROMPT, USER_PROMPT_TEMPLATE  # noqa: E402
from game2048.engine import Game2048, max_tile  # noqa: E402
from gui_2048 import (  # noqa: E402
    Backend,
    GamePanel,
    GreedyBackend,
    RandomBackend,
    make_stub,
)

# Loading two models at the same time can transiently double peak VRAM, so the
# loaders queue up; inference itself is still per-board.
LOAD_LOCK = threading.Lock()
# Two boards share one GPU.  Unsloth's first forward compiles kernels, and two
# concurrent first-forwards can race, so moves are serialized (a move is only
# 50-100 ms; the board threads still interleave).
INFER_LOCK = threading.Lock()
PROMPT_FIELDS = {"board", "board_values", "legal", "steps", "score"}
DEFAULTS = (SYSTEM_PROMPT, USER_PROMPT_TEMPLATE)
SPECIAL = ("[Greedy]", "[Random]")


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def resolve_path(value: str) -> Path:
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = ROOT / path
    return path.resolve()


def discover_models() -> list[str]:
    """Find full models and LoRA adapters without touching their weights.

    The tree is classified (``models/{base,official,deployed}`` and
    ``outputs/checkpoints/{sft,grpo,experiments}``), so this walks nested
    directories.  Intermediate ``checkpoint-*``, ``ref`` and ``logs`` folders
    are skipped to keep the list usable.
    """
    found: set[str] = set()

    def add(directory: Path) -> None:
        if not directory.is_dir():
            return
        if not (directory / "config.json").exists() and not (
            directory / "adapter_config.json"
        ).exists():
            return
        if not any(directory.glob("*.safetensors")) and not any(directory.glob("*.bin")):
            return
        found.add(str(directory.relative_to(ROOT)).replace("\\", "/"))

    for base in (ROOT / "models", ROOT / "outputs" / "checkpoints"):
        if not base.exists():
            continue
        for directory in base.rglob("*"):
            if not directory.is_dir():
                continue
            relative_parts = set(directory.relative_to(base).parts)
            if ".cache" in relative_parts or directory.name.startswith("."):
                continue
            if directory.name.startswith("checkpoint-"):
                continue
            if directory.name in {"logs", "ref"}:
                continue
            add(directory)

    def sort_key(value: str) -> tuple[int, int, str]:
        low = value.lower()
        if low.endswith("qwen3.5-0.8b-pure"):
            return (0, 0, value)
        if "2048-best" in low:
            return (1, 0, value)
        if low.endswith("qwen3.5-0.8b"):
            return (2, 0, value)
        if "rejected" in low:
            return (5, 0, value)
        if low.endswith("/best"):
            return (3, 0, value)
        if low.endswith("/last"):
            return (4, 0, value)
        return (3, 1, value)

    return sorted(found, key=sort_key)


def validate_template(template: str) -> None:
    try:
        parts = list(string.Formatter().parse(template))
    except ValueError as exc:
        raise ValueError(f"模板语法错误：{exc}") from exc
    for _, field, _, _ in parts:
        if field is None:
            continue
        name = field.split(".")[0].split("[")[0]
        if name not in PROMPT_FIELDS:
            raise ValueError(
                f"未知占位符 {{{field}}}；可用：{', '.join(sorted(PROMPT_FIELDS))}"
            )
    try:
        template.format(board="...", board_values="...", legal="U D L R", steps=0, score=0)
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"模板无法格式化：{exc}") from exc


def free_cuda() -> None:
    gc.collect()
    try:
        import torch

        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except Exception:  # noqa: BLE001
        pass


# ---------------------------------------------------------------------------
# in-process model backend
# ---------------------------------------------------------------------------


class PromptedLocalBackend(Backend):
    """A local model loaded in this process with a configurable prompt."""

    def __init__(
        self,
        model_path: str,
        system_prompt: str,
        user_template: str,
        temperature: float = 0.0,
        max_seq_length: int = 256,
    ) -> None:
        self.model_path = str(resolve_path(model_path))
        self.name = Path(self.model_path).name
        self.system_prompt = system_prompt
        self.user_template = user_template
        self.temperature = temperature
        self.max_seq_length = max_seq_length
        self.agent: Any = None
        self.error: Exception | None = None
        self.error_detail = ""
        self.load_seconds: float | None = None
        self.cancelled = False
        self.ready = threading.Event()
        self._thread = threading.Thread(target=self._load, name=f"load-{self.name}", daemon=True)
        self._thread.start()

    def _load(self) -> None:
        model = None
        tokenizer = None
        with LOAD_LOCK:
            if self.cancelled:
                self.ready.set()
                return
            try:
                from game2048.agents.llm import LocalLLMAgent, load_for_inference

                started = time.perf_counter()
                model, tokenizer = load_for_inference(
                    self.model_path, max_seq_length=self.max_seq_length
                )
                if self.cancelled:
                    model = None
                    tokenizer = None
                else:
                    # Read the prompt fields now so an edit made while the
                    # weights were loading still applies.
                    self.agent = LocalLLMAgent(
                        model,
                        tokenizer,
                        temperature=self.temperature,
                        constrain=True,
                        system_prompt=self.system_prompt,
                        user_template=self.user_template,
                    )
                    self.load_seconds = time.perf_counter() - started
            except Exception as exc:  # noqa: BLE001
                self.error = exc
                self.error_detail = traceback.format_exc()
            finally:
                self.ready.set()
        if self.cancelled:
            free_cuda()

    def matches(self, path: str, system_prompt: str, user_template: str) -> bool:
        return (
            not self.cancelled
            and self.error is None
            and self.model_path == path
            and self.system_prompt == system_prompt
            and self.user_template == user_template
        )

    def unload(self) -> None:
        self.cancelled = True
        self.agent = None
        free_cuda()

    def act(self, board, score, steps):
        if self.cancelled:
            raise RuntimeError("model has been unloaded")
        if not self.ready.is_set():
            raise RuntimeError("model is still loading")
        if self.error is not None:
            raise RuntimeError(f"model load failed: {type(self.error).__name__}: {self.error}")
        with INFER_LOCK:
            action = self.agent.choose(make_stub(board, score, steps))
            meta = self.agent.last_meta
        return action, meta


# ---------------------------------------------------------------------------
# prompt dialog
# ---------------------------------------------------------------------------


class PromptDialog(tk.Toplevel):
    def __init__(self, app: "App") -> None:
        super().__init__(app.root)
        self.app = app
        self.title("Prompt · shared by both boards")
        self.geometry("860x560")
        self.transient(app.root)
        self.grab_set()

        body = ttk.Frame(self, padding=12)
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=1)
        body.rowconfigure(1, weight=1)
        body.rowconfigure(3, weight=2)

        ttk.Label(body, text="System prompt").grid(row=0, column=0, sticky="w")
        self.system_text = scrolledtext.ScrolledText(
            body, height=4, wrap="word", font=("Consolas", 10)
        )
        self.system_text.grid(row=1, column=0, sticky="nsew", pady=(2, 10))
        self.system_text.insert("1.0", app.prompt_system)

        ttk.Label(body, text="User template").grid(row=2, column=0, sticky="w")
        self.user_text = scrolledtext.ScrolledText(
            body, height=10, wrap="word", font=("Consolas", 10)
        )
        self.user_text.grid(row=3, column=0, sticky="nsew", pady=(2, 8))
        self.user_text.insert("1.0", app.prompt_template)

        hint = (
            "占位符：{board}  log2 棋盘    {board_values}  实际数字棋盘    "
            "{legal}  合法动作    {steps}  步数    {score}  分数\n"
            "微调模型使用默认提示词效果最好；自定义提示词会改变输入分布、通常降低成绩。"
            "提示词预算约 256 tokens，过长会被截断。"
        )
        ttk.Label(body, text=hint, foreground="#666", justify="left").grid(
            row=4, column=0, sticky="w", pady=(0, 8)
        )

        buttons = ttk.Frame(body)
        buttons.grid(row=5, column=0, sticky="e")
        ttk.Button(buttons, text="Reset to default", command=self.reset).pack(side="left", padx=4)
        ttk.Button(buttons, text="Cancel", command=self.destroy).pack(side="left", padx=4)
        ttk.Button(buttons, text="Apply", command=self.apply).pack(side="left", padx=4)

        self.protocol("WM_DELETE_WINDOW", self.destroy)

    def reset(self) -> None:
        for widget, text in ((self.system_text, DEFAULTS[0]), (self.user_text, DEFAULTS[1])):
            widget.delete("1.0", "end")
            widget.insert("1.0", text)

    def apply(self) -> None:
        system_prompt = self.system_text.get("1.0", "end").rstrip("\n")
        user_template = self.user_text.get("1.0", "end").rstrip("\n")
        try:
            validate_template(user_template)
        except ValueError as exc:
            messagebox.showerror("Invalid template", str(exc), parent=self)
            return
        self.app.apply_prompt(system_prompt, user_template)
        self.destroy()


# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------


class App:
    def __init__(
        self,
        root: tk.Tk,
        seed: int,
        model_a: str | None = None,
        model_b: str | None = None,
        two_boards: bool = False,
        autostart: bool = False,
        delay_ms: int = 200,
    ) -> None:
        self.root = root
        self.root.title("2048 Model Lab · local models · editable prompt")
        self.root.configure(bg="#faf8ef")
        self.running = False
        self.threads: list[threading.Thread] = []
        self.pending_start = False
        self.backends: dict[str, Backend | None] = {"A": None, "B": None}
        self.prompt_system, self.prompt_template = DEFAULTS
        self.discovered = discover_models()
        self.choices = list(SPECIAL) + self.discovered
        self.autostart = autostart

        self.two_var = tk.BooleanVar(value=two_boards)

        # top controls -----------------------------------------------------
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
        ttk.Checkbutton(
            top, text="Two boards", variable=self.two_var, command=self.toggle_boards
        ).pack(side="left", padx=(16, 4))
        ttk.Label(top, text="Delay ms").pack(side="left", padx=(12, 4))
        self.delay_var = tk.IntVar(value=delay_ms)
        ttk.Scale(top, from_=0, to=300, variable=self.delay_var, length=110).pack(side="left")
        self.speed_label = ttk.Label(top, text=str(delay_ms))
        self.speed_label.pack(side="left", padx=4)
        self.delay_var.trace_add(
            "write", lambda *_: self.speed_label.configure(text=str(self.delay_var.get()))
        )
        ttk.Button(top, text="Benchmark 3 games", command=self.benchmark).pack(
            side="right", padx=4
        )

        # model import -----------------------------------------------------
        box = ttk.LabelFrame(root, text="Models", padding=8)
        box.pack(fill="x", padx=10, pady=(0, 6))
        box.columnconfigure(0, weight=1)

        self.model_vars: dict[str, tk.StringVar] = {}
        self.model_status: dict[str, tk.StringVar] = {}
        self.model_status_labels: dict[str, ttk.Label] = {}
        self.model_rows: dict[str, ttk.Frame] = {}
        self.model_combos: dict[str, ttk.Combobox] = {}
        defaults = {
            "A": model_a or self._default_model(0),
            "B": model_b or self._default_model(1),
        }
        for index, side in enumerate(("A", "B")):
            row = ttk.Frame(box)
            row.grid(row=index, column=0, sticky="ew", pady=2)
            row.columnconfigure(1, weight=1)
            ttk.Label(row, text=f"Board {side}", width=8, font=("Segoe UI", 9, "bold")).grid(
                row=0, column=0, sticky="w"
            )
            var = tk.StringVar(value=defaults[side])
            combo = ttk.Combobox(row, textvariable=var, values=self.choices, width=54)
            combo.grid(row=0, column=1, sticky="ew", padx=6)
            ttk.Button(row, text="Browse…", command=lambda s=side: self.browse(s)).grid(
                row=0, column=2, padx=3
            )
            ttk.Button(row, text="Load", command=lambda s=side: self.load_one(s)).grid(
                row=0, column=3, padx=3
            )
            ttk.Button(row, text="Unload", command=lambda s=side: self.unload_one(s)).grid(
                row=0, column=4, padx=3
            )
            status = tk.StringVar(value="not loaded")
            label = ttk.Label(row, textvariable=status, width=34, foreground="#888")
            label.grid(row=0, column=5, padx=6)
            self.model_vars[side] = var
            self.model_status[side] = status
            self.model_status_labels[side] = label
            self.model_rows[side] = row
            self.model_combos[side] = combo

        promptbar = ttk.Frame(box)
        promptbar.grid(row=2, column=0, sticky="ew", pady=(6, 0))
        self.prompt_summary = tk.StringVar(value="Prompt: default (training format)")
        ttk.Label(promptbar, textvariable=self.prompt_summary).pack(side="left")
        ttk.Button(promptbar, text="Edit prompt…", command=self.open_prompt).pack(
            side="left", padx=8
        )
        ttk.Button(promptbar, text="Refresh models", command=self.refresh_models).pack(
            side="left", padx=4
        )
        ttk.Label(promptbar, text="(prompt shared by both boards)", foreground="#888").pack(
            side="left", padx=8
        )

        # boards -----------------------------------------------------------
        self.content = ttk.Frame(root, padding=10)
        self.content.pack(fill="both", expand=True)
        self.content.rowconfigure(0, weight=1)
        self.content.columnconfigure(0, weight=1)
        self.content.columnconfigure(1, weight=1)
        self.panels = {
            "A": GamePanel(self.content, "Board A", "waiting"),
            "B": GamePanel(self.content, "Board B", "waiting"),
        }
        self.panels["A"].grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        self.panels["B"].grid(row=0, column=1, sticky="nsew", padx=(6, 0))

        self.status_var = tk.StringVar(value="select a model, then press Start")
        ttk.Label(root, textvariable=self.status_var, padding=(10, 4), foreground="#555").pack(
            fill="x", anchor="w"
        )

        self.new_game()
        self.toggle_boards(initial=True)
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.after(50, self.poll)
        if self.autostart:
            self.root.after(600, self.start)

    # -- small helpers -----------------------------------------------------
    def _default_model(self, index: int) -> str:
        for value in self.discovered:
            low = value.lower()
            if index == 0 and low.endswith("qwen3.5-0.8b-pure"):
                return value
            if index == 1 and "2048-best" in low:
                return value
        if len(self.discovered) > index:
            return self.discovered[index]
        return ""

    def visible_sides(self) -> tuple[str, ...]:
        return ("A", "B") if self.two_var.get() else ("A",)

    def _set_status(self, side: str, text: str, color: str = "#666") -> None:
        self.model_status[side].set(text)
        self.model_status_labels[side].configure(foreground=color)

    def _ready_text(self, backend: PromptedLocalBackend) -> str:
        if backend.load_seconds is None:
            return f"ready · {backend.name}"
        return f"ready · {backend.name} · {backend.load_seconds:.1f}s"

    def _policy(self, side: str) -> tuple[str, str | None]:
        value = self.model_vars[side].get().strip()
        if value == "[Greedy]":
            return "greedy", None
        if value == "[Random]":
            return "random", None
        if not value:
            raise ValueError("请选择一个模型，或输入模型目录路径")
        path = resolve_path(value)
        if not path.exists():
            raise ValueError(f"路径不存在：{path}")
        if not (path / "config.json").exists() and not (path / "adapter_config.json").exists():
            raise ValueError(f"不是模型目录（缺少 config.json / adapter_config.json）：{path}")
        return "model", str(path)

    def _label_for(self, side: str) -> str:
        value = self.model_vars[side].get().strip()
        if value in SPECIAL:
            return value.strip("[]")
        name = Path(value).name
        return name or "model"

    def _unload_backend(self, side: str) -> None:
        backend = self.backends.get(side)
        if isinstance(backend, PromptedLocalBackend):
            backend.unload()
        self.backends[side] = None
        self._set_status(side, "not loaded", "#888")

    # -- model import ------------------------------------------------------
    def refresh_models(self) -> None:
        """Rescan models/ and checkpoints without restarting the GUI."""
        self.discovered = discover_models()
        self.choices = list(SPECIAL) + self.discovered
        for combo in self.model_combos.values():
            combo.configure(values=self.choices)
        self.status_var.set(
            f"model list refreshed · {len(self.discovered)} local models/adapters"
        )

    def browse(self, side: str) -> None:
        initial = ROOT / "models" if (ROOT / "models").exists() else ROOT
        chosen = filedialog.askdirectory(
            parent=self.root, initialdir=str(initial), title=f"Choose model for board {side}"
        )
        if not chosen:
            return
        path = Path(chosen)
        try:
            value = str(path.relative_to(ROOT)).replace("\\", "/")
        except ValueError:
            value = str(path)
        self.model_vars[side].set(value)

    def load_one(self, side: str) -> None:
        if not self.stop(wait=3.0):
            self.status_var.set("a move is still finishing; try again")
            return
        try:
            policy, path = self._policy(side)
        except ValueError as exc:
            messagebox.showerror("Cannot load model", str(exc), parent=self.root)
            return

        current = self.backends.get(side)
        if policy != "model":
            if isinstance(current, PromptedLocalBackend):
                current.unload()
            if policy == "greedy":
                self.backends[side] = GreedyBackend()
                self._set_status(side, "Greedy", "#2a7")
            else:
                seed = int(self.seed_var.get() or 0) + (0 if side == "A" else 1)
                self.backends[side] = RandomBackend(seed)
                self._set_status(side, "Random", "#2a7")
            self.status_var.set(f"board {side}: {policy}")
            return

        assert path is not None
        if isinstance(current, PromptedLocalBackend) and current.matches(
            path, self.prompt_system, self.prompt_template
        ):
            self.status_var.set(
                f"board {side}: already loaded"
                if current.ready.is_set()
                else f"board {side}: already loading"
            )
            return
        if isinstance(current, PromptedLocalBackend):
            current.unload()
        self.backends[side] = PromptedLocalBackend(
            path, self.prompt_system, self.prompt_template
        )
        self._set_status(side, "loading…", "#888")
        self.status_var.set(f"loading {Path(path).name} in-process…")

    def unload_one(self, side: str) -> None:
        if not self.stop(wait=3.0):
            self.status_var.set("a move is still finishing; try again")
            return
        self._unload_backend(side)
        self.status_var.set(f"board {side}: unloaded")

    def apply_prompt(self, system_prompt: str, user_template: str) -> None:
        self.prompt_system = system_prompt
        self.prompt_template = user_template
        for backend in self.backends.values():
            if isinstance(backend, PromptedLocalBackend):
                backend.system_prompt = system_prompt
                backend.user_template = user_template
                if backend.agent is not None:
                    backend.agent.system_prompt = system_prompt
                    backend.agent.user_template = user_template
        default = (system_prompt, user_template) == DEFAULTS
        self.prompt_summary.set(
            "Prompt: default (training format)" if default else "Prompt: custom"
        )
        self.status_var.set("prompt applied to loaded model(s)")

    def open_prompt(self) -> None:
        self.stop(wait=1.0)
        PromptDialog(self)

    # -- board layout ------------------------------------------------------
    def toggle_boards(self, initial: bool = False) -> None:
        two = bool(self.two_var.get())
        if not initial:
            self.stop(wait=2.0)
        if two:
            self.model_rows["B"].grid()
            self.panels["B"].grid()
            self.content.columnconfigure(1, weight=1)
            self.root.geometry("1200x860")
        else:
            self.model_rows["B"].grid_remove()
            self.panels["B"].grid_remove()
            self.content.columnconfigure(1, weight=0)
            if not initial:
                self._unload_backend("B")
            self.root.geometry("980x860")
        if not initial:
            # Both boards should start from the same fresh seed when the
            # layout changes; otherwise one board would keep an old game.
            self.new_game()

    # -- game control ------------------------------------------------------
    def new_game(self) -> None:
        self.stop(wait=1.0)
        try:
            seed = int(self.seed_var.get())
        except ValueError:
            seed = 12345
            self.seed_var.set(str(seed))
        for side in self.visible_sides():
            self.panels[side].reset(seed, self._label_for(side))
        self.status_var.set(f"new game · seed {seed}")

    def stop(self, wait: float = 2.0) -> bool:
        self.running = False
        self.pending_start = False
        alive = False
        for thread in self.threads:
            thread.join(timeout=wait)
            if thread.is_alive():
                alive = True
        self.threads = []
        self.start_btn.configure(text="Start", state="normal")
        return not alive

    def start(self) -> None:
        if self.running or self.pending_start:
            return
        if not self.stop(wait=3.0):
            self.status_var.set("a move is still finishing; try again")
            return
        errors: list[str] = []
        need_load = False

        for side in self.visible_sides():
            try:
                policy, path = self._policy(side)
            except ValueError as exc:
                errors.append(f"{side}: {exc}")
                continue

            if policy == "greedy":
                if not isinstance(self.backends[side], GreedyBackend):
                    self.backends[side] = GreedyBackend()
                self._set_status(side, "Greedy", "#2a7")
                continue
            if policy == "random":
                if not isinstance(self.backends[side], RandomBackend):
                    seed = int(self.seed_var.get() or 0) + (0 if side == "A" else 1)
                    self.backends[side] = RandomBackend(seed)
                self._set_status(side, "Random", "#2a7")
                continue

            assert path is not None
            current = self.backends[side]
            if isinstance(current, PromptedLocalBackend) and current.matches(
                path, self.prompt_system, self.prompt_template
            ):
                if current.error is not None:
                    errors.append(
                        f"{side}: {type(current.error).__name__}: {current.error}"
                    )
                elif not current.ready.is_set():
                    need_load = True
                else:
                    self._set_status(side, self._ready_text(current), "#2a7")
            else:
                if isinstance(current, PromptedLocalBackend):
                    current.unload()
                self.backends[side] = PromptedLocalBackend(
                    path, self.prompt_system, self.prompt_template
                )
                self._set_status(side, "loading…", "#888")
                need_load = True

        if errors:
            messagebox.showerror("Cannot start", "\n".join(errors), parent=self.root)
            self.status_var.set("start failed")
            return
        if need_load:
            self.pending_start = True
            self.start_btn.configure(state="disabled", text="Loading…")
            self.status_var.set("loading model(s) in-process… first load 15–60s per model")
            return
        self._begin_workers()

    def _begin_workers(self) -> None:
        self.pending_start = False
        self.start_btn.configure(state="normal", text="Running…")
        self.running = True
        self.status_var.set("running")
        delay = max(0, int(self.delay_var.get())) / 1000.0
        self.threads = [
            threading.Thread(
                target=self.worker,
                args=(side, delay, self.panels[side].gen),
                daemon=True,
            )
            for side in self.visible_sides()
        ]
        for thread in self.threads:
            thread.start()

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
            game.step(action)
            panel.q.put(
                (
                    "snap",
                    {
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
                    },
                )
            )
            if delay:
                time.sleep(delay)
        panel.q.put(("done", None))

    def step_once(self) -> None:
        if self.pending_start:
            self.status_var.set("model is still loading")
            return
        for side in self.visible_sides():
            backend = self.backends[side]
            if isinstance(backend, PromptedLocalBackend) and not backend.ready.is_set():
                self.status_var.set(f"board {side}: model is still loading")
                return

        def run() -> None:
            for side in self.visible_sides():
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
                panel.q.put(
                    (
                        "snap",
                        {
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
                        },
                    )
                )

        threading.Thread(target=run, daemon=True).start()

    def poll(self) -> None:
        for side in self.visible_sides():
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

        for side in ("A", "B"):
            backend = self.backends.get(side)
            if isinstance(backend, PromptedLocalBackend):
                if backend.error is not None:
                    self._set_status(side, f"error · {type(backend.error).__name__}", "#a33")
                elif not backend.ready.is_set():
                    self._set_status(side, "loading…", "#888")
                elif self.running:
                    self._set_status(side, self._ready_text(backend), "#2a7")
                else:
                    self._set_status(side, self._ready_text(backend), "#2a7")

        if self.pending_start:
            loading = False
            failed = False
            for side in self.visible_sides():
                backend = self.backends.get(side)
                if isinstance(backend, PromptedLocalBackend):
                    if backend.error is not None:
                        failed = True
                    elif not backend.ready.is_set():
                        loading = True
            if failed:
                self.pending_start = False
                self.start_btn.configure(state="normal", text="Start")
                self.status_var.set("model load failed — see the model status above")
            elif not loading:
                self._begin_workers()

        self.root.after(50, self.poll)

    # -- benchmark ---------------------------------------------------------
    def benchmark(self) -> None:
        if not self.stop(wait=3.0):
            self.status_var.set("a move is still finishing; try again")
            return
        for side in self.visible_sides():
            backend = self.backends.get(side)
            if isinstance(backend, PromptedLocalBackend) and (
                backend.error is not None or not backend.ready.is_set()
            ):
                messagebox.showinfo(
                    "Benchmark", f"Board {side} is not loaded yet. Press Load or Start first.",
                    parent=self.root,
                )
                return
            if backend is None:
                messagebox.showinfo(
                    "Benchmark", f"Board {side} has no backend. Press Start first.",
                    parent=self.root,
                )
                return

        games = 3
        win = tk.Toplevel(self.root)
        win.title("Benchmark")
        win.geometry("620x420")
        text = scrolledtext.ScrolledText(win, wrap="word", font=("Consolas", 10))
        text.pack(fill="both", expand=True)

        def append(msg: str) -> None:
            def do_insert() -> None:
                text.insert("end", msg)
                text.see("end")

            win.after(0, do_insert)

        append(f"Running {games} games per board, sequential, seeds 10000+...\n")
        sides = self.visible_sides()
        labels = {side: self._label_for(side) for side in sides}
        backends = {side: self.backends[side] for side in sides}

        def run() -> None:
            results: dict[str, dict[str, float]] = {}
            for side in sides:
                label = labels[side]
                backend = backends[side]
                assert backend is not None
                scores, tiles, steps, times = [], [], [], []
                for i in range(games):
                    game = Game2048(seed=10000 + i)
                    latency = 0.0
                    moves = 0
                    while not game.done:
                        started = time.perf_counter()
                        action, _ = backend.act(game.board, game.score, game.steps)
                        latency += time.perf_counter() - started
                        game.step(action)
                        moves += 1
                    scores.append(game.score)
                    tiles.append(max(game.best_tile, max_tile(game.board)))
                    steps.append(game.steps)
                    times.append(latency / max(1, moves) * 1000.0)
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
            for label, result in results.items():
                append(
                    f"{label}: score {result['score']:.0f}, tile {result['tile']:.0f}, "
                    f"moves {result['moves']:.0f}, {result['ms']:.0f} ms/move\n"
                )

        threading.Thread(target=run, daemon=True).start()

    # -- shutdown ----------------------------------------------------------
    def on_close(self) -> None:
        self.stop(wait=1.0)
        for backend in self.backends.values():
            if isinstance(backend, PromptedLocalBackend):
                backend.unload()
        self.root.destroy()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", type=int, default=12345)
    parser.add_argument("--model", default=None, help="preselect board A")
    parser.add_argument("--model-b", default=None, help="preselect board B")
    parser.add_argument("--two", action="store_true", help="start with two boards")
    parser.add_argument("--autostart", action="store_true", help="load and start immediately")
    parser.add_argument("--delay", type=int, default=200, help="visual delay between moves, ms")
    args = parser.parse_args()

    root = tk.Tk()
    root.geometry("1200x860" if args.two else "980x860")
    App(
        root,
        args.seed,
        model_a=args.model,
        model_b=args.model_b,
        two_boards=args.two,
        autostart=args.autostart,
        delay_ms=args.delay,
    )
    root.mainloop()


if __name__ == "__main__":
    main()
