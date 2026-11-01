"""Installation rules that need no database: booking windows, visit transitions, the
completion checklist, serial numbers, warranty and maintenance dates, and per-user actions."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta

import pytest

from app.core.errors import BusinessRuleError, ConflictError
from app.fieldservice.policies import visit_actions
from app.fieldservice.states import (
    INSTALLATION_CHECKLIST,
    VisitStatus,
    add_months,
    checklist_problem,
    ensure_visit_transition,
    normalize_serial,
    validate_window,
    warranty_end,
    warranty_state,
)
from app.identity.permissions import ROLE_PERMISSIONS, RoleName
from app.identity.principal import Principal

NOW = datetime(2026, 10, 23, 4, 30, tzinfo=UTC)  # 10:00 IST


def person(role: RoleName) -> Principal:
    return Principal(
        user_id=uuid.uuid4(),
        organization_id=uuid.uuid4(),
        session_id=uuid.uuid4(),
        email="x@test.example",
        full_name="X",
        role=role,
        permissions=ROLE_PERMISSIONS[role],
    )


class TestWindows:
    def test_a_normal_visit_is_accepted(self) -> None:
        validate_window(NOW + timedelta(days=1), NOW + timedelta(days=1, hours=3), NOW)

    def test_small_clock_differences_are_tolerated(self) -> None:
        validate_window(NOW - timedelta(minutes=2), NOW + timedelta(hours=1), NOW)

    @pytest.mark.parametrize(
        ("start", "length", "code"),
        [
            (timedelta(hours=-1), timedelta(hours=2), "VISIT_IN_PAST"),
            (timedelta(hours=1), timedelta(minutes=29), "VISIT_TOO_SHORT"),
            (timedelta(hours=1), timedelta(hours=12, minutes=1), "VISIT_TOO_LONG"),
            (timedelta(days=181), timedelta(hours=2), "VISIT_TOO_FAR_AHEAD"),
        ],
    )
    def test_bad_windows_are_refused(self, start: timedelta, length: timedelta, code: str) -> None:
        with pytest.raises(BusinessRuleError) as caught:
            validate_window(NOW + start, NOW + start + length, NOW)
        assert caught.value.code == code

    def test_exactly_twelve_hours_is_allowed(self) -> None:
        validate_window(NOW + timedelta(hours=1), NOW + timedelta(hours=13), NOW)


class TestTransitions:
    @pytest.mark.parametrize(
        ("current", "target"),
        [
            ("scheduled", VisitStatus.EN_ROUTE),
            ("scheduled", VisitStatus.IN_PROGRESS),
            ("scheduled", VisitStatus.CANCELLED),
            ("en_route", VisitStatus.IN_PROGRESS),
            ("en_route", VisitStatus.CANCELLED),
            ("in_progress", VisitStatus.COMPLETED),
            ("in_progress", VisitStatus.NEEDS_REVISIT),
        ],
    )
    def test_allowed(self, current: str, target: VisitStatus) -> None:
        ensure_visit_transition(current, target)

    @pytest.mark.parametrize(
        ("current", "target"),
        [
            ("scheduled", VisitStatus.COMPLETED),  # must be started first
            ("in_progress", VisitStatus.CANCELLED),  # work began: revisit instead
            ("completed", VisitStatus.CANCELLED),
            ("needs_revisit", VisitStatus.IN_PROGRESS),
            ("cancelled", VisitStatus.SCHEDULED),
        ],
    )
    def test_refused(self, current: str, target: VisitStatus) -> None:
        with pytest.raises(ConflictError) as caught:
            ensure_visit_transition(current, target)
        assert caught.value.code == "INVALID_STATE"


class TestCompletion:
    def test_the_full_checklist_done_passes(self) -> None:
        entries = [(label, True) for label in reversed(INSTALLATION_CHECKLIST)]
        assert checklist_problem(entries) is None

    @pytest.mark.parametrize(
        "entries",
        [
            [],
            [(label, True) for label in INSTALLATION_CHECKLIST[:-1]],
            [(label, label != INSTALLATION_CHECKLIST[2]) for label in INSTALLATION_CHECKLIST],
            [*((label, True) for label in INSTALLATION_CHECKLIST), ("Made tea", True)],
        ],
    )
    def test_anything_else_fails(self, entries: list[tuple[str, bool]]) -> None:
        assert checklist_problem(entries) is not None

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            (" inv-2026-00412 ", "INV-2026-00412"),
            ("ab 12 cd", "AB12CD"),
            ("SN/12.3_x", "SN/12.3_X"),
        ],
    )
    def test_serial_numbers_are_normalised(self, raw: str, expected: str) -> None:
        assert normalize_serial(raw) == expected

    @pytest.mark.parametrize("raw", ["ab", "-abc", "abc#1", "x" * 61, "   "])
    def test_bad_serial_numbers_are_refused(self, raw: str) -> None:
        with pytest.raises(ValueError, match="Serial numbers"):
            normalize_serial(raw)


class TestDates:
    @pytest.mark.parametrize(
        ("start", "months", "expected"),
        [
            (date(2026, 10, 23), 6, date(2027, 4, 23)),
            (date(2026, 1, 31), 1, date(2026, 2, 28)),
            (date(2027, 12, 31), 2, date(2028, 2, 29)),  # leap year
            (date(2026, 11, 15), 14, date(2028, 1, 15)),
        ],
    )
    def test_add_months(self, start: date, months: int, expected: date) -> None:
        assert add_months(start, months) == expected

    def test_a_warranty_covers_up_to_the_day_before_the_anniversary(self) -> None:
        assert warranty_end(date(2026, 11, 1), 12) == date(2027, 10, 31)
        assert warranty_end(date(2026, 10, 23), 60) == date(2031, 10, 22)

    def test_warranty_state_includes_the_last_day(self) -> None:
        today = date(2026, 10, 23)
        assert warranty_state(today, today) == "active"
        assert warranty_state(today - timedelta(days=1), today) == "expired"
        assert warranty_state(None, today) == "none"


ADMIN = person(RoleName.ADMIN)
SALES = person(RoleName.SALES_EXECUTIVE)
TECH = person(RoleName.TECHNICIAN)
CUSTOMER = person(RoleName.CUSTOMER)


@pytest.mark.parametrize(
    ("principal", "status", "on_crew", "expected"),
    [
        (SALES, "scheduled", False, ["reschedule", "cancel"]),
        (SALES, "in_progress", False, []),
        (TECH, "scheduled", True, ["en_route", "start"]),
        (TECH, "en_route", True, ["start"]),
        (TECH, "in_progress", True, ["complete", "revisit"]),
        (TECH, "completed", True, []),
        (ADMIN, "scheduled", False, ["reschedule", "cancel", "en_route", "start"]),
        (ADMIN, "en_route", False, ["cancel", "start"]),
        (CUSTOMER, "scheduled", False, []),
    ],
)
def test_visit_actions(
    principal: Principal, status: str, on_crew: bool, expected: list[str]
) -> None:
    assert list(visit_actions(principal, status, on_crew=on_crew)) == expected


def test_roles_hold_the_expected_field_service_permissions() -> None:
    assert {"appointment:read", "appointment:work"} <= ROLE_PERMISSIONS[RoleName.TECHNICIAN]
    assert "appointment:write" not in ROLE_PERMISSIONS[RoleName.TECHNICIAN]
    assert "asset:read" not in ROLE_PERMISSIONS[RoleName.TECHNICIAN]
    assert "appointment:work" not in ROLE_PERMISSIONS[RoleName.SALES_EXECUTIVE]
    customer = ROLE_PERMISSIONS[RoleName.CUSTOMER]
    assert {"appointment:read", "asset:read"} <= customer
    assert not {"appointment:write", "appointment:work"} & customer
