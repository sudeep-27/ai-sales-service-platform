"""Retrieval evaluation for the knowledge base (evals/knowledge_retrieval_v1.json).

For each labelled question the search runs with the audiences of the question's role;
we report Hit@1 (the first passage is an expected one), Recall@3 (an expected passage is
in the top three), MRR over the top five, and leaks (a passage the role must not read).
Questions and documents are written by the same developer, so the numbers are optimistic;
some paraphrased questions are included on purpose to show where lexical search fails.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from app.identity.permissions import RoleName
from app.knowledge.service import ROLE_AUDIENCES, search_in_tx

DATASET = Path(__file__).resolve().parents[2] / "evals" / "knowledge_retrieval_v1.json"
TOP_K = 5


@dataclass(frozen=True, slots=True)
class Case:
    id: str
    role: str
    question: str
    category: str | None
    expected: tuple[str, ...]
    forbidden: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class CaseResult:
    case: Case
    #: (document slug#section, audience), best first.
    ranked: tuple[tuple[str, str], ...]

    @property
    def rank(self) -> int | None:
        for position, (key, _) in enumerate(self.ranked, start=1):
            if key in self.case.expected:
                return position
        return None

    @property
    def leaks(self) -> list[str]:
        allowed = ROLE_AUDIENCES[RoleName(self.case.role)]
        return [
            key
            for key, audience in self.ranked
            if audience in self.case.forbidden or audience not in allowed
        ]


@dataclass(slots=True)
class Report:
    version: str
    cases: int = 0
    hit_at_1: float = 0.0
    recall_at_3: float = 0.0
    mrr: float = 0.0
    leaks: int = 0
    misses: list[str] = field(default_factory=list)

    def as_text(self) -> str:
        return "\n".join(
            [
                f"Knowledge retrieval on {self.version} (synthetic, developer-written)",
                f"Questions with an expected passage: {self.cases}",
                f"Hit@1 {self.hit_at_1:.2f}  Recall@3 {self.recall_at_3:.2f}  "
                f"MRR@{TOP_K} {self.mrr:.2f}  Leaks {self.leaks}",
                f"Not in the top 3: {', '.join(self.misses) or '-'}",
            ]
        )


def load(path: Path = DATASET) -> tuple[str, list[Case]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    cases = [
        Case(
            id=str(c["id"]),
            role=str(c["role"]),
            question=str(c["question"]),
            category=c.get("category"),
            expected=tuple(c.get("expected", [])),
            forbidden=tuple(c.get("forbidden_audiences", [])),
        )
        for c in data["cases"]
    ]
    return str(data["version"]), cases


def score(version: str, results: list[CaseResult]) -> Report:
    report = Report(version=version)
    graded = [r for r in results if r.case.expected]
    report.cases = len(graded)
    report.leaks = sum(len(r.leaks) for r in results)
    if not graded:
        return report
    ranks = [r.rank for r in graded]
    report.hit_at_1 = sum(1 for k in ranks if k == 1) / len(graded)
    report.recall_at_3 = sum(1 for k in ranks if k is not None and k <= 3) / len(graded)
    report.mrr = sum(1 / k for k in ranks if k is not None) / len(graded)
    report.misses = [r.case.id for r in graded if r.rank is None or r.rank > 3]
    return report


async def run(
    session: AsyncSession, organization_id: uuid.UUID, cases: list[Case]
) -> list[CaseResult]:
    results: list[CaseResult] = []
    async with session.begin():
        for case in cases:
            hits = await search_in_tx(
                session,
                organization_id,
                case.question,
                ROLE_AUDIENCES[RoleName(case.role)],
                category=case.category,
                limit=TOP_K,
            )
            ranked = tuple((f"{h.slug}#{h.heading.split(' > ')[-1]}", h.audience) for h in hits)
            results.append(CaseResult(case=case, ranked=ranked))
    return results
