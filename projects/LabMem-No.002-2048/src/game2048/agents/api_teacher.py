"""DeepSeek API teacher.

The teacher is only asked for a move, never for a long explanation.  Keep the
prompt identical to the student's prompt so SFT is true policy distillation.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

from ..encoding import SYSTEM_PROMPT, parse_action_strict, user_prompt
from ..engine import Board


@dataclass
class TeacherResponse:
    action: str | None
    raw: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    model: str = ""
    error: str | None = None


class DeepSeekTeacher:
    def __init__(
        self,
        model: str = "deepseek-flash",
        api_key: str | None = None,
        base_url: str = "https://api.deepseek.com",
        temperature: float = 0.0,
        max_tokens: int = 8,
        timeout: float = 45.0,
        disable_thinking: bool = True,
    ) -> None:
        from openai import AsyncOpenAI

        key = api_key or os.environ.get("DEEPSEEK_API_KEY")
        if not key:
            raise RuntimeError(
                "DEEPSEEK_API_KEY is not set. Set it in the environment or pass --api-key."
            )
        self.client = AsyncOpenAI(api_key=key, base_url=base_url, timeout=timeout, max_retries=0)
        self.model = model
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.disable_thinking = disable_thinking
        self.name = f"deepseek:{model}"

    async def act(
        self,
        board: Board,
        score: int | None = None,
        steps: int | None = None,
        include_legal: bool = True,
    ) -> TeacherResponse:
        prompt = user_prompt(board, score=score, steps=steps, include_legal=include_legal)
        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ],
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
        }
        if self.disable_thinking:
            kwargs["extra_body"] = {"thinking": {"type": "disabled"}}

        try:
            resp = await self.client.chat.completions.create(**kwargs)
        except Exception as exc:  # noqa: BLE001 - surfaced to the caller
            # Some deployments reject the `thinking` extension.  Retry once
            # without it so a provider change does not silently kill the run.
            if "extra_body" in kwargs:
                kwargs.pop("extra_body")
                try:
                    resp = await self.client.chat.completions.create(**kwargs)
                except Exception as exc2:  # noqa: BLE001
                    return TeacherResponse(
                        None, "", model=self.model, error=f"{type(exc2).__name__}: {exc2}"
                    )
            else:
                return TeacherResponse(None, "", model=self.model, error=f"{type(exc).__name__}: {exc}")

        text = (resp.choices[0].message.content or "").strip()
        usage = getattr(resp, "usage", None)
        return TeacherResponse(
            action=parse_action_strict(text),
            raw=text,
            prompt_tokens=getattr(usage, "prompt_tokens", 0) or 0,
            completion_tokens=getattr(usage, "completion_tokens", 0) or 0,
            model=self.model,
        )


class HeuristicTeacher:
    """Local, free teacher with the same async interface as DeepSeekTeacher."""

    def __init__(self, depth: int = 2, sample_cells: int = 4) -> None:
        from .heuristic import ExpectimaxAgent

        self.agent = ExpectimaxAgent(depth=depth, sample_cells=sample_cells)
        self.name = self.agent.name

    async def act(
        self,
        board: Board,
        score: int | None = None,
        steps: int | None = None,
        include_legal: bool = True,
    ) -> TeacherResponse:
        from ..engine import Game2048

        game = Game2048.__new__(Game2048)
        game.board = tuple(board)
        action = self.agent.choose(game)
        return TeacherResponse(action=action, raw=action, model=self.name)
