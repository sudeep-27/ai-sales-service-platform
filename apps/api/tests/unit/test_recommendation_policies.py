"""Who may run recommendations and what each role may do with a run (no database)."""

from __future__ import annotations

import uuid

from app.identity.permissions import ROLE_PERMISSIONS, RoleName
from app.identity.principal import Principal
from app.recommendations.models import RecommendationRun
from app.recommendations.policies import run_actions


def person(role: RoleName, customer_id: uuid.UUID | None = None) -> Principal:
    return Principal(
        user_id=uuid.uuid4(),
        organization_id=uuid.uuid4(),
        session_id=uuid.uuid4(),
        email=f"{role.value}@test.example",
        full_name=role.value,
        role=role,
        permissions=ROLE_PERMISSIONS[role],
        customer_id=customer_id,
    )


def a_run(*, customer: bool = True, lead: bool = False) -> RecommendationRun:
    return RecommendationRun(
        customer_id=uuid.uuid4() if customer else None,
        lead_id=uuid.uuid4() if lead else None,
    )


def test_technicians_do_not_run_recommendations() -> None:
    assert "recommendation:run" not in ROLE_PERMISSIONS[RoleName.TECHNICIAN]
    for role in (RoleName.ADMIN, RoleName.SALES_EXECUTIVE, RoleName.CUSTOMER):
        assert "recommendation:run" in ROLE_PERMISSIONS[role]


def test_customers_request_a_quote_once() -> None:
    customer = person(RoleName.CUSTOMER, uuid.uuid4())
    assert run_actions(customer, a_run()) == ["request_quote"]
    assert run_actions(customer, a_run(lead=True)) == []


def test_staff_start_quotations_and_open_leads() -> None:
    sales = person(RoleName.SALES_EXECUTIVE)
    assert run_actions(sales, a_run()) == ["start_quotation"]
    assert run_actions(sales, a_run(lead=True)) == ["start_quotation", "view_lead"]
    # a run for nobody in particular cannot become a quotation
    assert run_actions(sales, a_run(customer=False)) == []
    assert run_actions(person(RoleName.ADMIN), a_run(lead=True)) == [
        "start_quotation",
        "view_lead",
    ]
