"""The assistant's tool-use loop (docs/AI_DESIGN.md §B).

The model sees only the allowed tools and must end with `respond`. Each tool call is
handed to an executor supplied by the caller (the backend service), which validates the
input, checks the user's permissions and runs the operation; the model never touches the
database. The final answer is then checked: products and sources must come from this
turn's tool results, and every number or date must be traceable to the evidence.

No database or HTTP here, so the loop is tested with `FakeLLM` and a fake executor.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

import structlog

from app.ai.assistant.guards import build_evidence, unsafe_instructions, untraceable_claims
from app.ai.assistant.prompts import (
    RESPOND_DESCRIPTION,
    RESPOND_SCHEMA,
    RESPOND_TOOL,
    tool_result,
    wrap_user,
)
from app.ai.llm.client import ChatTurn, LLMClient, LLMError, Message, ToolSpec

logger = structlog.get_logger(__name__)

RESPOND = ToolSpec(name=RESPOND_TOOL, description=RESPOND_DESCRIPTION, schema=RESPOND_SCHEMA)
MAX_MESSAGE_CHARS = 2000
MAX_FOLLOW_UP_CHARS = 150

LoopStatus = Literal["ok", "blocked", "unsafe", "no_answer", "error", "timeout"]


@dataclass(frozen=True, slots=True)
class ToolOutcome:
    """What a tool returned: `data` goes to the model; the id sets say which products,
    document sources and pending actions the answer may refer to."""

    data: dict[str, Any]
    is_error: bool = False
    product_ids: tuple[str, ...] = ()
    source_ids: tuple[str, ...] = ()
    action_id: str | None = None


Executor = Callable[[str, dict[str, Any]], Awaitable[ToolOutcome]]


@dataclass(frozen=True, slots=True)
class Reply:
    message: str
    product_ids: tuple[str, ...]
    source_ids: tuple[str, ...]
    follow_ups: tuple[str, ...]
    action_id: str | None
    needs_human: bool


@dataclass(frozen=True, slots=True)
class ToolTrace:
    name: str
    ok: bool


@dataclass(slots=True)
class LoopResult:
    status: LoopStatus
    reply: Reply | None = None
    error: str | None = None
    rounds: int = 0
    model: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0
    tools: list[ToolTrace] = field(default_factory=list)
    #: Everything tools returned this turn, in order, for cards and sources.
    product_ids: list[str] = field(default_factory=list)
    source_ids: list[str] = field(default_factory=list)
    action_ids: list[str] = field(default_factory=list)
    untraceable: list[str] = field(default_factory=list)


def _strings(value: Any, limit: int, max_chars: int) -> tuple[str, ...]:
    if not isinstance(value, list):
        return ()
    out = [v.strip()[:max_chars] for v in value if isinstance(v, str) and v.strip()]
    return tuple(dict.fromkeys(out))[:limit]


def parse_reply(data: dict[str, Any], result: LoopResult) -> Reply | None:
    """The respond tool's input, keeping only references this turn's tools produced."""
    message = data.get("message")
    if not isinstance(message, str) or not message.strip():
        return None
    seen_products, seen_sources = set(result.product_ids), set(result.source_ids)
    action = data.get("action_id")
    return Reply(
        message=message.strip()[:MAX_MESSAGE_CHARS],
        product_ids=tuple(
            p for p in _strings(data.get("product_ids"), 6, 64) if p in seen_products
        ),
        source_ids=tuple(s for s in _strings(data.get("source_ids"), 6, 64) if s in seen_sources),
        follow_ups=_strings(data.get("follow_up_questions"), 3, MAX_FOLLOW_UP_CHARS),
        action_id=action if isinstance(action, str) and action in result.action_ids else None,
        needs_human=data.get("needs_human") is True,
    )


def _account(result: LoopResult, turn: ChatTurn) -> None:
    result.rounds += 1
    result.model = turn.model
    result.input_tokens += turn.input_tokens
    result.output_tokens += turn.output_tokens
    result.latency_ms += turn.latency_ms


async def _run_tool(execute: Executor, name: str, payload: dict[str, Any]) -> ToolOutcome:
    try:
        return await execute(name, payload)
    except Exception:  # a failing tool must not end the conversation
        logger.exception("assistant_tool_failed", tool=name)
        return ToolOutcome(
            data={"error": "The tool failed. Try another way or say so."}, is_error=True
        )


async def run(
    llm: LLMClient,
    *,
    system: str,
    history: Sequence[Message],
    user_text: str,
    tools: Sequence[ToolSpec],
    execute: Executor,
    evidence_texts: Sequence[str],
    user_texts: Sequence[str] = (),
    max_rounds: int,
    max_tokens: int,
    call_timeout_seconds: float,
    total_timeout_seconds: float,
) -> LoopResult:
    """One user message through the model and tools. `evidence_texts` are earlier verified
    answers; `user_texts` the user's earlier messages (both for the grounding check)."""
    result = LoopResult(status="no_answer")
    try:
        async with asyncio.timeout(total_timeout_seconds):
            await _loop(
                llm,
                result,
                system=system,
                history=history,
                user_text=user_text,
                tools=tools,
                execute=execute,
                evidence_texts=evidence_texts,
                user_texts=[*user_texts, user_text],
                max_rounds=max_rounds,
                max_tokens=max_tokens,
                call_timeout_seconds=call_timeout_seconds,
            )
    except TimeoutError:
        result.status, result.error, result.reply = "timeout", "The assistant took too long.", None
    except LLMError as exc:
        result.status, result.error, result.reply = "error", str(exc), None
    return result


async def _loop(
    llm: LLMClient,
    result: LoopResult,
    *,
    system: str,
    history: Sequence[Message],
    user_text: str,
    tools: Sequence[ToolSpec],
    execute: Executor,
    evidence_texts: Sequence[str],
    user_texts: Sequence[str],
    max_rounds: int,
    max_tokens: int,
    call_timeout_seconds: float,
) -> None:
    specs = [*tools, RESPOND]
    allowed = {t.name for t in tools}
    messages: list[Message] = [*history, {"role": "user", "content": wrap_user(user_text)}]
    evidence = list(evidence_texts)
    for _ in range(max_rounds):
        turn = await llm.converse(
            system=system,
            messages=messages,
            tools=specs,
            max_tokens=max_tokens,
            timeout_seconds=call_timeout_seconds,
        )
        _account(result, turn)
        uses = turn.tool_uses
        if not uses:
            # tool_choice "any" should make this impossible; ask once more
            messages.append(
                {
                    "role": "assistant",
                    "content": list(turn.content) or [{"type": "text", "text": turn.text or "…"}],
                }
            )
            messages.append({"role": "user", "content": "Answer by calling the respond tool."})
            continue
        if len(uses) == 1 and uses[0].name == RESPOND_TOOL:
            reply = parse_reply(uses[0].input, result)
            if reply is None:
                result.status, result.error = "no_answer", "The answer had no message."
                return
            _finish(result, reply, evidence, user_texts)
            return
        results: list[dict[str, Any]] = []
        for use in uses:
            if use.name == RESPOND_TOOL:
                outcome = ToolOutcome(
                    data={"error": "Call respond on its own, after reading the other results."},
                    is_error=True,
                )
            elif use.name not in allowed:
                outcome = ToolOutcome(data={"error": f"Unknown tool {use.name}."}, is_error=True)
            else:
                outcome = await _run_tool(execute, use.name, use.input)
                result.tools.append(ToolTrace(name=use.name, ok=not outcome.is_error))
                for pid in outcome.product_ids:
                    if pid not in result.product_ids:
                        result.product_ids.append(pid)
                for sid in outcome.source_ids:
                    if sid not in result.source_ids:
                        result.source_ids.append(sid)
                if outcome.action_id:
                    result.action_ids.append(outcome.action_id)
                evidence.append(json.dumps(outcome.data, ensure_ascii=False, default=str))
            results.append(tool_result(use.id, outcome.data, is_error=outcome.is_error))
        messages.append({"role": "assistant", "content": list(turn.content)})
        messages.append({"role": "user", "content": results})
    result.status, result.error = "no_answer", "The assistant did not finish its answer."


def _finish(
    result: LoopResult, reply: Reply, evidence: list[str], user_texts: Sequence[str]
) -> None:
    result.reply = reply
    if unsafe_instructions(reply.message):
        result.status = "unsafe"
        return
    missing = untraceable_claims(reply.message, build_evidence(evidence, user_texts))
    if missing:
        result.status, result.untraceable = "blocked", missing
        return
    result.status = "ok"
