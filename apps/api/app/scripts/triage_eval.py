"""Evaluate ticket triage on the labelled set (docs/AI_DESIGN.md §C).

Usage (from apps/api):
    uv run python -m app.scripts.triage_eval          # rule-based classifier only
    uv run python -m app.scripts.triage_eval --llm    # also the configured AI provider

The set is synthetic (written by the developer): treat the numbers as a regression check,
not as accuracy on real complaints. With --llm, each example is one paid API call; nothing
is written to the database.
"""

from __future__ import annotations

import asyncio
import sys

from app.ai.llm.client import LLMError, build_client
from app.ai.triage.evaluation import Example, evaluate, load
from app.ai.triage.llm import classify_with_llm
from app.ai.triage.rules import Suggestion, classify_by_rules
from app.core.config import get_settings


def _rules(example: Example) -> Suggestion:
    return classify_by_rules(example.subject, example.description)


async def _llm_suggestions(examples: list[Example]) -> dict[str, Suggestion]:
    settings = get_settings()
    client = build_client(settings)
    if client is None:
        sys.exit(
            "No AI provider configured (set LLM_PROVIDER and GEMINI_API_KEY or ANTHROPIC_API_KEY)."
        )
    out: dict[str, Suggestion] = {}
    for example in examples:
        try:
            suggestion, _, _ = await classify_with_llm(
                client,
                subject=example.subject,
                description=example.description,
                product=example.product,
                customer_names=[],
                timeout_seconds=settings.llm_timeout_seconds,
            )
        except LLMError as exc:
            print(f"{example.id}: no usable answer ({exc}); counted as the rules' answer")
            suggestion = _rules(example)
        out[example.id] = suggestion
    return out


def main() -> None:
    examples = load()
    print(evaluate(examples, _rules).as_text("Rule-based classifier + safety rule"))
    if "--llm" in sys.argv:
        answers = asyncio.run(_llm_suggestions(examples))
        print()
        print(evaluate(examples, lambda e: answers[e.id]).as_text("AI model + safety rule"))


if __name__ == "__main__":
    main()
