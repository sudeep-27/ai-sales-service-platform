"""Provider-agnostic LLM access: one structured-output call shape, a real provider adapter
and a deterministic fake for tests (docs/AI_DESIGN.md, shared layer).

Every feature asks for tool calls whose input matches a JSON schema, so answers are data we
validate, never free text we trust: `call_tool` forces one tool (triage), `converse` runs one
turn of a tool-using conversation (the sales assistant, which must finish with its `respond`
tool). No provider configured ⇒ `build_client` returns None and callers use their fallback.
"""

from __future__ import annotations

import asyncio
import random
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx

from app.core.config import Settings

ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"


def messages_url(base_url: str) -> str:
    """The Messages API endpoint under a configured host (ANTHROPIC_BASE_URL)."""
    return f"{base_url.rstrip('/')}/v1/messages"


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


@dataclass(frozen=True, slots=True)
class ToolSpec:
    """A tool the model may ask for (the backend decides whether and how it runs)."""

    name: str
    description: str
    schema: Mapping[str, Any]


@dataclass(frozen=True, slots=True)
class ToolUse:
    id: str
    name: str
    input: dict[str, Any]


@dataclass(frozen=True, slots=True)
class ChatTurn:
    """One model turn: any text, the tool calls it asked for, and the provider's content
    blocks (sent back unchanged with the tool results on the next turn)."""

    text: str
    tool_uses: tuple[ToolUse, ...]
    content: tuple[dict[str, Any], ...]
    model: str
    input_tokens: int
    output_tokens: int
    latency_ms: int


#: Messages use the Anthropic shape: {"role": "user" | "assistant", "content": str | blocks}.
Message = dict[str, Any]


class LLMClient(Protocol):
    provider: str
    model: str

    async def converse(
        self,
        *,
        system: str,
        messages: Sequence[Message],
        tools: Sequence[ToolSpec],
        max_tokens: int,
        timeout_seconds: float,
    ) -> ChatTurn: ...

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


#: A scripted conversation turn: the tool calls to make, as {"name": ..., "input": {...}}.
FakeTurn = list[dict[str, Any]]


@dataclass(slots=True)
class FakeLLM:
    """Deterministic stand-in: returns the scripted answers in order (or calls a function of
    the user text), or raises the scripted exception. Records every prompt it receives.

    For conversations, `turns` scripts each turn's tool calls (or an exception, or a function
    of the messages so far); every message list received is kept in `conversations`."""

    answers: list[dict[str, Any] | Exception] = field(default_factory=list)
    answer_for: Callable[[str], dict[str, Any]] | None = None
    turns: list[FakeTurn | Exception | Callable[[list[Message]], FakeTurn]] = field(
        default_factory=list
    )
    provider: str = "fake"
    model: str = "fake-model"
    prompts: list[str] = field(default_factory=list)
    conversations: list[list[Message]] = field(default_factory=list)
    systems: list[str] = field(default_factory=list)
    offered: list[list[str]] = field(default_factory=list)

    async def converse(
        self,
        *,
        system: str,
        messages: Sequence[Message],
        tools: Sequence[ToolSpec],
        max_tokens: int,
        timeout_seconds: float,
    ) -> ChatTurn:
        snapshot = [dict(m) for m in messages]
        self.conversations.append(snapshot)
        self.systems.append(system)
        self.offered.append([t.name for t in tools])
        if not self.turns:
            raise LLMError("FakeLLM has no scripted turn left")
        scripted = self.turns.pop(0)
        if isinstance(scripted, Exception):
            raise scripted
        calls = scripted(snapshot) if callable(scripted) else scripted
        uses = tuple(
            ToolUse(id=f"toolu_{len(self.conversations)}_{i}", name=c["name"], input=c["input"])
            for i, c in enumerate(calls)
        )
        content = tuple(
            {"type": "tool_use", "id": u.id, "name": u.name, "input": u.input} for u in uses
        )
        return ChatTurn(
            text="",
            tool_uses=uses,
            content=content,
            model=self.model,
            input_tokens=200,
            output_tokens=50,
            latency_ms=1,
        )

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
    """Claude Messages API at temperature 0: one forced tool call (`call_tool`) or one
    conversation turn that must call a tool (`converse`). One retry with jitter on timeouts
    and 5xx/429; anything else raises LLMError."""

    api_key: str
    model: str
    provider: str = "anthropic"
    transport: httpx.AsyncBaseTransport | None = None
    url: str = ANTHROPIC_URL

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
        started = time.perf_counter()
        payload = await self._post(body, timeout_seconds)
        return self._parse(payload, tool_name, started)

    async def converse(
        self,
        *,
        system: str,
        messages: Sequence[Message],
        tools: Sequence[ToolSpec],
        max_tokens: int,
        timeout_seconds: float,
    ) -> ChatTurn:
        """One turn in which the model must call at least one of `tools` (tool_choice any)."""
        body = {
            "model": self.model,
            "max_tokens": max_tokens,
            "temperature": 0,
            "system": system,
            "messages": list(messages),
            "tools": [
                {"name": t.name, "description": t.description, "input_schema": dict(t.schema)}
                for t in tools
            ],
            "tool_choice": {"type": "any"},
        }
        started = time.perf_counter()
        payload = await self._post(body, timeout_seconds)
        return self._parse_turn(payload, started)

    async def _post(self, body: Mapping[str, Any], timeout_seconds: float) -> Mapping[str, Any]:
        headers = {
            "x-api-key": self.api_key,
            "anthropic-version": ANTHROPIC_VERSION,
            "content-type": "application/json",
        }
        last_error = "no attempt"
        async with httpx.AsyncClient(timeout=timeout_seconds, transport=self.transport) as http:
            for attempt in range(2):
                try:
                    response = await http.post(self.url, json=body, headers=headers)
                except httpx.HTTPError as exc:
                    last_error = f"{type(exc).__name__}"
                else:
                    if response.status_code == 200:
                        payload = response.json()
                        if not isinstance(payload, Mapping):
                            raise LLMError("The AI provider sent an unexpected response.")
                        return payload
                    last_error = f"HTTP {response.status_code}"
                    if response.status_code < 500 and response.status_code != 429:
                        break
                if attempt == 0:
                    await asyncio.sleep(0.2 + random.random() * 0.3)  # noqa: S311 - jitter only
        raise LLMError(f"The AI provider did not answer ({last_error}).")

    def _parse_turn(self, payload: Mapping[str, Any], started: float) -> ChatTurn:
        blocks = payload.get("content") or []
        texts: list[str] = []
        uses: list[ToolUse] = []
        content: list[dict[str, Any]] = []
        for block in blocks:
            if not isinstance(block, Mapping):
                continue
            if block.get("type") == "text" and isinstance(block.get("text"), str):
                texts.append(block["text"])
                content.append({"type": "text", "text": block["text"]})
            elif (
                block.get("type") == "tool_use"
                and isinstance(block.get("id"), str)
                and isinstance(block.get("name"), str)
                and isinstance(block.get("input"), Mapping)
            ):
                use = ToolUse(id=block["id"], name=block["name"], input=dict(block["input"]))
                uses.append(use)
                content.append(
                    {"type": "tool_use", "id": use.id, "name": use.name, "input": use.input}
                )
        usage = payload.get("usage") or {}
        return ChatTurn(
            text="\n".join(texts).strip(),
            tool_uses=tuple(uses),
            content=tuple(content),
            model=str(payload.get("model") or self.model),
            input_tokens=int(usage.get("input_tokens") or 0),
            output_tokens=int(usage.get("output_tokens") or 0),
            latency_ms=round((time.perf_counter() - started) * 1000),
        )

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
            return AnthropicClient(
                api_key=key,
                model=settings.llm_model,
                url=messages_url(settings.anthropic_base_url),
            )

    if settings.llm_provider == "gemini" and settings.gemini_api_key is not None:
        from app.ai.llm.gemini import GeminiClient

        key = settings.gemini_api_key.get_secret_value().strip()

        if key:
            return GeminiClient(
                api_key=key,
                model=settings.llm_model,
                base_url=settings.gemini_base_url,
            )

    return None
