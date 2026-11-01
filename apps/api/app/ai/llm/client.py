"""Provider-agnostic LLM access: one structured-output call shape, a real provider adapter
and a deterministic fake for tests (docs/AI_DESIGN.md, shared layer).

Every feature asks for a single tool call whose input matches a JSON schema, so answers are
data we validate, never free text we trust. No provider configured ⇒ `build_client` returns
None and callers use their rule-based fallback.
"""

from __future__ import annotations

import asyncio
import random
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx

from app.core.config import Settings

ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"
ANTHROPIC_VERSION = "2023-06-01"


class LLMError(Exception):
    """The provider could not give a usable answer (timeout, HTTP error, no tool call)."""


@dataclass(frozen=True, slots=True)
class ToolCall:
    data: dict[str, Any]
    model: str
    input_tokens: int
    output_tokens: int
    latency_ms: int


class LLMClient(Protocol):
    provider: str
    model: str

    async def call_tool(
        self,
        *,
        system: str,
        user: str,
        tool_name: str,
        tool_description: str,
        schema: Mapping[str, Any],
        max_tokens: int,
        timeout_seconds: float,
    ) -> ToolCall: ...


@dataclass(slots=True)
class FakeLLM:
    """Deterministic stand-in: returns the scripted answers in order (or calls a function of
    the user text), or raises the scripted exception. Records every prompt it receives."""

    answers: list[dict[str, Any] | Exception] = field(default_factory=list)
    answer_for: Callable[[str], dict[str, Any]] | None = None
    provider: str = "fake"
    model: str = "fake-model"
    prompts: list[str] = field(default_factory=list)

    async def call_tool(
        self,
        *,
        system: str,
        user: str,
        tool_name: str,
        tool_description: str,
        schema: Mapping[str, Any],
        max_tokens: int,
        timeout_seconds: float,
    ) -> ToolCall:
        self.prompts.append(user)
        if self.answer_for is not None:
            data = self.answer_for(user)
        elif self.answers:
            answer = self.answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            data = answer
        else:
            raise LLMError("FakeLLM has no scripted answer left")
        return ToolCall(
            data=data, model=self.model, input_tokens=100, output_tokens=40, latency_ms=1
        )


@dataclass(slots=True)
class AnthropicClient:
    """Claude Messages API with one forced tool call (temperature 0). One retry with jitter
    on timeouts and 5xx/429; anything else raises LLMError."""

    api_key: str
    model: str
    provider: str = "anthropic"
    transport: httpx.AsyncBaseTransport | None = None

    async def call_tool(
        self,
        *,
        system: str,
        user: str,
        tool_name: str,
        tool_description: str,
        schema: Mapping[str, Any],
        max_tokens: int,
        timeout_seconds: float,
    ) -> ToolCall:
        body = {
            "model": self.model,
            "max_tokens": max_tokens,
            "temperature": 0,
            "system": system,
            "messages": [{"role": "user", "content": user}],
            "tools": [
                {"name": tool_name, "description": tool_description, "input_schema": dict(schema)}
            ],
            "tool_choice": {"type": "tool", "name": tool_name},
        }
        headers = {
            "x-api-key": self.api_key,
            "anthropic-version": ANTHROPIC_VERSION,
            "content-type": "application/json",
        }
        started = time.perf_counter()
        last_error = "no attempt"
        async with httpx.AsyncClient(timeout=timeout_seconds, transport=self.transport) as http:
            for attempt in range(2):
                try:
                    response = await http.post(ANTHROPIC_URL, json=body, headers=headers)
                except httpx.HTTPError as exc:
                    last_error = f"{type(exc).__name__}"
                else:
                    if response.status_code == 200:
                        return self._parse(response.json(), tool_name, started)
                    last_error = f"HTTP {response.status_code}"
                    if response.status_code < 500 and response.status_code != 429:
                        break
                if attempt == 0:
                    await asyncio.sleep(0.2 + random.random() * 0.3)  # noqa: S311 - jitter only
        raise LLMError(f"The AI provider did not answer ({last_error}).")

    def _parse(self, payload: Mapping[str, Any], tool_name: str, started: float) -> ToolCall:
        blocks = payload.get("content") or []
        for block in blocks:
            if (
                isinstance(block, Mapping)
                and block.get("type") == "tool_use"
                and block.get("name") == tool_name
                and isinstance(block.get("input"), Mapping)
            ):
                usage = payload.get("usage") or {}
                return ToolCall(
                    data=dict(block["input"]),
                    model=str(payload.get("model") or self.model),
                    input_tokens=int(usage.get("input_tokens") or 0),
                    output_tokens=int(usage.get("output_tokens") or 0),
                    latency_ms=round((time.perf_counter() - started) * 1000),
                )
        raise LLMError("The AI provider answered without the expected structured result.")


def build_client(settings: Settings) -> LLMClient | None:
    """The configured provider, or None (rule-based fallbacks only)."""
    if settings.llm_provider == "anthropic" and settings.anthropic_api_key is not None:
        key = settings.anthropic_api_key.get_secret_value().strip()
        if key:
            return AnthropicClient(api_key=key, model=settings.llm_model)
    return None
