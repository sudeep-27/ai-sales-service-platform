"""Transparent, rule-based lead priority score (docs/AI_DESIGN.md §D).

This is a points system with hand-set weights, NOT a trained model, and it is described
as such everywhere it is shown. The same rules exist twice on purpose:

* `score_lead` (Python) returns the score *and the reasons*, for the lead detail page;
* `score_expression` (SQL) lets the database sort and filter whole lists by score.

`tests/integration/test_leads.py` checks the two always agree.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import ColumnElement, Integer, case, func, literal

RULES_VERSION = "lead-score-v1"
HIGH_VALUE_THRESHOLD = Decimal("200000")
RECENT_CONTACT = timedelta(days=7)
IDLE_AFTER = timedelta(days=14)
STALE_AFTER = timedelta(days=60)
EARLY_STATUSES = ("new", "contacted", "qualified")
ADVANCED_STATUSES = ("site_survey", "quoted")
HOT, WARM = 70, 40


@dataclass(frozen=True, slots=True)
class Reason:
    label: str
    points: int


@dataclass(frozen=True, slots=True)
class LeadScore:
    score: int
    band: str
    reasons: list[Reason]


@dataclass(frozen=True, slots=True)
class LeadFacts:
    source: str
    status: str
    estimated_value: Decimal | None
    requirements_complete: bool
    created_at: datetime
    last_activity_at: datetime
    last_contact_at: datetime | None


def band_for(score: int) -> str:
    return "hot" if score >= HOT else "warm" if score >= WARM else "cold"


def score_lead(facts: LeadFacts, now: datetime) -> LeadScore:
    reasons: list[Reason] = []

    def add(condition: bool, label: str, points: int) -> None:
        if condition:
            reasons.append(Reason(label, points))

    add(facts.source == "recommendation", "Came through the recommendation wizard", 20)
    add(facts.source == "referral", "Referred by an existing customer", 15)
    add(
        facts.estimated_value is not None and facts.estimated_value >= HIGH_VALUE_THRESHOLD,
        "High estimated value (≥ ₹2,00,000)",
        15,
    )
    add(facts.requirements_complete, "Requirements captured completely", 10)
    add(facts.status in ADVANCED_STATUSES, "Site survey scheduled or quotation given", 15)
    add(
        facts.last_contact_at is not None and now - facts.last_contact_at <= RECENT_CONTACT,
        "Two-way contact in the last 7 days",
        10,
    )
    idle = now - facts.last_activity_at
    add(idle >= IDLE_AFTER, f"No activity for {idle.days} days", -15)
    age = now - facts.created_at
    add(
        age > STALE_AFTER and facts.status in EARLY_STATUSES,
        f"Open {age.days} days without a quotation",
        -10,
    )
    score = max(0, min(100, sum(r.points for r in reasons)))
    return LeadScore(score=score, band=band_for(score), reasons=reasons)


def score_expression(lead: Any, now: datetime) -> ColumnElement[int]:
    """The same rules as a SQL expression over the `leads` table (`lead` = the ORM class)."""

    def points(condition: ColumnElement[bool], value: int) -> ColumnElement[int]:
        return case((condition, literal(value)), else_=literal(0))

    now_value = literal(now)
    raw = (
        points(lead.source == "recommendation", 20)
        + points(lead.source == "referral", 15)
        + points(func.coalesce(lead.estimated_value, 0) >= HIGH_VALUE_THRESHOLD, 15)
        + points(lead.requirements_complete.is_(True), 10)
        + points(lead.status.in_(ADVANCED_STATUSES), 15)
        + points(func.coalesce(lead.last_contact_at >= now_value - RECENT_CONTACT, False), 10)
        + points(lead.last_activity_at <= now_value - IDLE_AFTER, -15)
        + points((lead.created_at < now_value - STALE_AFTER) & lead.status.in_(EARLY_STATUSES), -10)
    )
    return func.greatest(0, func.least(100, raw)).cast(Integer)
