"""Allowed status transitions. Anything not listed is rejected with INVALID_STATE."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Literal

from app.core.errors import ConflictError


class QuotationStatus(StrEnum):
    DRAFT = "draft"
    PENDING_APPROVAL = "pending_approval"
    APPROVED = "approved"
    SENT = "sent"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    EXPIRED = "expired"
    SUPERSEDED = "superseded"
    CONVERTED = "converted"


class OrderStatus(StrEnum):
    CONFIRMED = "confirmed"
    AWAITING_STOCK = "awaiting_stock"
    SCHEDULED = "scheduled"
    INSTALLING = "installing"
    INSTALLED = "installed"
    CLOSED = "closed"
    CANCELLED = "cancelled"


Q = QuotationStatus
QUOTATION_TRANSITIONS: dict[QuotationStatus, frozenset[QuotationStatus]] = {
    Q.DRAFT: frozenset({Q.PENDING_APPROVAL, Q.SENT}),
    Q.PENDING_APPROVAL: frozenset({Q.APPROVED, Q.DRAFT}),
    # Back to draft withdraws an approval request or discards an approval to make changes.
    Q.APPROVED: frozenset({Q.SENT, Q.DRAFT}),
    Q.SENT: frozenset({Q.CONVERTED, Q.REJECTED, Q.EXPIRED, Q.SUPERSEDED}),
    Q.ACCEPTED: frozenset({Q.CONVERTED}),
    Q.REJECTED: frozenset(),
    Q.EXPIRED: frozenset({Q.SUPERSEDED}),
    Q.SUPERSEDED: frozenset(),
    Q.CONVERTED: frozenset(),
}

OS = OrderStatus
ORDER_TRANSITIONS: dict[OrderStatus, frozenset[OrderStatus]] = {
    OS.CONFIRMED: frozenset({OS.SCHEDULED, OS.CANCELLED}),
    OS.AWAITING_STOCK: frozenset({OS.CONFIRMED, OS.CANCELLED}),
    # A booked order is cancelled by first cancelling its visit (which returns it to
    # confirmed); the visit, not the order, owns the technicians' time.
    OS.SCHEDULED: frozenset({OS.INSTALLING, OS.CONFIRMED}),
    OS.INSTALLING: frozenset({OS.INSTALLED}),
    OS.INSTALLED: frozenset({OS.CLOSED}),
    OS.CLOSED: frozenset(),
    OS.CANCELLED: frozenset(),
}


#: Statuses in which the quotation is still being prepared (editable or awaiting approval).
PREPARING_STATUSES = frozenset({Q.DRAFT, Q.PENDING_APPROVAL, Q.APPROVED})
#: Statuses from which a new revision may be prepared.
REVISABLE_STATUSES = frozenset({Q.SENT, Q.REJECTED, Q.EXPIRED})


def is_expired(status: str, valid_until: date, today: date) -> bool:
    """A sent quotation whose validity date has passed. The stored status stays 'sent'
    (reads have no side effects); this is how every reader decides it has expired."""
    return status == QuotationStatus.SENT.value and valid_until < today


#: Orders that are still in progress (not finished and not cancelled).
OPEN_ORDER_STATUSES = frozenset(
    {OS.CONFIRMED, OS.AWAITING_STOCK, OS.SCHEDULED, OS.INSTALLING, OS.INSTALLED}
)


def payment_status(
    grand_total: Decimal, amount_paid: Decimal
) -> Literal["unpaid", "partially_paid", "paid"]:
    """Derived from the recorded payments, never stored: an order is never "paid" because
    someone clicked a button, only because payments covering the total were recorded."""
    if amount_paid <= 0 and grand_total > 0:
        return "unpaid"
    if amount_paid >= grand_total:
        return "paid"
    return "partially_paid"


def ensure_quotation_transition(current: str, target: QuotationStatus) -> None:
    if target not in QUOTATION_TRANSITIONS.get(QuotationStatus(current), frozenset()):
        raise ConflictError(
            f"A quotation cannot move from '{current}' to '{target.value}'.", code="INVALID_STATE"
        )


def ensure_order_transition(current: str, target: OrderStatus) -> None:
    if target not in ORDER_TRANSITIONS.get(OrderStatus(current), frozenset()):
        raise ConflictError(
            f"An order cannot move from '{current}' to '{target.value}'.", code="INVALID_STATE"
        )
