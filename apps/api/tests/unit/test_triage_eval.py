"""Triage evaluation on the bundled synthetic set: a regression check for the rules.

The examples were written by the developer, so these numbers flatter the keyword rules;
they guard against regressions and must not be quoted as real-world accuracy.
"""

from __future__ import annotations

from app.ai.triage.evaluation import DATASET, evaluate, load
from app.ai.triage.rules import CATEGORIES, classify_by_rules


def test_the_set_covers_every_category() -> None:
    examples = load()
    assert DATASET.name.startswith("triage_synthetic")
    assert {e.category for e in examples} == set(CATEGORIES)
    assert len({e.id for e in examples}) == len(examples)


def test_rules_never_miss_a_safety_complaint() -> None:
    report = evaluate(load(), lambda e: classify_by_rules(e.subject, e.description))
    assert report.critical_recall == 1.0
    safety = next(c for c in report.per_class if c.category == "safety")
    assert safety.precision == 1.0  # no false alarms on this set either


def test_rules_regression_floor() -> None:
    report = evaluate(load(), lambda e: classify_by_rules(e.subject, e.description))
    # measured 0.91 on 2026-11-01 (synthetic, developer-written); fail if it drops much
    assert report.macro_f1 >= 0.85
    assert "macro-F1" in report.as_text("rules")
