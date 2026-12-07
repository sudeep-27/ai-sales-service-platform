"""Google Gemini adapter for Voltline's existing LLM interface."""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import httpx

from app.ai.llm.client import (
    ChatTurn,
    LLMError,
    Message,
    ToolCall,
    ToolSpec,
    ToolUse,
)

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class GeminiClient:
    """Gemini REST API adapter with structured function calling."""

    api_key: str
    model: str
    provider: str = "gemini"
    base_url: str = "https://generativelanguage.googleapis.com"
    transport: httpx.AsyncBaseTransport | None = None

    @property
    def url(self) -> str:
        model = self.model.removeprefix("models/")
        return f"{self.base_url.rstrip('/')}/v1beta/models/{model}:generateContent"

    def _convert_messages(
        self,
        messages: Sequence[Message],
    ) -> list[dict[str, Any]]:
        """Convert Voltline messages into Gemini content."""

        contents: list[dict[str, Any]] = []
        calls: dict[str, dict[str, Any]] = {}

        for message in messages:
            role = "model" if message["role"] == "assistant" else "user"

            content = message["content"]
            parts: list[dict[str, Any]] = []

            if isinstance(content, str):
                parts.append({"text": content})

            elif isinstance(content, (list, tuple)):
                for block in content:
                    block_type = block.get("type")

                    if block_type == "gemini_part":
                        part = dict(block["part"])
                        parts.append(part)

                        if "functionCall" in part:
                            calls[block["id"]] = part["functionCall"]

                    elif block_type == "text":
                        parts.append({"text": block["text"]})

                    elif block_type == "tool_use":
                        call = {
                            "name": block["name"],
                            "args": block["input"],
                        }

                        calls[block["id"]] = call
                        parts.append({"functionCall": call})

                    elif block_type == "tool_result":
                        matched_call = calls.get(block["tool_use_id"])

                        if matched_call is None:
                            raise LLMError("Gemini tool result has no matching call.")

                        raw = block.get("content", "{}")

                        try:
                            data = json.loads(raw) if isinstance(raw, str) else raw
                        except ValueError:
                            data = {"result": raw}

                        if not isinstance(data, dict):
                            data = {"result": data}

                        response = {
                            "name": matched_call["name"],
                            "response": {
                                "result": data,
                                "is_error": bool(block.get("is_error", False)),
                            },
                        }

                        if matched_call.get("id"):
                            response["id"] = matched_call["id"]

                        parts.append({"functionResponse": response})

            if parts:
                contents.append(
                    {
                        "role": role,
                        "parts": parts,
                    }
                )

        return contents

    async def _post(
        self,
        body: Mapping[str, Any],
        timeout_seconds: float,
    ) -> Mapping[str, Any]:

        headers = {
            "x-goog-api-key": self.api_key,
            "content-type": "application/json",
        }

        last_error = "no attempt"

        async with httpx.AsyncClient(
            timeout=timeout_seconds,
            transport=self.transport,
        ) as http:
            for attempt in range(2):
                try:
                    response = await http.post(
                        self.url,
                        json=body,
                        headers=headers,
                    )

                except httpx.HTTPError as exc:
                    last_error = type(exc).__name__

                    logger.warning(
                        "Gemini connection error: %s",
                        last_error,
                    )

                else:
                    if response.status_code == 200:
                        try:
                            payload = response.json()
                        except ValueError:
                            raise LLMError("Gemini returned invalid JSON.") from None

                        if not isinstance(payload, Mapping):
                            raise LLMError("Gemini returned an unexpected response.")

                        return payload

                    last_error = f"HTTP {response.status_code}"

                    # Temporary production diagnostic logging.
                    # Never log request bodies, headers or API keys.
                    try:
                        error_payload = response.json()

                        if isinstance(error_payload, dict):
                            error = error_payload.get("error", {})

                            if isinstance(error, dict):
                                details = str(error.get("message", "No error message"))
                                error_status = str(error.get("status", "UNKNOWN"))
                            else:
                                details = "Unexpected error format"
                                error_status = "UNKNOWN"
                        else:
                            details = "Unexpected response format"
                            error_status = "UNKNOWN"

                        if self.api_key:
                            details = details.replace(self.api_key, "[REDACTED]")
                            error_status = error_status.replace(self.api_key, "[REDACTED]")

                        logger.warning(
                            "Gemini API error: HTTP %s | Status: %s | Message: %s",
                            response.status_code,
                            error_status[:100],
                            details[:1000],
                        )

                    except (ValueError, TypeError, AttributeError):
                        logger.warning(
                            "Gemini API error: HTTP %s | Unable to parse error response",
                            response.status_code,
                        )

                    if response.status_code < 500 and response.status_code != 429:
                        break

                if attempt == 0:
                    await asyncio.sleep(0.3)

        raise LLMError(f"The Gemini provider did not answer ({last_error}).")

    def _parse_turn(
        self,
        payload: Mapping[str, Any],
        started: float,
    ) -> ChatTurn:

        candidates = payload.get("candidates") or []

        if not candidates:
            raise LLMError("Gemini returned no candidates.")

        candidate = candidates[0]
        parts = candidate.get("content", {}).get("parts", [])

        texts: list[str] = []
        uses: list[ToolUse] = []
        content: list[dict[str, Any]] = []

        for part in parts:
            if not isinstance(part, dict):
                continue

            block: dict[str, Any] = {
                "type": "gemini_part",
                "part": part,
            }

            call = part.get("functionCall")

            if isinstance(call, dict):
                name = call.get("name")
                args = call.get("args", {})

                if not isinstance(name, str):
                    raise LLMError("Invalid Gemini function name.")

                if not isinstance(args, dict):
                    raise LLMError("Invalid Gemini function arguments.")

                call_id = call.get("id") or f"gemini_{uuid.uuid4().hex}"

                uses.append(
                    ToolUse(
                        id=call_id,
                        name=name,
                        input=args,
                    )
                )

                block["id"] = call_id

            elif isinstance(part.get("text"), str) and not part.get("thought", False):
                texts.append(part["text"])

            content.append(block)

        usage = payload.get("usageMetadata") or {}

        return ChatTurn(
            text="\n".join(texts).strip(),
            tool_uses=tuple(uses),
            content=tuple(content),
            model=str(payload.get("modelVersion") or self.model),
            input_tokens=int(usage.get("promptTokenCount") or 0),
            output_tokens=(
                int(usage.get("candidatesTokenCount") or 0)
                + int(usage.get("thoughtsTokenCount") or 0)
            ),
            latency_ms=round((time.perf_counter() - started) * 1000),
        )

    async def converse(
        self,
        *,
        system: str,
        messages: Sequence[Message],
        tools: Sequence[ToolSpec],
        max_tokens: int,
        timeout_seconds: float,
    ) -> ChatTurn:

        declarations = [
            {
                "name": tool.name,
                "description": tool.description,
                "parametersJsonSchema": dict(tool.schema),
            }
            for tool in tools
        ]

        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": self._convert_messages(messages),
            "tools": [{"functionDeclarations": declarations}],
            "toolConfig": {
                "functionCallingConfig": {
                    "mode": "ANY",
                    "allowedFunctionNames": [tool.name for tool in tools],
                }
            },
            "generationConfig": {
                "maxOutputTokens": max_tokens,
            },
        }

        started = time.perf_counter()

        payload = await self._post(
            body,
            timeout_seconds,
        )

        return self._parse_turn(payload, started)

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

        turn = await self.converse(
            system=system,
            messages=[{"role": "user", "content": user}],
            tools=[
                ToolSpec(
                    name=tool_name,
                    description=tool_description,
                    schema=schema,
                )
            ],
            max_tokens=max_tokens,
            timeout_seconds=timeout_seconds,
        )

        if len(turn.tool_uses) == 1 and turn.tool_uses[0].name == tool_name:
            return ToolCall(
                data=turn.tool_uses[0].input,
                model=turn.model,
                input_tokens=turn.input_tokens,
                output_tokens=turn.output_tokens,
                latency_ms=turn.latency_ms,
            )

        raise LLMError("Gemini answered without the expected structured result.")
