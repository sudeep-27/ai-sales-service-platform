"""Record-level access rules for service tickets (docs/PRD.md §5).

Admins and sales executives see every ticket; a technician the tickets assigned to them or
with a visit they are on; a customer only their own. Anything else answers 404.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import Select, false, or_

from app.fieldservice.service import visits_for_tickets_clause
from app.identity.permissions import RoleName
from app.identity.principal import Principal
from app.support.models import ServiceTicket
from app.support.schemas import TicketAction
from app.support.states import OPEN_TICKET_STATUSES, TicketStatus


def scope_tickets[S: Select[Any]](query: S, principal: Principal) -> S:
    query = query.where(ServiceTicket.organization_id == principal.organization_id)
    if principal.role in (RoleName.ADMIN, RoleName.SALES_EXECUTIVE):
        return query
    if principal.role is RoleName.TECHNICIAN:
        return query.where(
            or_(
                ServiceTicket.assigned_to == principal.user_id,
                ServiceTicket.id.in_(visits_for_tickets_clause(principal)),
            )
        )
    if principal.role is RoleName.CUSTOMER and principal.customer_id is not None:
        return query.where(ServiceTicket.customer_id == principal.customer_id)
    return query.where(false())


def can_work(principal: Principal, ticket: ServiceTicket) -> bool:
    """Progress, resolution and parts: the assigned technician, or an admin."""
    return principal.can("ticket:work") and (
        ticket.assigned_to == principal.user_id or principal.is_admin
    )


def owns(principal: Principal, ticket: ServiceTicket) -> bool:
    return principal.is_customer and ticket.customer_id == principal.customer_id


def ticket_actions(
    principal: Principal,
    ticket: ServiceTicket,
    *,
    has_open_visit: bool,
    triage_differs: bool | None = None,
) -> list[TicketAction]:
    """What `principal` may do with a (visible) ticket now, for showing buttons only; every
    action endpoint re-checks permission, assignment and state."""
    status = TicketStatus(ticket.status)
    actions: list[TicketAction] = []
    manage = principal.can("ticket:assign")
    work = can_work(principal, ticket)
    if manage and status in OPEN_TICKET_STATUSES:
        actions.append("assign")
    if work and status is TicketStatus.ASSIGNED:
        actions.append("start")
    if work and status is TicketStatus.IN_PROGRESS:
        actions.extend(("hold", "resolve", "record_part"))
    if work and status is TicketStatus.ON_HOLD:
        actions.append("resume")
    if status is TicketStatus.RESOLVED:
        if manage:
            actions.append("close")
        if owns(principal, ticket):
            actions.append("confirm")
        if manage or owns(principal, ticket):
            actions.append("reopen")
    if manage and status in (TicketStatus.OPEN, TicketStatus.ASSIGNED):
        actions.append("close_unresolved")
    if status is not TicketStatus.CLOSED:
        actions.append("comment")
        if not principal.is_customer:
            actions.append("internal_note")
        if manage:
            actions.append("edit")
    if principal.can("appointment:write") and status in OPEN_TICKET_STATUSES and not has_open_visit:
        actions.append("book_visit")
    if manage and status is not TicketStatus.CLOSED:
        # triage_differs: None = no suggestion yet
        if triage_differs:
            actions.append("apply_triage")
        actions.append("rerun_triage")
    return actions
