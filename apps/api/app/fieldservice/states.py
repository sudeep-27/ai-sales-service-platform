"""Visit statuses, allowed transitions and the pure rules of installation work
(time windows, serial numbers, warranty and maintenance dates). Unit-tested without a
database."""

from __future__ import annotations

import calendar
import re
from datetime import date, datetime, timedelta
from enum import StrEnum
from typing import Literal

from app.core.errors import BusinessRuleError, ConflictError


class VisitStatus(StrEnum):
    SCHEDULED = "scheduled"
    EN_ROUTE = "en_route"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    NEEDS_REVISIT = "needs_revisit"
    CANCELLED = "cancelled"


class VisitType(StrEnum):
    INSTALLATION = "installation"
    MAINTENANCE = "maintenance"
    SERVICE = "service"
    SITE_SURVEY = "site_survey"


V = VisitStatus
VISIT_TRANSITIONS: dict[VisitStatus, frozenset[VisitStatus]] = {
    V.SCHEDULED: frozenset({V.EN_ROUTE, V.IN_PROGRESS, V.CANCELLED}),
    V.EN_ROUTE: frozenset({V.IN_PROGRESS, V.CANCELLED}),
    V.IN_PROGRESS: frozenset({V.COMPLETED, V.NEEDS_REVISIT}),
    # Finished visits are fixed records (also enforced by a database trigger).
    V.COMPLETED: frozenset(),
    V.NEEDS_REVISIT: frozenset(),
    V.CANCELLED: frozenset(),
}

#: Visits that still hold the technicians' time and can change.
OPEN_VISIT_STATUSES = frozenset({V.SCHEDULED, V.EN_ROUTE, V.IN_PROGRESS})


def ensure_visit_transition(current: str, target: VisitStatus) -> None:
    if target not in VISIT_TRANSITIONS.get(VisitStatus(current), frozenset()):
        raise ConflictError(
            f"A visit cannot move from '{current}' to '{target.value}'.", code="INVALID_STATE"
        )


# ------------------------------------------------------------------ booking windows

MIN_VISIT = timedelta(minutes=30)
MAX_VISIT = timedelta(hours=12)
MAX_LEAD_TIME = timedelta(days=180)
#: Allowance for clock differences between the browser and the server.
CLOCK_TOLERANCE = timedelta(minutes=5)


def validate_window(start: datetime, end: datetime, now: datetime) -> None:
    """A bookable visit: in the future, 30 minutes to 12 hours long, within 180 days."""
    if start.tzinfo is None or end.tzinfo is None:
        raise BusinessRuleError(
            "Send times with a time zone (for example +05:30).", code="VISIT_TIME_INVALID"
        )
    if start < now - CLOCK_TOLERANCE:
        raise BusinessRuleError("A visit cannot be booked in the past.", code="VISIT_IN_PAST")
    if end - start < MIN_VISIT:
        raise BusinessRuleError("A visit lasts at least 30 minutes.", code="VISIT_TOO_SHORT")
    if end - start > MAX_VISIT:
        raise BusinessRuleError(
            "A visit can last at most 12 hours; book another day for longer work.",
            code="VISIT_TOO_LONG",
        )
    if start > now + MAX_LEAD_TIME:
        raise BusinessRuleError(
            "Visits can be booked up to 180 days ahead.", code="VISIT_TOO_FAR_AHEAD"
        )


# ------------------------------------------------------------------ completion

#: What the technician confirms before an installation counts as complete. Anything that
#: could not be done means the visit needs a revisit instead.
INSTALLATION_CHECKLIST: tuple[str, ...] = (
    "Site checked and mounting position agreed with the customer",
    "Equipment installed and fixed securely",
    "Wiring, earthing and connections checked",
    "System switched on and tested",
    "Customer shown how to use and look after it",
)


SERVICE_CHECKLIST: tuple[str, ...] = (
    "Problem confirmed with the customer",
    "Cause found and repaired or adjusted",
    "System tested after the work",
    "Customer told what was done and what to watch for",
)

MAINTENANCE_CHECKLIST: tuple[str, ...] = (
    "Unit inspected and cleaned",
    "Filters, consumables or connections checked and replaced if due",
    "System tested after maintenance",
    "Customer told what was done and when the next maintenance is due",
)


def checklist_for(visit_type: str) -> tuple[str, ...]:
    if visit_type == VisitType.SERVICE.value:
        return SERVICE_CHECKLIST
    if visit_type == VisitType.MAINTENANCE.value:
        return MAINTENANCE_CHECKLIST
    return INSTALLATION_CHECKLIST


def checklist_problem(
    entries: list[tuple[str, bool]], expected: tuple[str, ...] = INSTALLATION_CHECKLIST
) -> str | None:
    """None when every standard step is present exactly once and done; otherwise why not."""
    labels = [label for label, _ in entries]
    if sorted(labels) != sorted(expected):
        return "Send the standard checklist for this kind of visit."
    if not all(done for _, done in entries):
        return (
            "Every checklist step must be done. If something could not be finished, mark "
            "the visit as needing a revisit."
        )
    return None


_SERIAL = re.compile(r"^[A-Z0-9][A-Z0-9/._-]{2,59}$")


def normalize_serial(raw: str) -> str:
    """Upper-case, spaces removed. Raises ValueError when it still is not a serial number."""
    value = re.sub(r"\s+", "", raw).upper()
    if not _SERIAL.match(value):
        raise ValueError(
            "Serial numbers are 3 to 60 letters, digits or / . _ - (for example INV-2026-00412)."
        )
    return value


def add_months(start: date, months: int) -> date:
    """Same day `months` later, clamped to the month's last day (31 Jan + 1 → 28/29 Feb)."""
    index = start.month - 1 + months
    year, month = start.year + index // 12, index % 12 + 1
    return date(year, month, min(start.day, calendar.monthrange(year, month)[1]))


def warranty_end(starts_on: date, months: int) -> date:
    """Last day covered: a 12-month warranty from 1 Nov 2026 covers up to 31 Oct 2027."""
    return add_months(starts_on, months) - timedelta(days=1)


WarrantyState = Literal["active", "expired", "none"]


def warranty_state(ends_on: date | None, today: date) -> WarrantyState:
    if ends_on is None:
        return "none"
    return "active" if ends_on >= today else "expired"


WarrantyCheck = Literal["in_warranty", "amc", "out_of_warranty"]


def warranty_status_of(warranties: list[tuple[str, date, date]], today: date) -> WarrantyCheck:
    """Cover on `today` from (type, starts_on, ends_on) rows: a manufacturer or installer
    warranty beats a maintenance contract (AMC); nothing current means out of warranty."""
    current = {kind for kind, starts_on, ends_on in warranties if starts_on <= today <= ends_on}
    if current & {"manufacturer", "installer"}:
        return "in_warranty"
    if "amc" in current:
        return "amc"
    return "out_of_warranty"
