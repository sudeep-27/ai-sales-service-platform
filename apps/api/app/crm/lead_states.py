"""Lead status rules. `won` is reached only when a quotation for the lead is accepted
(see `lead_service.record_conversion`); everything else moves through `change_status`."""

from __future__ import annotations

from enum import StrEnum

from app.core.errors import ConflictError


class LeadStatus(StrEnum):
    NEW = "new"
    CONTACTED = "contacted"
    QUALIFIED = "qualified"
    SITE_SURVEY = "site_survey"
    QUOTED = "quoted"
    WON = "won"
    LOST = "lost"


S = LeadStatus
OPEN_STATUSES = frozenset({S.NEW, S.CONTACTED, S.QUALIFIED, S.SITE_SURVEY, S.QUOTED})
CLOSED_STATUSES = frozenset({S.WON, S.LOST})

#: Manual moves a salesperson may make. Losing is always possible while open; a lost
#: lead can be reopened. Winning requires an accepted quotation, never a click.
TRANSITIONS: dict[LeadStatus, frozenset[LeadStatus]] = {
    S.NEW: frozenset({S.CONTACTED, S.QUALIFIED, S.LOST}),
    S.CONTACTED: frozenset({S.QUALIFIED, S.SITE_SURVEY, S.QUOTED, S.LOST}),
    S.QUALIFIED: frozenset({S.CONTACTED, S.SITE_SURVEY, S.QUOTED, S.LOST}),
    S.SITE_SURVEY: frozenset({S.QUALIFIED, S.QUOTED, S.LOST}),
    S.QUOTED: frozenset({S.SITE_SURVEY, S.LOST}),
    S.LOST: frozenset({S.CONTACTED}),
    S.WON: frozenset(),
}

LABELS = {
    S.NEW: "New",
    S.CONTACTED: "Contacted",
    S.QUALIFIED: "Qualified",
    S.SITE_SURVEY: "Site survey",
    S.QUOTED: "Quoted",
    S.WON: "Won",
    S.LOST: "Lost",
}


def ensure_transition(current: str, target: LeadStatus) -> None:
    if target is S.WON:
        raise ConflictError(
            "A lead is marked won automatically when one of its quotations is accepted.",
            code="WON_REQUIRES_ORDER",
        )
    if target not in TRANSITIONS[LeadStatus(current)]:
        raise ConflictError(
            f"A lead cannot move from '{LABELS[LeadStatus(current)]}' to '{LABELS[target]}'.",
            code="INVALID_STATE",
        )
