"""Regression tests for the Google Gemini LLM adapter."""

import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from app.ai.llm.client import LLMError, ToolSpec
from app.ai.llm.gemini import GeminiClient


def make_client(
    handler: Callable[[httpx.Request], httpx.Response],
) -> GeminiClient:
    return GeminiClient(
        api_key="test-key",
        model="gemini-test",
        transport=httpx.MockTransport(handler),
    )


@pytest.mark.asyncio
async def test_gemini_structured_tool_call() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["x-goog-api-key"] == "test-key"

        body = json.loads(request.content)

        assert body["toolConfig"]["functionCallingConfig"]["mode"] == "ANY"

        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "functionCall": {
                                        "name": "record_triage",
                                        "args": {
                                            "category": "safety",
                                            "urgency": "critical",
                                        },
                                    }
                                }
                            ]
                        }
                    }
                ],
                "usageMetadata": {
                    "promptTokenCount": 100,
                    "candidatesTokenCount": 20,
                },
            },
        )

    client = make_client(handler)

    result = await client.call_tool(
        system="Classify complaints.",
        user="The inverter is producing smoke.",
        tool_name="record_triage",
        tool_description="Classify complaint.",
        schema={"type": "object"},
        max_tokens=400,
        timeout_seconds=10,
    )

    assert result.data["category"] == "safety"
    assert result.data["urgency"] == "critical"
    assert result.input_tokens == 100
    assert result.output_tokens == 20


@pytest.mark.asyncio
async def test_gemini_http_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401)

    client = make_client(handler)

    with pytest.raises(LLMError, match="HTTP 401"):
        await client.call_tool(
            system="Test",
            user="Test",
            tool_name="respond",
            tool_description="Respond",
            schema={"type": "object"},
            max_tokens=100,
            timeout_seconds=10,
        )


@pytest.mark.asyncio
async def test_gemini_empty_candidates() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"candidates": []},
        )

    client = make_client(handler)

    with pytest.raises(LLMError, match="no candidates"):
        await client.call_tool(
            system="Test",
            user="Test",
            tool_name="respond",
            tool_description="Respond",
            schema={"type": "object"},
            max_tokens=100,
            timeout_seconds=10,
        )


@pytest.mark.asyncio
async def test_gemini_multiturn_tool_call() -> None:
    requests: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        requests.append(body)

        if len(requests) == 1:
            parts = [
                {
                    "functionCall": {
                        "id": "call-1",
                        "name": "get_products",
                        "args": {"category": "Solar"},
                    },
                    "thoughtSignature": "test-signature",
                }
            ]
        else:
            contents = body["contents"]

            assert contents[1]["parts"][0]["thoughtSignature"] == "test-signature"

            response = contents[2]["parts"][0]["functionResponse"]

            assert response["name"] == "get_products"
            assert response["id"] == "call-1"
            assert response["response"]["result"]["products"] == ["3 kW Solar Kit"]

            parts = [
                {
                    "functionCall": {
                        "name": "respond",
                        "args": {"message": "We recommend the 3 kW Solar Kit."},
                    }
                }
            ]

        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": parts}}]},
        )

    client = make_client(handler)

    tools = [
        ToolSpec(
            name="get_products",
            description="Retrieve products.",
            schema={"type": "object"},
        ),
        ToolSpec(
            name="respond",
            description="Respond to customer.",
            schema={"type": "object"},
        ),
    ]

    first = await client.converse(
        system="Recommend products.",
        messages=[{"role": "user", "content": "Recommend solar."}],
        tools=tools,
        max_tokens=400,
        timeout_seconds=10,
    )

    assert first.tool_uses[0].name == "get_products"

    second = await client.converse(
        system="Recommend products.",
        messages=[
            {"role": "user", "content": "Recommend solar."},
            {"role": "assistant", "content": first.content},
            {
                "role": "user",
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": first.tool_uses[0].id,
                        "content": json.dumps({"products": ["3 kW Solar Kit"]}),
                    }
                ],
            },
        ],
        tools=tools,
        max_tokens=400,
        timeout_seconds=10,
    )

    assert second.tool_uses[0].name == "respond"
    assert "3 kW Solar Kit" in second.tool_uses[0].input["message"]


@pytest.mark.asyncio
async def test_gemini_retry() -> None:
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1

        if attempts == 1:
            return httpx.Response(429)

        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "functionCall": {
                                        "name": "respond",
                                        "args": {"message": "Success"},
                                    }
                                }
                            ]
                        }
                    }
                ]
            },
        )

    client = make_client(handler)

    result = await client.call_tool(
        system="Test",
        user="Test",
        tool_name="respond",
        tool_description="Respond",
        schema={"type": "object"},
        max_tokens=100,
        timeout_seconds=10,
    )

    assert attempts == 2
    assert result.data["message"] == "Success"
