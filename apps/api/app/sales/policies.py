"""Record-level access rules for quotations and orders (docs/PRD.md §5).

Route permissions say *what kind* of action is allowed; these say *which records*.
Failures surface as 404 so callers cannot probe for other customers' records.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import Select, false, or_, select

from app.identity.permissions import RoleName
from app.identity.principal import Principal
from app.sales.models import Order, Quotation
from app.sales.schemas import OrderAction, QuotationAction
from app.sales.states import ORDER_TRANSITIONS, OrderStatus, QuotationStatus

#: Statuses a customer may see (drafts and internal approval steps stay internal). A
#: superseded revision was sent to them, so they can still open it (read-only) and follow
#: the link to the newer revision.
CUSTOMER_VISIBLE_QUOTATION_STATUSES = frozenset(
    {
        QuotationStatus.SENT,
        QuotationStatus.SUPERSEDED,
        QuotationStatus.ACCEPTED,
        QuotationStatus.REJECTED,
        QuotationStatus.EXPIRED,
        QuotationStatus.CONVERTED,
    }
)


def scope_quotations[S: Select[Any]](query: S, principal: Principal) -> S:
    """Limit any query that selects from `quotations` to the rows `principal` may see."""
    query = query.where(Quotation.organization_id == principal.organization_id)
    if principal.role is RoleName.ADMIN:
        return query
    if principal.role is RoleName.SALES_EXECUTIVE:
        return query.where(Quotation.created_by == principal.user_id)
    if principal.role is RoleName.CUSTOMER and principal.customer_id is not None:
        return query.where(
            Quotation.customer_id == principal.customer_id,
            Quotation.status.in_([s.value for s in CUSTOMER_VISIBLE_QUOTATION_STATUSES]),
        )
    return query.where(false())  # everyone else sees nothing


def scope_orders[S: Select[Any]](query: S, principal: Principal) -> S:
    """Limit any query that selects from `orders` to the rows `principal` may see."""
    query = query.where(Order.organization_id == principal.organization_id)
    if principal.role is RoleName.ADMIN:
        return query
    if principal.role is RoleName.SALES_EXECUTIVE:
        own_quotes = select(Quotation.id).where(Quotation.created_by == principal.user_id)
        return query.where(
            or_(Order.created_by == principal.user_id, Order.quotation_id.in_(own_quotes))
        )
    if principal.role is RoleName.CUSTOMER and principal.customer_id is not None:
        return query.where(Order.customer_id == principal.customer_id)
    return query.where(false())


def can_manage_quotation(principal: Principal, quotation: Quotation) -> bool:
    """Edit / submit / send: admins, or the salesperson who created it."""
    if not principal.can("quotation:write"):
        return False
    return principal.is_admin or quotation.created_by == principal.user_id


def can_decide_quotation(principal: Principal, quotation: Quotation) -> bool:
    """Accept / reject: the customer it was sent to, its creator on their behalf, or an admin."""
    if not principal.can("quotation:decide"):
        return False
    if principal.is_customer:
        return quotation.customer_id == principal.customer_id
    return principal.is_admin or quotation.created_by == principal.user_id


def quotation_actions(
    principal: Principal,
    quotation: Quotation,
    *,
    today: date,
    is_latest_revision: bool,
    revision_in_progress: bool,
    number_converted: bool,
) -> list[QuotationAction]:
    """What `principal` may do with `quotation` right now, for showing buttons.

    This is a convenience for the UI only: every action endpoint re-checks permission,
    ownership and state on the server before changing anything.
    """
    status = QuotationStatus(quotation.status)
    past_validity = quotation.valid_until < today
    actions: list[QuotationAction] = []
    if can_manage_quotation(principal, quotation):
        if status is QuotationStatus.DRAFT:
            actions.append("edit")
            if quotation.discount_requires_approval:
                actions.append("submit_approval")
            elif not past_validity:
                actions.append("send")
        if status is QuotationStatus.APPROVED and not past_validity:
            actions.append("send")
        if status in (QuotationStatus.PENDING_APPROVAL, QuotationStatus.APPROVED):
            actions.append("return_to_draft")
        if (
            status in (QuotationStatus.SENT, QuotationStatus.REJECTED)
            and is_latest_revision
            and not revision_in_progress
            and not number_converted
        ):
            actions.append("revise")
    if status is QuotationStatus.PENDING_APPROVAL and principal.can("quotation:approve"):
        actions.append("approve")
    if status is QuotationStatus.SENT and can_decide_quotation(principal, quotation):
        if not past_validity:
            actions.append("accept")
        actions.append("reject")
    return actions


def order_actions(principal: Principal, order: Order) -> list[OrderAction]:
    """What `principal` may do with a (visible) order right now, for showing buttons only;
    every action endpoint re-checks permission, ownership and state."""
    status = OrderStatus(order.status)
    if principal.is_customer or status is OrderStatus.CANCELLED:
        return []
    actions: list[OrderAction] = []
    if principal.can("payment:write") and order.grand_total - order.amount_paid > 0:
        actions.append("record_payment")
    if principal.can("payment:void") and order.amount_paid > 0:
        actions.append("void_payment")
    if (
        principal.can("order:cancel")
        and OrderStatus.CANCELLED in ORDER_TRANSITIONS[status]
        and order.amount_paid == 0
    ):
        actions.append("cancel")
    if principal.can("order:write") and status is OrderStatus.AWAITING_STOCK:
        actions.append("reserve_stock")
    if (
        principal.can("order:write")
        and status is OrderStatus.INSTALLED
        and order.amount_paid >= order.grand_total
    ):
        actions.append("close")
    return actions
