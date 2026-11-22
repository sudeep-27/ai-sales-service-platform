"""The recommender's offline evaluation: metric definitions on hand-checked examples, and the
labelled synthetic set as a regression guard (docs/AI_DESIGN.md §A, Evaluation)."""

from __future__ import annotations

import math

import pytest

from app.ai.recommender import evaluation as ev


class TestMetrics:
    def test_precision_and_recall_at_k(self) -> None:
        ranked = ["A", "B", "C", "D"]
        assert ev.precision_at_k(ranked, {"A", "C", "X"}, 3) == pytest.approx(2 / 3)
        assert ev.recall_at_k(ranked, {"A", "C", "X"}, 3) == pytest.approx(2 / 3)
        assert ev.precision_at_k([], {"A"}, 3) == 0.0
        assert ev.recall_at_k(ranked, set(), 3) == 0.0

    def test_ndcg_rewards_putting_the_best_first(self) -> None:
        labels = {"A": 3, "B": 2, "C": 1}
        assert ev.ndcg_at_k(["A", "B", "C"], labels) == pytest.approx(1.0)
        swapped = ev.ndcg_at_k(["B", "A", "C"], labels)
        ideal = 7 + 3 / math.log2(3) + 1 / 2
        assert swapped == pytest.approx((3 + 7 / math.log2(3) + 1 / 2) / ideal)
        assert swapped < 1.0
        assert ev.ndcg_at_k(["X", "Y"], labels) == 0.0
        assert ev.ndcg_at_k(["A"], {}) == 0.0


@pytest.fixture(scope="module")
def dataset() -> ev.Dataset:
    return ev.load()


class TestLabelledSet:
    def test_the_set_is_complete(self, dataset: ev.Dataset) -> None:
        assert {s.category for s in dataset.scenarios} == {"solar", "cctv", "purifier"}
        assert len(dataset.scenarios) >= 30
        skus = {c.sku for products in dataset.catalogue.values() for c in products}
        for scenario in dataset.scenarios:
            assert set(scenario.grades) <= skus, scenario.id
            assert scenario.forbidden <= skus, scenario.id
            assert not set(scenario.grades) & scenario.forbidden, scenario.id
            assert scenario.expect_none == (not scenario.relevant), scenario.id

    def test_the_engine_never_breaks_a_hard_limit(self, dataset: ev.Dataset) -> None:
        report = ev.evaluate(dataset, ev.engine_ranker(), "engine")
        assert report.violations == ()
        assert report.correct_empty == report.expected_empty
        assert report.false_empty == ()

    def test_the_engine_beats_the_cheapest_first_baseline(self, dataset: ev.Dataset) -> None:
        engine = ev.evaluate(dataset, ev.engine_ranker(), "engine").overall
        baseline = ev.evaluate(dataset, ev.cheapest_eligible, "baseline").overall
        assert engine.ndcg_at_3 > baseline.ndcg_at_3
        assert engine.hit_at_1 > baseline.hit_at_1
        # regression floors, well below today's synthetic numbers (see docs/AI_DESIGN.md)
        assert engine.ndcg_at_3 >= 0.90
        assert engine.hit_at_1 >= 0.90
