"""Evaluate the assistant's deterministic guards (grounding, safety) on the labelled set.

Usage (from apps/api):
    uv run python -m app.scripts.assistant_eval

Needs no database and no AI service. The set is synthetic and includes known misses.
"""

from __future__ import annotations

from app.ai.assistant import evaluation


def main() -> None:
    print(evaluation.evaluate(evaluation.load()).as_text())


if __name__ == "__main__":
    main()
