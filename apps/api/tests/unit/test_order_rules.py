"""Order rules that need no database: derived payment status and the per-user action list."""

from __future__ import annotations

import uuid
from decimal import Decimal

import pytest

from app.identity.permissions import ROLE_PERMISSIONS, RoleName
from app.identity.principal import Principal
from app.sales.models import Order
from app.sales.policies import order_actions
from app.sales.states import payment_status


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


def order(status: str, total: str = "1000.00", paid: str = "0.00") -> Order:
    return Order(status=status, grand_total=Decimal(total), amount_paid=Decimal(paid))


@pytest.mark.parametrize(
    ("total", "paid", "expected"),
    [
        ("1000.00", "0.00", "unpaid"),
        ("1000.00", "0.01", "partially_paid"),
        ("1000.00", "999.99", "partially_paid"),
        ("1000.00", "1000.00", "paid"),
        ("0.00", "0.00", "paid"),  # nothing to pay
    ],
)
def test_payment_status_is_derived_from_recorded_payments(
    total: str, paid: str, expected: str
) -> None:
    assert payment_status(Decimal(total), Decimal(paid)) == expected


ADMIN = person(RoleName.ADMIN)
SALES = person(RoleName.SALES_EXECUTIVE)
CUSTOMER = person(RoleName.CUSTOMER)
TECH = person(RoleName.TECHNICIAN)


@pytest.mark.parametrize(
    ("principal", "state", "expected"),
    [
        (ADMIN, order("confirmed"), ["record_payment", "cancel"]),
        (ADMIN, order("confirmed", paid="10.00"), ["record_payment", "void_payment"]),
        (ADMIN, order("confirmed", paid="1000.00"), ["void_payment"]),
        (ADMIN, order("awaiting_stock"), ["record_payment", "cancel", "reserve_stock"]),
        (ADMIN, order("installing"), ["record_payment"]),
        (ADMIN, order("scheduled"), ["record_payment"]),  # cancel the visit first
        (ADMIN, order("installed"), ["record_payment"]),
        (ADMIN, order("installed", paid="1000.00"), ["void_payment", "close"]),
        (SALES, order("installed", paid="1000.00"), ["close"]),
        (ADMIN, order("cancelled"), []),
        (SALES, order("confirmed"), ["record_payment"]),
        (SALES, order("awaiting_stock"), ["record_payment", "reserve_stock"]),
        (CUSTOMER, order("confirmed"), []),
        (TECH, order("confirmed"), []),
    ],
)
def test_order_actions(principal: Principal, state: Order, expected: list[str]) -> None:
    assert list(order_actions(principal, state)) == expected
