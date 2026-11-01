"""Ticket statuses, transitions, priorities and service levels. Pure rules, unit-tested."""

from __future__ import annotations

from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any, Literal

from app.core.errors import ConflictError


class TicketStatus(StrEnum):
    OPEN = "open"
    ASSIGNED = "assigned"
    IN_PROGRESS = "in_progress"
    ON_HOLD = "on_hold"
    RESOLVED = "resolved"
    CLOSED = "closed"


T = TicketStatus
TICKET_TRANSITIONS: dict[TicketStatus, frozenset[TicketStatus]] = {
    # closing an open or assigned ticket = withdrawn / duplicate (needs a note)
    T.OPEN: frozenset({T.ASSIGNED, T.CLOSED}),
    T.ASSIGNED: frozenset({T.IN_PROGRESS, T.CLOSED}),
    T.IN_PROGRESS: frozenset({T.ON_HOLD, T.RESOLVED}),
    T.ON_HOLD: frozenset({T.IN_PROGRESS}),
    # reopening goes back to the assigned technician
    T.RESOLVED: frozenset({T.CLOSED, T.ASSIGNED}),
    T.CLOSED: frozenset(),
}

#: Tickets someone still has to act on.
OPEN_TICKET_STATUSES = frozenset({T.OPEN, T.ASSIGNED, T.IN_PROGRESS, T.ON_HOLD})


def ensure_ticket_transition(current: str, target: TicketStatus) -> None:
    if target not in TICKET_TRANSITIONS.get(TicketStatus(current), frozenset()):
        raise ConflictError(
            f"A ticket cannot move from '{current}' to '{target.value}'.", code="INVALID_STATE"
        )


Category = Literal[
    "not_working",
    "safety",
    "leak",
    "performance",
    "noise",
    "damage",
    "installation_issue",
    "maintenance_request",
    "other",
]
Priority = Literal["p1", "p2", "p3", "p4"]

#: Priority a ticket starts with when the customer raises it (staff may change it).
DEFAULT_PRIORITY: dict[str, Priority] = {
    "safety": "p1",  # sparks, burning smell, exposed wiring
    "not_working": "p2",
    "leak": "p2",
    "damage": "p2",
    "performance": "p3",
    "noise": "p3",
    "installation_issue": "p3",
    "other": "p3",
    "maintenance_request": "p4",
}

#: Hours to resolve, by priority. Organisations can override with settings["sla_hours"].
DEFAULT_SLA_HOURS: dict[str, int] = {"p1": 4, "p2": 24, "p3": 72, "p4": 168}
MAX_SLA_HOURS = 24 * 60


def sla_hours(priority: str, settings: dict[str, Any] | None) -> int:
    """The organisation's target for this priority, falling back to the defaults when the
    setting is missing or not a sensible whole number of hours."""
    custom = (settings or {}).get("sla_hours")
    if isinstance(custom, dict):
        value = custom.get(priority)
        if isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= MAX_SLA_HOURS:
            return value
    return DEFAULT_SLA_HOURS[priority]


def sla_due(created_at: datetime, priority: str, settings: dict[str, Any] | None) -> datetime:
    return created_at + timedelta(hours=sla_hours(priority, settings))


SlaState = Literal["on_track", "due_soon", "breached", "met", "missed"]
DUE_SOON = timedelta(hours=4)


def sla_state(
    status: str,
    due: datetime,
    *,
    resolved_at: datetime | None,
    closed_at: datetime | None,
    now: datetime,
) -> SlaState:
    """Service level against the time to resolution. Finished tickets are judged by when
    they were resolved (or closed), open ones by the time left now."""
    if status in (T.RESOLVED.value, T.CLOSED.value):
        done = resolved_at or closed_at or now
        return "met" if done <= due else "missed"
    if now > due:
        return "breached"
    if due - now <= DUE_SOON:
        return "due_soon"
    return "on_track"
