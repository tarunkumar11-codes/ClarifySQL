"""Deterministic offline fake LLM client for unit tests and demos."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel

from app.llm.client import BaseStructuredLLM, TransientLLMError

FakeResponse = str | dict[str, Any] | BaseModel | Exception


@dataclass
class RecordedCall:
    """Captures one call made to ``FakeLLMClient`` for test assertions."""

    prompt: str
    system_prompt: str
    temperature: float
    json_mode: bool


class FakeLLMClient(BaseStructuredLLM):
    """In-memory fake LLM that replays scripted responses or a handler function.

    Inherits ``BaseStructuredLLM`` so tests exercise the exact same tenacity
    retry loop, JSON fence stripping, and Pydantic validation as production.
    """

    def __init__(
        self,
        responses: Iterable[FakeResponse] | None = None,
        *,
        handler: Callable[[str, str, float, bool], FakeResponse] | None = None,
        max_attempts: int = 3,
        retry_wait_s: float = 0.0,
    ) -> None:
        super().__init__(max_attempts=max_attempts, retry_wait_s=retry_wait_s)
        self._queue: list[FakeResponse] = list(responses or [])
        self._handler = handler
        self.calls: list[RecordedCall] = []

    def _complete_raw(
        self,
        prompt: str,
        *,
        system_prompt: str,
        temperature: float,
        json_mode: bool,
    ) -> str:
        self.calls.append(
            RecordedCall(
                prompt=prompt,
                system_prompt=system_prompt,
                temperature=temperature,
                json_mode=json_mode,
            )
        )
        if self._handler is not None:
            item = self._handler(prompt, system_prompt, temperature, json_mode)
        elif self._queue:
            item = self._queue.pop(0)
        else:
            raise TransientLLMError("FakeLLMClient ran out of scripted responses.")

        if isinstance(item, Exception):
            raise item
        if isinstance(item, BaseModel):
            return item.model_dump_json()
        if isinstance(item, dict):
            return json.dumps(item)
        return str(item)
