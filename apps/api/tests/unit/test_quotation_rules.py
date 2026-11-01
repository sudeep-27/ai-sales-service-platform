"""Quotation rules that need no database: expiry and the per-user action list."""

from __future__ import annotations

import uuid
from datetime import date, timedelta

import pytest

from app.core.errors import ConflictError
from app.identity.permissions import ROLE_PERMISSIONS, RoleName
from app.identity.principal import Principal
from app.sales.models import Quotation
from app.sales.policies import quotation_actions
from app.sales.states import QuotationStatus, ensure_quotation_transition, is_expired

TODAY = date(2026, 10, 21)
OWNER = uuid.uuid4()
CUSTOMER = uuid.uuid4()


def person(
    role: RoleName, user_id: uuid.UUID | None = None, customer_id: uuid.UUID | None = None
) -> Principal:
    return Principal(
        user_id=user_id or uuid.uuid4(),
        organization_id=uuid.uuid4(),
        session_id=uuid.uuid4(),
        email="x@test.example",
        full_name="X",
        role=role,
        permissions=ROLE_PERMISSIONS[role],
        customer_id=customer_id,
    )


def quote(status: str, *, valid_until: date = TODAY, needs_approval: bool = False) -> Quotation:
    return Quotation(
        status=status,
        valid_until=valid_until,
        created_by=OWNER,
        customer_id=CUSTOMER,
        discount_requires_approval=needs_approval,
    )


def actions(principal: Principal, quotation: Quotation, **overrides: bool) -> list[str]:
    flags = {"is_latest_revision": True, "revision_in_progress": False, "number_converted": False}
    flags.update(overrides)
    return list(quotation_actions(principal, quotation, today=TODAY, **flags))


OWNER_SALES = person(RoleName.SALES_EXECUTIVE, user_id=OWNER)
OTHER_SALES = person(RoleName.SALES_EXECUTIVE)
ADMIN = person(RoleName.ADMIN)
ALICE = person(RoleName.CUSTOMER, customer_id=CUSTOMER)
BOB = person(RoleName.CUSTOMER, customer_id=uuid.uuid4())
TECH = person(RoleName.TECHNICIAN)


def test_expiry_is_computed_for_sent_quotations_only() -> None:
    yesterday = TODAY - timedelta(days=1)
    assert is_expired("sent", yesterday, TODAY)
    assert not is_expired("sent", TODAY, TODAY)  # valid through the whole last day
    assert not is_expired("draft", yesterday, TODAY)
    assert not is_expired("converted", yesterday, TODAY)


def test_approved_quotations_can_go_back_to_draft() -> None:
    ensure_quotation_transition("approved", QuotationStatus.DRAFT)
    ensure_quotation_transition("pending_approval", QuotationStatus.DRAFT)
    with pytest.raises(ConflictError):
        ensure_quotation_transition("sent", QuotationStatus.DRAFT)


@pytest.mark.parametrize(
    ("principal", "status", "kwargs", "expected"),
    [
        (OWNER_SALES, "draft", {}, ["edit", "send"]),
        (OWNER_SALES, "draft", {"needs_approval": True}, ["edit", "submit_approval"]),
        (OWNER_SALES, "draft", {"valid_until": TODAY - timedelta(days=1)}, ["edit"]),
        (OWNER_SALES, "pending_approval", {"needs_approval": True}, ["return_to_draft"]),
        (ADMIN, "pending_approval", {"needs_approval": True}, ["return_to_draft", "approve"]),
        (OWNER_SALES, "approved", {"needs_approval": True}, ["send", "return_to_draft"]),
        (OWNER_SALES, "sent", {}, ["revise", "accept", "reject"]),
        (OWNER_SALES, "sent", {"valid_until": TODAY - timedelta(days=1)}, ["revise", "reject"]),
        (OWNER_SALES, "rejected", {}, ["revise"]),
        (OWNER_SALES, "converted", {}, []),
        (OWNER_SALES, "superseded", {}, []),
        (ALICE, "sent", {}, ["accept", "reject"]),
        (ALICE, "draft", {}, []),
        (BOB, "sent", {}, []),
        (OTHER_SALES, "draft", {}, []),
        (OTHER_SALES, "sent", {}, []),
        (TECH, "sent", {}, []),
    ],
)
def test_actions_follow_role_ownership_and_state(
    principal: Principal, status: str, kwargs: dict[str, object], expected: list[str]
) -> None:
    valid_until = kwargs.get("valid_until", TODAY)
    needs_approval = bool(kwargs.get("needs_approval", False))
    assert isinstance(valid_until, date)
    q = quote(status, valid_until=valid_until, needs_approval=needs_approval)
    assert actions(principal, q) == expected


def test_revise_is_offered_only_for_the_latest_free_revision() -> None:
    sent = quote("sent")
    assert "revise" not in actions(OWNER_SALES, sent, is_latest_revision=False)
    assert "revise" not in actions(OWNER_SALES, sent, revision_in_progress=True)
    assert "revise" not in actions(OWNER_SALES, sent, number_converted=True)
