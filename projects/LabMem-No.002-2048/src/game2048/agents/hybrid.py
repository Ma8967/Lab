"""Confidence-gated hybrid: the model plays when it is sure, search otherwise."""

from __future__ import annotations

from typing import Any

from ..engine import Game2048


class HybridAgent:
    def __init__(self, model_agent: Any, search_agent: Any, threshold: float = 0.55) -> None:
        self.model_agent = model_agent
        self.search_agent = search_agent
        self.threshold = threshold
        self.name = f"hybrid-{getattr(model_agent, 'name', 'llm')}-{getattr(search_agent, 'name', 'search')}"
        self.last_meta: dict[str, Any] = {}

    def choose(self, game: Game2048) -> str:
        action = self.model_agent.choose(game)
        model_meta = getattr(self.model_agent, "last_meta", {}) or {}
        probs = model_meta.get("action_probs", {})
        confidence = max(probs.values()) if probs else 0.0
        meta = {
            "source": "model" if confidence >= self.threshold else "search",
            "confidence": round(confidence, 4),
            "action_probs": probs,
            "action_entropy": model_meta.get("action_entropy"),
            "model_action": action,
        }
        if confidence >= self.threshold:
            self.last_meta = meta
            return action
        fallback = self.search_agent.choose(game)
        meta["search_action"] = fallback
        self.last_meta = meta
        return fallback
