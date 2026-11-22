"""Retrieval metrics on hand-made results (no database)."""

from __future__ import annotations

from app.knowledge.evaluation import Case, CaseResult, load, score


def case(
    case_id: str, expected: tuple[str, ...], role: str = "customer", forbidden: tuple[str, ...] = ()
) -> Case:
    return Case(case_id, role, "q", None, expected, forbidden)


def test_metrics() -> None:
    results = [
        CaseResult(case("a", ("doc#A",)), (("doc#A", "customer"), ("doc#B", "customer"))),
        CaseResult(case("b", ("doc#A",)), (("doc#B", "customer"), ("doc#A", "customer"))),
        CaseResult(case("c", ("doc#A",)), (("doc#B", "customer"),)),
        CaseResult(case("l", (), forbidden=("technician",)), (("doc#T", "technician"),)),
    ]
    report = score("v", results)
    assert report.cases == 3
    assert report.hit_at_1 == 1 / 3
    assert report.recall_at_3 == 2 / 3
    assert report.mrr == (1 + 0.5) / 3
    assert report.misses == ["c"]
    assert report.leaks == 1  # a customer must never get a technician passage


def test_the_dataset_loads() -> None:
    version, cases = load()
    assert version == "knowledge-retrieval-v1"
    assert len({c.id for c in cases}) == len(cases)
    assert {c.role for c in cases} <= {"customer", "sales_executive", "technician"}
    assert any(not c.expected and c.forbidden for c in cases)  # leakage probes
