"""Tiny HTTP model service for the 2048 GUI / any external client.

Contract
--------
POST /move
  {"board": [16 ints], "score": int, "steps": int, "legal": ["U","D","L","R"]}
  -> {"action": "L", "latency_ms": 42.0, "probs": {...},
      "source": "model"|"search", "confidence": 0.55, "model": "..."}

GET /health -> {"ok": true, "model": "...", "backend": "..."}

Run one server per model, e.g.:
  python scripts/gui/model_server.py --model models/deployed/Qwen3.5-0.8B-2048-Best --port 8001
  python scripts/gui/model_server.py --model outputs/checkpoints/grpo/grpo_more/best --port 8002

Hybrid (model + expectimax search):
  python scripts/gui/model_server.py --backend hybrid \
      --model models/deployed/Qwen3.5-0.8B-2048-Best --port 8000 \
      --depth 2 --hybrid-threshold 0.55

Use --backend random|greedy to test the UI without a GPU/model.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("HF_HOME", str(ROOT / ".hf"))
os.environ["NO_PROXY"] = "localhost,127.0.0.1,::1"

from game2048.engine import ACTIONS, Game2048  # noqa: E402

AGENT = None
LOCK = threading.Lock()
MODEL_NAME = ""
BACKEND = ""


def make_agent(args):
    if args.backend == "random":
        from game2048.agents.heuristic import RandomAgent

        return RandomAgent(seed=args.seed)
    if args.backend == "greedy":
        from game2048.agents.heuristic import GreedyAgent

        return GreedyAgent()
    from game2048.agents.llm import LocalLLMAgent, load_for_inference

    model, tokenizer = load_for_inference(args.model, max_seq_length=args.max_seq)
    model_agent = LocalLLMAgent(
        model,
        tokenizer,
        temperature=args.temperature,
        constrain=not args.no_constrain,
    )
    if args.backend == "hybrid":
        from game2048.agents.heuristic import ExpectimaxAgent
        from game2048.agents.hybrid import HybridAgent

        search_agent = ExpectimaxAgent(depth=args.depth, sample_cells=args.sample_cells)
        return HybridAgent(
            model_agent,
            search_agent,
            threshold=args.hybrid_threshold,
        )
    return model_agent


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address) -> None:
        # Clients (urllib, the GUI) close keep-alive sockets between moves;
        # Windows reports that as ECONNRESET.  It is not an error worth a
        # traceback, so keep the server log readable.
        exc = sys.exc_info()[1]
        if isinstance(exc, (ConnectionResetError, ConnectionAbortedError)):
            return
        super().handle_error(request, client_address)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args) -> None:  # noqa: A003
        print(f"[server] {self.address_string()} {format % args}", flush=True)

    def _send(self, code: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        if self.path.rstrip("/") in ("/health", ""):
            self._send(200, {"ok": True, "model": MODEL_NAME, "backend": BACKEND})
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self) -> None:  # noqa: N802
        if self.path.rstrip("/") != "/move":
            self._send(404, {"error": "not found"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            payload = json.loads(self.rfile.read(length) or b"{}")
            board = tuple(int(v) for v in payload["board"])
            if len(board) != 16:
                raise ValueError("board must have 16 cells")
            if any(v < 0 or (v & (v - 1)) != 0 for v in board):
                raise ValueError("cells must be 0 or powers of two")
        except Exception as exc:  # noqa: BLE001
            self._send(400, {"error": f"bad request: {exc}"})
            return

        game = Game2048.__new__(Game2048)
        game.board = board
        game.score = int(payload.get("score", 0))
        game.steps = int(payload.get("steps", 0))
        game.done = False

        started = time.perf_counter()
        try:
            with LOCK:
                action = AGENT.choose(game)
        except Exception as exc:  # noqa: BLE001
            self._send(500, {"error": f"{type(exc).__name__}: {exc}"})
            return
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        meta = getattr(AGENT, "last_meta", {}) or {}
        self._send(
            200,
            {
                "action": action if action in ACTIONS else None,
                "latency_ms": round(elapsed_ms, 2),
                "probs": meta.get("action_probs", {}),
                "entropy": meta.get("action_entropy"),
                "source": meta.get("source"),
                "confidence": meta.get("confidence"),
                "model_action": meta.get("model_action"),
                "search_action": meta.get("search_action"),
                "model": MODEL_NAME,
                "backend": BACKEND,
            },
        )


def main() -> None:
    global AGENT, MODEL_NAME, BACKEND
    p = argparse.ArgumentParser()
    p.add_argument("--model", default=str(ROOT / "models" / "deployed" / "Qwen3.5-0.8B-2048-Best"))
    p.add_argument(
        "--backend",
        choices=["model", "hybrid", "random", "greedy"],
        default="model",
    )
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8001)
    p.add_argument("--max-seq", type=int, default=160)
    p.add_argument("--temperature", type=float, default=0.0)
    p.add_argument("--no-constrain", action="store_true")
    p.add_argument("--seed", type=int, default=3407)
    p.add_argument("--depth", type=int, default=2, help="expectimax depth for hybrid")
    p.add_argument("--sample-cells", type=int, default=4, help="expectimax sample cells")
    p.add_argument("--hybrid-threshold", type=float, default=0.55)
    args = p.parse_args()

    BACKEND = args.backend
    MODEL_NAME = args.model if args.backend in ("model", "hybrid") else args.backend
    print(f"[server] loading {args.backend} / {MODEL_NAME} ...", flush=True)
    AGENT = make_agent(args)
    server = Server((args.host, args.port), Handler)
    print(f"[server] ready on http://{args.host}:{args.port}  model={MODEL_NAME}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()


