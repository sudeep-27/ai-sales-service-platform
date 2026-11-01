"""Service rules that need no database: ticket transitions, priorities, service levels,
the warranty check, visit checklists and per-user ticket actions."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest

from app.core.errors import ConflictError
from app.fieldservice.states import (
    INSTALLATION_CHECKLIST,
    MAINTENANCE_CHECKLIST,
    SERVICE_CHECKLIST,
    checklist_for,
    checklist_problem,
    warranty_status_of,
)
from app.identity.permissions import ROLE_PERMISSIONS, RoleName
from app.identity.principal import Principal
from app.support.models import ServiceTicket
from app.support.policies import ticket_actions
from app.support.states import (
    DEFAULT_PRIORITY,
    TicketStatus,
    ensure_ticket_transition,
    sla_due,
    sla_hours,
    sla_state,
)

NOW = datetime(2026, 10, 24, 4, 30, tzinfo=UTC)
TODAY = date(2026, 10, 24)


def person(role: RoleName, customer_id: uuid.UUID | None = None) -> Principal:
    return Principal(
        user_id=uuid.uuid4(),
        organization_id=uuid.uuid4(),
        session_id=uuid.uuid4(),
        email="x@test.example",
        full_name="X",
        role=role,
        permissions=ROLE_PERMISSIONS[role],
        customer_id=customer_id,
    )


class TestTransitions:
    @pytest.mark.parametrize(
        ("current", "target"),
        [
            ("open", TicketStatus.ASSIGNED),
            ("open", TicketStatus.CLOSED),
            ("assigned", TicketStatus.IN_PROGRESS),
            ("in_progress", TicketStatus.ON_HOLD),
            ("on_hold", TicketStatus.IN_PROGRESS),
            ("in_progress", TicketStatus.RESOLVED),
            ("resolved", TicketStatus.CLOSED),
            ("resolved", TicketStatus.ASSIGNED),  # reopened
        ],
    )
    def test_allowed(self, current: str, target: TicketStatus) -> None:
        ensure_ticket_transition(current, target)

    @pytest.mark.parametrize(
        ("current", "target"),
        [
            ("open", TicketStatus.RESOLVED),  # nobody worked on it
            ("on_hold", TicketStatus.RESOLVED),  # resume first
            ("in_progress", TicketStatus.CLOSED),  # resolve first
            ("closed", TicketStatus.ASSIGNED),  # closed is final
        ],
    )
    def test_refused(self, current: str, target: TicketStatus) -> None:
        with pytest.raises(ConflictError) as caught:
            ensure_ticket_transition(current, target)
        assert caught.value.code == "INVALID_STATE"


class TestServiceLevels:
    def test_safety_problems_are_most_urgent(self) -> None:
        assert DEFAULT_PRIORITY["safety"] == "p1"
        assert DEFAULT_PRIORITY["maintenance_request"] == "p4"

    def test_default_hours_and_overrides(self) -> None:
        assert [sla_hours(p, None) for p in ("p1", "p2", "p3", "p4")] == [4, 24, 72, 168]
        assert sla_hours("p2", {"sla_hours": {"p2": 8}}) == 8

    @pytest.mark.parametrize("bad", [0, -3, "8", 8.5, True, 10_000, None])
    def test_nonsense_overrides_fall_back_to_defaults(self, bad: Any) -> None:
        assert sla_hours("p2", {"sla_hours": {"p2": bad}}) == 24

    def test_deadline(self) -> None:
        assert sla_due(NOW, "p1", None) == NOW + timedelta(hours=4)

    @pytest.mark.parametrize(
        ("status", "due", "resolved", "expected"),
        [
            ("open", NOW + timedelta(hours=10), None, "on_track"),
            ("in_progress", NOW + timedelta(hours=3), None, "due_soon"),
            ("on_hold", NOW - timedelta(minutes=1), None, "breached"),
            ("resolved", NOW, NOW - timedelta(hours=1), "met"),
            ("resolved", NOW - timedelta(hours=2), NOW - timedelta(hours=1), "missed"),
        ],
    )
    def test_state(
        self, status: str, due: datetime, resolved: datetime | None, expected: str
    ) -> None:
        assert sla_state(status, due, resolved_at=resolved, closed_at=None, now=NOW) == expected

    def test_closed_without_fix_is_judged_by_closing_time(self) -> None:
        due = NOW - timedelta(hours=1)
        assert sla_state("closed", due, resolved_at=None, closed_at=NOW, now=NOW) == "missed"


class TestWarrantyCheck:
    def test_manufacturer_cover_counts_until_the_last_day(self) -> None:
        rows = [("manufacturer", date(2026, 1, 1), TODAY)]
        assert warranty_status_of(rows, TODAY) == "in_warranty"
        assert warranty_status_of(rows, TODAY + timedelta(days=1)) == "out_of_warranty"

    def test_maintenance_contract_only(self) -> None:
        rows = [
            ("manufacturer", date(2024, 1, 1), date(2025, 1, 1)),
            ("amc", date(2026, 1, 1), date(2026, 12, 31)),
        ]
        assert warranty_status_of(rows, TODAY) == "amc"

    def test_nothing_on_record(self) -> None:
        assert warranty_status_of([], TODAY) == "out_of_warranty"

    def test_future_cover_does_not_count_yet(self) -> None:
        rows = [("installer", TODAY + timedelta(days=1), TODAY + timedelta(days=30))]
        assert warranty_status_of(rows, TODAY) == "out_of_warranty"


class TestChecklists:
    def test_each_visit_kind_has_its_own_list(self) -> None:
        assert checklist_for("installation") == INSTALLATION_CHECKLIST
        assert checklist_for("service") == SERVICE_CHECKLIST
        assert checklist_for("maintenance") == MAINTENANCE_CHECKLIST

    def test_the_wrong_list_is_refused(self) -> None:
        entries = [(label, True) for label in INSTALLATION_CHECKLIST]
        assert checklist_problem(entries, SERVICE_CHECKLIST) is not None
        service = [(label, True) for label in SERVICE_CHECKLIST]
        assert checklist_problem(service, SERVICE_CHECKLIST) is None


CUSTOMER_ID = uuid.uuid4()
ADMIN = person(RoleName.ADMIN)
SALES = person(RoleName.SALES_EXECUTIVE)
TECH = person(RoleName.TECHNICIAN)
OTHER_TECH = person(RoleName.TECHNICIAN)
CUSTOMER = person(RoleName.CUSTOMER, CUSTOMER_ID)


def ticket(status: str, assigned: Principal | None = TECH) -> ServiceTicket:
    return ServiceTicket(
        status=status,
        customer_id=CUSTOMER_ID,
        assigned_to=assigned.user_id if assigned else None,
    )


@pytest.mark.parametrize(
    ("principal", "state", "expected"),
    [
        (
            ADMIN,
            ticket("open", None),
            [
                "assign",
                "close_unresolved",
                "comment",
                "internal_note",
                "edit",
                "book_visit",
                "rerun_triage",
            ],
        ),
        (SALES, ticket("open", None), ["comment", "internal_note", "book_visit"]),
        (TECH, ticket("assigned"), ["start", "comment", "internal_note"]),
        (OTHER_TECH, ticket("assigned"), ["comment", "internal_note"]),
        (
            TECH,
            ticket("in_progress"),
            ["hold", "resolve", "record_part", "comment", "internal_note"],
        ),
        (TECH, ticket("on_hold"), ["resume", "comment", "internal_note"]),
        (CUSTOMER, ticket("in_progress"), ["comment"]),
        (CUSTOMER, ticket("resolved"), ["confirm", "reopen", "comment"]),
        (
            ADMIN,
            ticket("resolved"),
            ["close", "reopen", "comment", "internal_note", "edit", "rerun_triage"],
        ),
        (CUSTOMER, ticket("closed"), []),
        (ADMIN, ticket("closed"), []),
    ],
)
def test_ticket_actions(principal: Principal, state: ServiceTicket, expected: list[str]) -> None:
    assert list(ticket_actions(principal, state, has_open_visit=False)) == expected


def test_admins_apply_a_triage_suggestion_only_when_it_differs() -> None:
    open_ticket = ticket("open", None)
    assert "apply_triage" in ticket_actions(
        ADMIN, open_ticket, has_open_visit=False, triage_differs=True
    )
    assert "apply_triage" not in ticket_actions(
        ADMIN, open_ticket, has_open_visit=False, triage_differs=False
    )
    for who in (SALES, TECH, CUSTOMER):
        actions = ticket_actions(who, ticket("assigned"), has_open_visit=False, triage_differs=True)
        assert "apply_triage" not in actions
        assert "rerun_triage" not in actions


def test_no_second_visit_while_one_is_open() -> None:
    assert "book_visit" not in ticket_actions(ADMIN, ticket("assigned"), has_open_visit=True)


def test_roles_hold_the_expected_ticket_permissions() -> None:
    tech = ROLE_PERMISSIONS[RoleName.TECHNICIAN]
    assert {"ticket:read", "ticket:work"} <= tech
    assert not {"ticket:create", "ticket:assign"} & tech
    customer = ROLE_PERMISSIONS[RoleName.CUSTOMER]
    assert {"ticket:read", "ticket:create"} <= customer
    assert not {"ticket:assign", "ticket:work"} & customer
    assert "ticket:assign" not in ROLE_PERMISSIONS[RoleName.SALES_EXECUTIVE]
