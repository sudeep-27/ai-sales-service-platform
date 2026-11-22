"""Triage building blocks without a database: redaction, the safety rule, the keyword
classifier, validating model answers and the provider adapter (with a mock transport)."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from app.ai.llm.client import AnthropicClient, FakeLLM, LLMError, build_client
from app.ai.llm.redact import redact
from app.ai.triage.llm import (
    SCHEMA,
    TOOL_NAME,
    InvalidAnswerError,
    build_prompt,
    classify_with_llm,
    parse_answer,
)
from app.ai.triage.rules import (
    CATEGORIES,
    URGENCY_PRIORITY,
    apply_safety_rule,
    classify_by_rules,
    extract_summary,
    safety_terms,
)
from tests.conftest import make_settings

GOOD: dict[str, Any] = {
    "category": "leak",
    "urgency": "high",
    "summary": "Water drips from the purifier base.",
    "confidence": 0.9,
    "key_symptoms": ["dripping"],
}


class TestRedaction:
    def test_contact_details_and_names_are_removed(self) -> None:
        text = (
            "Call Ravi Gowda on +91 98450 12345 or ravi.g@mail.com; meter 123456789. "
            "Since 2026-10-31, error E02. ravi says thanks"
        )
        out = redact(text, ["Ravi Gowda"])
        assert "98450" not in out
        assert "ravi.g@mail.com" not in out
        assert "123456789" not in out
        assert "Ravi" not in out
        assert "ravi" not in out
        # dates and short codes stay: they matter for the diagnosis
        assert "2026-10-31" in out
        assert "E02" in out


class TestSafetyRule:
    @pytest.mark.parametrize(
        "text",
        [
            "Sparks from the inverter",
            "there is smoke coming out",
            "a burning smell near the battery",
            "smells of burnt plastic",
            "my son got an electric shock from the frame",
            "we are getting current from the purifier tap",
            "the cable is melting",
            "short circuit in the DB",
            "exposed wires on the roof",
            "water is leaking onto the inverter",
            "it caught fire",
        ],
    )
    def test_hazards_are_found(self, text: str) -> None:
        assert safety_terms(text)

    @pytest.mark.parametrize(
        "text",
        ["Inverter shows E02", "Purifier water tastes salty", "Camera 3 offline since Monday"],
    )
    def test_ordinary_complaints_are_not_hazards(self, text: str) -> None:
        assert safety_terms(text) == ()

    def test_the_rule_overrides_any_suggestion(self) -> None:
        mild = parse_answer({**GOOD, "category": "noise", "urgency": "low"})
        result = apply_safety_rule(mild, "Buzzing noise and smoke from the inverter")
        assert (result.category, result.urgency, result.suggested_priority) == (
            "safety",
            "critical",
            "p1",
        )
        assert result.source == "llm"
        assert result.needs_review is False


class TestKeywordClassifier:
    @pytest.mark.parametrize(
        ("subject", "description", "category"),
        [
            (
                "Inverter not working",
                "Display shows E02 and no power since morning.",
                "not_working",
            ),
            ("Purifier leaking", "Water is dripping from the bottom onto the floor.", "leak"),
            (
                "Low generation",
                "Units generated dropped by half; generation dropped a lot.",
                "performance",
            ),
            ("Loud noise", "The inverter makes a buzzing noise all night.", "noise"),
            ("Panel cracked", "After the storm one panel is cracked.", "damage"),
            (
                "Loose mounting",
                "The panel mounting is loose after the installer left.",
                "installation_issue",
            ),
            ("Filter change", "Filter change is due, please send someone.", "maintenance_request"),
            ("Question", "Please call me back about my account.", "other"),
        ],
    )
    def test_categories(self, subject: str, description: str, category: str) -> None:
        result = classify_by_rules(subject, description)
        assert result.category == category
        assert result.source == "rules"
        assert result.suggested_priority == URGENCY_PRIORITY[result.urgency]

    def test_unclear_complaints_are_flagged_for_review(self) -> None:
        assert classify_by_rules("Question", "Please call me back.").needs_review is True
        assert classify_by_rules("Leak", "Leaking and dripping water.").needs_review is False

    def test_summary_is_an_extract_of_at_most_40_words(self) -> None:
        long = " ".join(["word"] * 80)
        summary = extract_summary("Subject here", f"{long}. Second sentence.")
        assert summary.startswith("Subject here. word")
        assert len(summary.split()) <= 41
        assert summary.endswith("…")


class TestModelAnswers:
    def test_valid_answer(self) -> None:
        suggestion = parse_answer(GOOD)
        assert (suggestion.category, suggestion.suggested_priority, suggestion.source) == (
            "leak",
            "p2",
            "llm",
        )

    @pytest.mark.parametrize(
        "change",
        [
            {"category": "explosion"},
            {"urgency": "whenever"},
            {"summary": "  "},
            {"confidence": 1.5},
            {"confidence": True},
            {"key_symptoms": "dripping"},
        ],
    )
    def test_answers_outside_the_labels_are_rejected(self, change: dict[str, Any]) -> None:
        with pytest.raises(InvalidAnswerError):
            parse_answer({**GOOD, **change})

    def test_schema_allows_only_the_ticket_categories(self) -> None:
        assert SCHEMA["properties"]["category"]["enum"] == list(CATEGORIES)

    def test_prompt_wraps_redacted_text_as_data(self) -> None:
        prompt = build_prompt("Leak", "Call Meera on 9845012345", "RO purifier", ["Meera Joshi"])
        assert prompt.startswith("<complaint>")
        assert "9845012345" not in prompt
        assert "Meera" not in prompt
        assert "Product: RO purifier" in prompt

    async def test_classify_with_a_fake_model(self) -> None:
        fake = FakeLLM(answers=[GOOD])
        suggestion, call, prompt = await classify_with_llm(
            fake,
            subject="Leak",
            description="Water drips from the base.",
            product=None,
            customer_names=[],
            timeout_seconds=5,
        )
        assert suggestion.category == "leak"
        assert call.model == "fake-model"
        assert fake.prompts == [prompt]


class TestAnthropicAdapter:
    def _client(self, handler: Any) -> AnthropicClient:
        return AnthropicClient(
            api_key="test-key", model="claude-haiku-5-5", transport=httpx.MockTransport(handler)
        )

    async def test_forces_one_tool_call_and_reads_it(self) -> None:
        seen: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            return httpx.Response(
                200,
                json={
                    "model": "claude-haiku-5-5",
                    "content": [{"type": "tool_use", "id": "t1", "name": TOOL_NAME, "input": GOOD}],
                    "usage": {"input_tokens": 120, "output_tokens": 35},
                },
            )

        call = await self._client(handler).call_tool(
            system="s",
            user="u",
            tool_name=TOOL_NAME,
            tool_description="d",
            schema=SCHEMA,
            max_tokens=100,
            timeout_seconds=5,
        )
        assert call.data == GOOD
        assert (call.input_tokens, call.output_tokens) == (120, 35)
        body = json.loads(seen[0].content)
        assert body["tool_choice"] == {"type": "tool", "name": TOOL_NAME}
        assert body["temperature"] == 0
        assert seen[0].headers["x-api-key"] == "test-key"
        assert seen[0].headers["anthropic-version"] == "2023-06-01"

    async def test_errors_become_llm_errors(self) -> None:
        calls = 0

        def server_error(request: httpx.Request) -> httpx.Response:
            nonlocal calls
            calls += 1
            return httpx.Response(529, json={"error": "overloaded"})

        with pytest.raises(LLMError, match="HTTP 529"):
            await self._client(server_error).call_tool(
                system="s",
                user="u",
                tool_name=TOOL_NAME,
                tool_description="d",
                schema=SCHEMA,
                max_tokens=100,
                timeout_seconds=5,
            )
        assert calls == 2  # one retry

        def no_tool(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"content": [{"type": "text", "text": "hi"}]})

        with pytest.raises(LLMError, match="without the expected"):
            await self._client(no_tool).call_tool(
                system="s",
                user="u",
                tool_name=TOOL_NAME,
                tool_description="d",
                schema=SCHEMA,
                max_tokens=100,
                timeout_seconds=5,
            )

    def test_no_provider_without_a_key(self) -> None:
        assert build_client(make_settings()) is None
        assert build_client(make_settings(llm_provider="none", anthropic_api_key="x")) is None
        client = build_client(make_settings(llm_provider="anthropic", anthropic_api_key="k"))
        assert isinstance(client, AnthropicClient)
        assert client.url == "https://api.anthropic.com/v1/messages"

    def test_provider_host_is_configurable(self) -> None:
        client = build_client(
            make_settings(
                llm_provider="anthropic",
                anthropic_api_key="k",
                anthropic_base_url="http://127.0.0.1:9/",
            )
        )
        assert isinstance(client, AnthropicClient)
        assert client.url == "http://127.0.0.1:9/v1/messages"
