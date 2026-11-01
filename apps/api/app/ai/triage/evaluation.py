"""Measuring triage quality on a labelled set (docs/AI_DESIGN.md §C, Evaluation).

Metrics: accuracy, per-category precision/recall/F1, macro-F1, and **critical recall**
(share of real safety complaints flagged critical — missing a hazard is the worst error).
The bundled set (`evals/triage_synthetic_v1.jsonl`) is synthetic and was written by the
developer, so results on it are optimistic for the keyword rules; report them as such.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

from app.ai.triage.rules import CATEGORIES, Suggestion

DATASET = Path(__file__).resolve().parents[3] / "evals" / "triage_synthetic_v1.jsonl"


@dataclass(frozen=True, slots=True)
class Example:
    id: str
    product: str
    subject: str
    description: str
    category: str


@dataclass(frozen=True, slots=True)
class ClassScore:
    category: str
    precision: float
    recall: float
    f1: float
    support: int


@dataclass(frozen=True, slots=True)
class Report:
    examples: int
    accuracy: float
    macro_f1: float
    critical_recall: float
    per_class: tuple[ClassScore, ...]
    mistakes: tuple[tuple[str, str, str], ...]  # (id, expected, predicted)

    def as_text(self, title: str) -> str:
        lines = [
            title,
            f"examples: {self.examples} (synthetic)",
            f"accuracy: {self.accuracy:.2f}",
            f"macro-F1: {self.macro_f1:.2f}",
            f"critical recall (safety): {self.critical_recall:.2f}",
            "",
            f"{'category':<22}{'precision':>10}{'recall':>8}{'F1':>6}{'n':>4}",
        ]
        lines += [
            f"{c.category:<22}{c.precision:>10.2f}{c.recall:>8.2f}{c.f1:>6.2f}{c.support:>4}"
            for c in self.per_class
        ]
        if self.mistakes:
            lines += ["", "mistakes (id: expected → predicted):"]
            lines += [f"  {i}: {e} → {p}" for i, e, p in self.mistakes]
        return "\n".join(lines)


def load(path: Path = DATASET) -> list[Example]:
    with path.open(encoding="utf-8") as handle:
        return [Example(**json.loads(line)) for line in handle if line.strip()]


def evaluate(examples: Iterable[Example], classify: Callable[[Example], Suggestion]) -> Report:
    pairs: list[tuple[Example, Suggestion]] = [(e, classify(e)) for e in examples]
    per_class: list[ClassScore] = []
    for category in CATEGORIES:
        tp = sum(1 for e, s in pairs if e.category == category and s.category == category)
        fp = sum(1 for e, s in pairs if e.category != category and s.category == category)
        fn = sum(1 for e, s in pairs if e.category == category and s.category != category)
        support = tp + fn
        if support == 0 and fp == 0:
            continue
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / support if support else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        per_class.append(ClassScore(category, precision, recall, f1, support))
    scored = [c for c in per_class if c.support > 0]
    safety = [s for e, s in pairs if e.category == "safety"]
    return Report(
        examples=len(pairs),
        accuracy=sum(1 for e, s in pairs if e.category == s.category) / len(pairs),
        macro_f1=sum(c.f1 for c in scored) / len(scored),
        critical_recall=(
            sum(1 for s in safety if s.urgency == "critical") / len(safety) if safety else 1.0
        ),
        per_class=tuple(per_class),
        mistakes=tuple(
            (e.id, e.category, s.category) for e, s in pairs if e.category != s.category
        ),
    )
