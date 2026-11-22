"""Evaluate the recommender on the labelled synthetic set and compare it with a baseline.

Usage (from apps/api):
    uv run python -m app.scripts.recommender_eval

Needs no database and no AI service. The set is synthetic and written by the developer, so
the numbers are optimistic: use them to catch regressions and compare rankers, not as a
claim about real customers (docs/AI_DESIGN.md §A).
"""

from __future__ import annotations

from app.ai.recommender import evaluation as ev
from app.ai.recommender import rules


def main() -> None:
    dataset = ev.load()
    print(
        f"Dataset {dataset.version}: {len(dataset.scenarios)} scenarios (synthetic), "
        f"engine {rules.ENGINE_VERSION}, rules {rules.RULESET_VERSION}\n"
    )
    for name, ranker in (
        ("Rules engine (weighted scores)", ev.engine_ranker()),
        ("Baseline: same filters, cheapest installed price first", ev.cheapest_eligible),
    ):
        print(ev.evaluate(dataset, ranker, name).as_text())
        print()


if __name__ == "__main__":
    main()
