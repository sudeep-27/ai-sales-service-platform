"""Offline evaluation of the recommender on a labelled set (docs/AI_DESIGN.md §A).

Metrics, per scenario that has at least one relevant product (grade ≥ 2), averaged:

* **Hit@1** - the first recommendation is relevant.
* **Precision@3** - relevant products among the first three shown (standard definition:
  divided by 3, so a scenario with one relevant product can reach at most 0.33).
* **Recall@3** - share of the relevant products that appear in the first three.
* **NDCG@3** - graded: gain 2^grade - 1, discount log2(position + 1), divided by the best
  possible ordering of the labelled products.

And over all scenarios:

* **Hard-limit violations** - products labelled "forbidden" (they break a requirement)
  that appear anywhere in the recommendations. Must be 0.
* **Empty results** - scenarios labelled "nothing fits" answered with no recommendation,
  and scenarios with relevant products answered with nothing (false empties).

The rankers compared share the same eligibility rules; the baseline orders the eligible
products by installed price. Labels are synthetic and written by the developer who wrote
the rules, so the absolute numbers are optimistic; use them to catch regressions and to
compare rankers, not as evidence of real-world accuracy.
"""

from __future__ import annotations

import json
import math
import uuid
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

from app.ai.recommender.config import DEFAULT, Config
from app.ai.recommender.engine import (
    Candidate,
    CctvNeeds,
    Needs,
    PurifierNeeds,
    SolarNeeds,
    recommend,
)

DATASET = Path(__file__).resolve().parents[3] / "evals" / "recommender_synthetic_v1.json"
RELEVANT = 2
K = 3

_NEEDS: dict[str, type[SolarNeeds] | type[CctvNeeds] | type[PurifierNeeds]] = {
    "solar": SolarNeeds,
    "cctv": CctvNeeds,
    "purifier": PurifierNeeds,
}
_MONEY_FIELDS = frozenset({"budget", "monthly_bill", "tariff"})


# ---------------------------------------------------------------- metrics


def precision_at_k(ranked: Sequence[str], relevant: set[str], k: int = K) -> float:
    return sum(1 for sku in ranked[:k] if sku in relevant) / k


def recall_at_k(ranked: Sequence[str], relevant: set[str], k: int = K) -> float:
    if not relevant:
        return 0.0
    return sum(1 for sku in ranked[:k] if sku in relevant) / len(relevant)


def dcg_at_k(grades: Sequence[int], k: int = K) -> float:
    return sum((2.0**g - 1.0) / math.log2(i + 2) for i, g in enumerate(grades[:k]))


def ndcg_at_k(ranked: Sequence[str], labels: Mapping[str, int], k: int = K) -> float:
    ideal = dcg_at_k(sorted(labels.values(), reverse=True), k)
    if ideal == 0:
        return 0.0
    return dcg_at_k([labels.get(sku, 0) for sku in ranked], k) / ideal


# ---------------------------------------------------------------- dataset


@dataclass(frozen=True, slots=True)
class Scenario:
    id: str
    category: str
    note: str
    needs: Needs
    grades: Mapping[str, int]
    forbidden: frozenset[str]
    expect_none: bool = False

    @property
    def relevant(self) -> set[str]:
        return {sku for sku, grade in self.grades.items() if grade >= RELEVANT}


@dataclass(frozen=True, slots=True)
class Dataset:
    version: str
    catalogue: Mapping[str, tuple[Candidate, ...]]
    scenarios: tuple[Scenario, ...]


def _candidate(raw: Mapping[str, Any]) -> Candidate:
    return Candidate(
        product_id=uuid.uuid5(uuid.NAMESPACE_URL, f"eval:{raw['sku']}"),
        sku=raw["sku"],
        name=raw["sku"],
        brand=raw.get("brand"),
        price=Decimal(raw["price"]),
        warranty_months=int(raw["warranty"]),
        specifications=raw["specs"],
        is_stocked=bool(raw["stocked"]),
        available=int(raw["available"]),
        installation_charge=Decimal(raw.get("installation", "0")),
    )


def _needs(category: str, raw: Mapping[str, Any]) -> Needs:
    values: dict[str, Any] = {k: Decimal(v) if k in _MONEY_FIELDS else v for k, v in raw.items()}
    return _NEEDS[category](**values)


def load(path: Path = DATASET) -> Dataset:
    data = json.loads(path.read_text(encoding="utf-8"))
    catalogue: dict[str, list[Candidate]] = {}
    for raw in data["catalogue"]:
        catalogue.setdefault(raw["category"], []).append(_candidate(raw))
    scenarios = tuple(
        Scenario(
            id=raw["id"],
            category=raw["category"],
            note=raw["note"],
            needs=_needs(raw["category"], raw["needs"]),
            grades={sku: int(g) for sku, g in raw["grades"].items()},
            forbidden=frozenset(raw.get("forbidden", [])),
            expect_none=bool(raw.get("expect_none", False)),
        )
        for raw in data["scenarios"]
    )
    return Dataset(
        version=data["version"],
        catalogue={k: tuple(v) for k, v in catalogue.items()},
        scenarios=scenarios,
    )


# ---------------------------------------------------------------- rankers

Ranker = Callable[[Scenario, Sequence[Candidate]], list[str]]


def engine_ranker(config: Config = DEFAULT) -> Ranker:
    def rank(scenario: Scenario, catalogue: Sequence[Candidate]) -> list[str]:
        result = recommend(scenario.category, scenario.needs, catalogue, config)
        return [r.candidate.sku for r in result.recommendations]

    return rank


def cheapest_eligible(scenario: Scenario, catalogue: Sequence[Candidate]) -> list[str]:
    """Baseline: the same hard filters, then simply the lowest installed price first."""
    result = recommend(scenario.category, scenario.needs, catalogue)
    excluded = {e.candidate.sku for e in result.excluded}
    eligible = [c for c in catalogue if c.sku not in excluded]
    eligible.sort(key=lambda c: (c.installed_price, c.sku))
    return [c.sku for c in eligible[:5]]


# ---------------------------------------------------------------- report


@dataclass(frozen=True, slots=True)
class Scores:
    scenarios: int
    hit_at_1: float
    precision_at_3: float
    recall_at_3: float
    ndcg_at_3: float


@dataclass(frozen=True, slots=True)
class Report:
    ranker: str
    overall: Scores
    by_category: Mapping[str, Scores]
    violations: tuple[tuple[str, str], ...]  # (scenario, forbidden sku shown)
    correct_empty: int
    expected_empty: int
    false_empty: tuple[str, ...]
    per_scenario: Mapping[str, list[str]] = field(default_factory=dict)

    def as_text(self) -> str:
        lines = [
            f"{self.ranker}",
            f"{'':<10}{'n':>4}{'Hit@1':>8}{'P@3':>7}{'R@3':>7}{'NDCG@3':>8}",
        ]
        for name, s in [*sorted(self.by_category.items()), ("overall", self.overall)]:
            lines.append(
                f"{name:<10}{s.scenarios:>4}{s.hit_at_1:>8.2f}{s.precision_at_3:>7.2f}"
                f"{s.recall_at_3:>7.2f}{s.ndcg_at_3:>8.2f}"
            )
        lines.append(f"hard-limit violations: {len(self.violations)}")
        lines.append(
            f"'nothing fits' answered correctly: {self.correct_empty}/{self.expected_empty}; "
            f"false empties: {len(self.false_empty)}"
        )
        for scenario, sku in self.violations:
            lines.append(f"  violation: {scenario} recommended {sku}")
        for scenario in self.false_empty:
            lines.append(f"  false empty: {scenario}")
        return "\n".join(lines)


def _scores(rows: Iterable[tuple[Scenario, list[str]]]) -> Scores:
    items = [(s, ranked) for s, ranked in rows if s.relevant]
    n = len(items)
    if n == 0:
        return Scores(0, 0.0, 0.0, 0.0, 0.0)
    return Scores(
        scenarios=n,
        hit_at_1=sum(1 for s, r in items if r[:1] and r[0] in s.relevant) / n,
        precision_at_3=sum(precision_at_k(r, s.relevant) for s, r in items) / n,
        recall_at_3=sum(recall_at_k(r, s.relevant) for s, r in items) / n,
        ndcg_at_3=sum(ndcg_at_k(r, s.grades) for s, r in items) / n,
    )


def evaluate(dataset: Dataset, ranker: Ranker, name: str) -> Report:
    rows = [(s, ranker(s, dataset.catalogue.get(s.category, ()))) for s in dataset.scenarios]
    by_category: dict[str, Scores] = {}
    for category in sorted({s.category for s in dataset.scenarios}):
        by_category[category] = _scores((s, r) for s, r in rows if s.category == category)
    return Report(
        ranker=name,
        overall=_scores(rows),
        by_category=by_category,
        violations=tuple((s.id, sku) for s, ranked in rows for sku in ranked if sku in s.forbidden),
        correct_empty=sum(1 for s, r in rows if s.expect_none and not r),
        expected_empty=sum(1 for s in dataset.scenarios if s.expect_none),
        false_empty=tuple(s.id for s, r in rows if s.relevant and not r),
        per_scenario={s.id: r for s, r in rows},
    )
