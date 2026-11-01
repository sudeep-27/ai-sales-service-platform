"""Service ticket use cases. Each public function is a single transaction.

The warranty status, chargeability, priority (for customers) and SLA deadline are decided
here, never by the client. Stock for parts goes through the inventory service and visits
through the field-service service (CLAUDE.md rules 2 and 7).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import ColumnElement, Select, case, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.ai.triage.rules import safety_terms
from app.audit import service as audit
from app.catalog.models import Product
from app.core.errors import (
    BusinessRuleError,
    ConflictError,
    FieldError,
    NotFoundError,
    PermissionDeniedError,
)
from app.core.money import quantize_money
from app.core.search import like_pattern
from app.core.timeutil import today_ist, utcnow
from app.crm.models import Customer
from app.engagement import service as engagement
from app.engagement.service import NotificationContent
from app.fieldservice import service as fieldservice
from app.fieldservice.models import InstalledAsset
from app.fieldservice.schemas import VisitCreate
from app.fieldservice.states import VisitType
from app.identity.models import Role, User, UserRole
from app.identity.permissions import RoleName
from app.identity.principal import Principal
from app.inventory import service as inventory
from app.support import policies
from app.support.models import ServiceTicket, TicketEvent, TicketPart, TicketTriage
from app.support.schemas import (
    CommentRequest,
    PartRequest,
    TicketAsset,
    TicketCreate,
    TicketCustomer,
    TicketDetail,
    TicketEventRead,
    TicketListItem,
    TicketPartRead,
    TicketTriageRead,
    TicketUpdate,
    TriageApply,
)
from app.support.states import (
    DEFAULT_PRIORITY,
    OPEN_TICKET_STATUSES,
    TicketStatus,
    ensure_ticket_transition,
    sla_due,
    sla_state,
)
from app.tenancy.models import Organization
from app.tenancy.numbering import next_document_number


def _link(ticket: ServiceTicket) -> str:
    return f"/app/tickets/{ticket.id}"


async def _settings(session: AsyncSession, organization_id: uuid.UUID) -> dict[str, Any]:
    settings = (
        await session.execute(
            select(Organization.settings).where(Organization.id == organization_id)
        )
    ).scalar_one()
    return dict(settings or {})


async def _load(
    session: AsyncSession, principal: Principal, ticket_id: uuid.UUID, *, lock: bool = False
) -> ServiceTicket:
    query = policies.scope_tickets(
        select(ServiceTicket).where(ServiceTicket.id == ticket_id), principal
    )
    if lock:
        query = query.with_for_update()
    ticket = (
        await session.execute(query.execution_options(populate_existing=True))
    ).scalar_one_or_none()
    if ticket is None:
        raise NotFoundError("Ticket not found.")
    return ticket


def _event(
    session: AsyncSession,
    ticket: ServiceTicket,
    principal: Principal,
    event_type: str,
    *,
    from_value: str | None = None,
    to_value: str | None = None,
    body: str | None = None,
    internal: bool = False,
) -> None:
    session.add(
        TicketEvent(
            ticket_id=ticket.id,
            event_type=event_type,
            from_value=from_value,
            to_value=to_value,
            body=body,
            is_internal=internal,
            actor_id=principal.user_id,
        )
    )


def _responded(ticket: ServiceTicket, principal: Principal) -> None:
    """The first action by staff on a ticket counts as the first response."""
    if not principal.is_customer and ticket.first_response_at is None:
        ticket.first_response_at = utcnow()


async def _customer_user(session: AsyncSession, ticket: ServiceTicket) -> Customer:
    return (
        await session.execute(select(Customer).where(Customer.id == ticket.customer_id))
    ).scalar_one()


async def _tell_customer(
    session: AsyncSession,
    ticket: ServiceTicket,
    principal: Principal,
    kind: str,
    title: str,
    body: str | None = None,
) -> Customer:
    customer = await _customer_user(session, ticket)
    if customer.user_id is not None and customer.user_id != principal.user_id:
        await engagement.notify_users(
            session,
            ticket.organization_id,
            [customer.user_id],
            NotificationContent(
                kind=kind,
                title=title,
                body=body,
                link=_link(ticket),
                entity_type="ticket",
                entity_id=ticket.id,
            ),
        )
    return customer


async def _tell_staff(
    session: AsyncSession,
    ticket: ServiceTicket,
    principal: Principal,
    kind: str,
    title: str,
    body: str | None = None,
    *,
    admins_if_unassigned: bool = True,
    admins_too: bool = False,
) -> None:
    """The assigned technician (or the admins when nobody is assigned), never the actor."""
    content = NotificationContent(
        kind=kind,
        title=title,
        body=body,
        link=_link(ticket),
        entity_type="ticket",
        entity_id=ticket.id,
    )
    if ticket.assigned_to is not None and ticket.assigned_to != principal.user_id:
        await engagement.notify_users(
            session, ticket.organization_id, [ticket.assigned_to], content
        )
    if admins_too or (ticket.assigned_to is None and admins_if_unassigned):
        admins = await _admin_ids(session, ticket.organization_id)
        recipients = [a for a in admins if a not in (principal.user_id, ticket.assigned_to)]
        await engagement.notify_users(session, ticket.organization_id, recipients, content)


async def _admin_ids(session: AsyncSession, organization_id: uuid.UUID) -> list[uuid.UUID]:
    return list(
        (
            await session.execute(
                select(User.id)
                .join(UserRole, UserRole.user_id == User.id)
                .join(Role, Role.id == UserRole.role_id)
                .where(
                    User.organization_id == organization_id,
                    User.is_active.is_(True),
                    Role.name == RoleName.ADMIN.value,
                )
            )
        ).scalars()
    )


# ------------------------------------------------------------------ reading


async def _detail(
    session: AsyncSession, principal: Principal, ticket: ServiceTicket
) -> TicketDetail:
    now = utcnow()
    customer = await _customer_user(session, ticket)
    brief = (
        await fieldservice.asset_brief(
            session, ticket.organization_id, ticket.asset_id, today_ist()
        )
        if ticket.asset_id is not None
        else None
    )
    events = list(
        (
            await session.execute(
                select(TicketEvent)
                .where(TicketEvent.ticket_id == ticket.id)
                .order_by(TicketEvent.created_at, TicketEvent.id)
            )
        ).scalars()
    )
    if principal.is_customer:
        events = [e for e in events if not e.is_internal]
    parts = list(
        (
            await session.execute(
                select(TicketPart)
                .where(TicketPart.ticket_id == ticket.id)
                .order_by(TicketPart.created_at)
            )
        ).scalars()
    )
    people = {
        uid
        for uid in (
            ticket.assigned_to,
            ticket.created_by,
            *(e.actor_id for e in events),
            *(p.recorded_by for p in parts),
        )
        if uid is not None
    }
    names: dict[uuid.UUID, str] = {}
    if people:
        names = dict(
            (await session.execute(select(User.id, User.full_name).where(User.id.in_(people))))
            .tuples()
            .all()
        )
    visits, has_open_visit = await fieldservice.ticket_visits(session, principal, ticket.id)
    triage = None if principal.is_customer else await _latest_triage(session, ticket.id)
    technician = principal.role is RoleName.TECHNICIAN
    parts_value = quantize_money(
        sum((Decimal(p.quantity) * p.unit_price for p in parts if p.chargeable), Decimal("0"))
    )

    def name(user_id: uuid.UUID | None) -> str | None:
        return names.get(user_id) if user_id is not None else None

    return TicketDetail(
        **_list_item(
            ticket,
            customer.full_name,
            brief.product_name if brief else None,
            name(ticket.assigned_to),
            now,
        ).model_dump(),
        description=ticket.description,
        is_chargeable=ticket.is_chargeable,
        charge_amount=None if technician else ticket.charge_amount,
        parts_value=None if technician else parts_value,
        first_response_at=ticket.first_response_at,
        resolved_at=ticket.resolved_at,
        closed_at=ticket.closed_at,
        resolution_notes=ticket.resolution_notes,
        created_by_name=name(ticket.created_by),
        version=ticket.version,
        customer=TicketCustomer(
            id=customer.id,
            full_name=customer.full_name,
            phone=customer.phone,
            email=None if technician else customer.email,
        ),
        asset=TicketAsset(
            id=brief.id,
            product_name=brief.product_name,
            sku=brief.sku,
            site_address=brief.site_address,
            installed_on=brief.installed_on,
            serial_numbers=list(brief.serial_numbers),
            warranty_ends_on=brief.warranty_ends_on,
        )
        if brief
        else None,
        events=[
            TicketEventRead(
                id=e.id,
                event_type=e.event_type,
                from_value=e.from_value,
                to_value=e.to_value,
                body=e.body,
                is_internal=e.is_internal,
                actor_name=name(e.actor_id),
                by_customer=e.actor_id is not None and e.actor_id == customer.user_id,
                created_at=e.created_at,
            )
            for e in events
        ],
        parts=[
            TicketPartRead(
                id=p.id,
                product_id=p.product_id,
                sku=p.sku_snapshot,
                description=p.description_snapshot,
                quantity=p.quantity,
                unit_price=None if technician else p.unit_price,
                chargeable=p.chargeable,
                recorded_by_name=name(p.recorded_by),
                created_at=p.created_at,
            )
            for p in parts
        ],
        visits=visits,
        triage=_triage_read(triage, ticket) if triage else None,
        actions=policies.ticket_actions(
            principal,
            ticket,
            has_open_visit=has_open_visit,
            triage_differs=None if triage is None else not _triage_matches(triage, ticket),
        ),
    )


async def _latest_triage(session: AsyncSession, ticket_id: uuid.UUID) -> TicketTriage | None:
    return (
        await session.execute(
            select(TicketTriage)
            .where(TicketTriage.ticket_id == ticket_id)
            .order_by(TicketTriage.created_at.desc(), TicketTriage.id.desc())
            .limit(1)
        )
    ).scalar_one_or_none()


def _triage_matches(triage: TicketTriage, ticket: ServiceTicket) -> bool:
    return triage.category == ticket.category and triage.suggested_priority == ticket.priority


def _triage_read(triage: TicketTriage, ticket: ServiceTicket) -> TicketTriageRead:
    return TicketTriageRead(
        id=triage.id,
        source=triage.source,
        category=triage.category,
        urgency=triage.urgency,
        suggested_priority=triage.suggested_priority,
        summary=triage.summary,
        confidence=float(triage.confidence),
        symptoms=list(triage.symptoms),
        safety_terms=list(triage.safety_terms),
        needs_review=triage.needs_review,
        model=triage.model,
        prompt_version=triage.prompt_version,
        fallback_reason=triage.fallback_reason,
        matches_ticket=_triage_matches(triage, ticket),
        created_at=triage.created_at,
    )


def _list_item(
    ticket: ServiceTicket,
    customer_name: str,
    product_name: str | None,
    assignee_name: str | None,
    now: datetime,
) -> TicketListItem:
    return TicketListItem(
        id=ticket.id,
        ticket_number=ticket.ticket_number,
        subject=ticket.subject,
        category=ticket.category,
        priority=ticket.priority,
        status=ticket.status,
        channel=ticket.channel,
        customer_id=ticket.customer_id,
        customer_name=customer_name,
        asset_id=ticket.asset_id,
        product_name=product_name,
        assigned_to=ticket.assigned_to,
        assignee_name=assignee_name,
        warranty_status=ticket.warranty_status,
        sla_due_at=ticket.sla_due_at,
        sla_state=sla_state(
            ticket.status,
            ticket.sla_due_at,
            resolved_at=ticket.resolved_at,
            closed_at=ticket.closed_at,
            now=now,
        ),
        created_at=ticket.created_at,
    )


async def get_ticket(
    session: AsyncSession, principal: Principal, ticket_id: uuid.UUID
) -> TicketDetail:
    async with session.begin():
        ticket = await _load(session, principal, ticket_id)
        return await _detail(session, principal, ticket)


@dataclass(frozen=True, slots=True)
class TicketFilters:
    q: str | None = None
    status: str = "open"
    priority: str | None = None
    assigned_to_me: bool = False
    breaching: bool = False
    customer_id: uuid.UUID | None = None
    asset_id: uuid.UUID | None = None
    sort: str = "sla_due_at"
    descending: bool = False
    page: int = 1
    page_size: int = 20


async def list_tickets(
    session: AsyncSession, principal: Principal, filters: TicketFilters
) -> tuple[list[TicketListItem], int]:
    now = utcnow()
    assignee = aliased(User)
    query: Select[Any] = (
        select(ServiceTicket, Customer.full_name, Product.name, assignee.full_name)
        .join(Customer, Customer.id == ServiceTicket.customer_id)
        .outerjoin(InstalledAsset, InstalledAsset.id == ServiceTicket.asset_id)
        .outerjoin(Product, Product.id == InstalledAsset.product_id)
        .outerjoin(assignee, assignee.id == ServiceTicket.assigned_to)
    )
    query = policies.scope_tickets(query, principal)
    open_values = [s.value for s in OPEN_TICKET_STATUSES]
    if filters.status == "open":
        query = query.where(ServiceTicket.status.in_(open_values))
    elif filters.status == "unassigned":
        query = query.where(ServiceTicket.status == TicketStatus.OPEN.value)
    elif filters.status != "all":
        query = query.where(ServiceTicket.status == filters.status)
    if filters.priority is not None:
        query = query.where(ServiceTicket.priority == filters.priority)
    if filters.assigned_to_me:
        query = query.where(ServiceTicket.assigned_to == principal.user_id)
    if filters.breaching:
        query = query.where(ServiceTicket.status.in_(open_values), ServiceTicket.sla_due_at < now)
    if filters.customer_id is not None:
        query = query.where(ServiceTicket.customer_id == filters.customer_id)
    if filters.asset_id is not None:
        query = query.where(ServiceTicket.asset_id == filters.asset_id)
    pattern = like_pattern(filters.q) if filters.q else None
    if pattern is not None:
        matches: list[ColumnElement[bool]] = [
            ServiceTicket.ticket_number.ilike(pattern, escape="\\"),
            ServiceTicket.subject.ilike(pattern, escape="\\"),
            Customer.full_name.ilike(pattern, escape="\\"),
            Product.name.ilike(pattern, escape="\\"),
        ]
        query = query.where(or_(*matches))
    priority_rank = case(
        {"p1": 1, "p2": 2, "p3": 3, "p4": 4}, value=ServiceTicket.priority, else_=5
    )
    columns: dict[str, Any] = {
        "sla_due_at": ServiceTicket.sla_due_at,
        "created_at": ServiceTicket.created_at,
        "priority": priority_rank,
    }
    column = columns[filters.sort]
    ordered = column.desc() if filters.descending else column.asc()
    async with session.begin():
        total = (
            await session.execute(select(func.count()).select_from(query.subquery()))
        ).scalar_one()
        rows = (
            await session.execute(
                query.order_by(ordered, ServiceTicket.sla_due_at, ServiceTicket.ticket_number)
                .offset((filters.page - 1) * filters.page_size)
                .limit(filters.page_size)
            )
        ).all()
    items = [
        _list_item(ticket, customer_name, product_name, assignee_name, now)
        for ticket, customer_name, product_name, assignee_name in rows
    ]
    return items, int(total)


# ------------------------------------------------------------------ raising a ticket


async def create_ticket(
    session: AsyncSession, principal: Principal, payload: TicketCreate
) -> TicketDetail:
    if principal.is_customer:
        if payload.customer_id not in (None, principal.customer_id):
            raise PermissionDeniedError("You can raise tickets for yourself only.")
        if payload.priority is not None or payload.channel is not None:
            raise BusinessRuleError(
                "Priority and channel are set by our team.", code="FIELD_NOT_ALLOWED"
            )
        if principal.customer_id is None:
            raise PermissionDeniedError("This account is not linked to a customer.")
        customer_id = principal.customer_id
        channel = "portal"
    else:
        if payload.customer_id is None:
            raise BusinessRuleError(
                "Choose the customer.",
                code="CUSTOMER_REQUIRED",
                errors=[FieldError(field="customer_id", message="Choose the customer.")],
            )
        customer_id = payload.customer_id
        channel = payload.channel or "staff"
    async with session.begin():
        customer = (
            await session.execute(
                select(Customer).where(
                    Customer.id == customer_id,
                    Customer.organization_id == principal.organization_id,
                    Customer.anonymized_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if customer is None:
            raise NotFoundError("Customer not found.")
        warranty_status = "unknown"
        if payload.asset_id is not None:
            brief = await fieldservice.asset_brief(
                session, principal.organization_id, payload.asset_id, today_ist()
            )
            if brief is None or brief.customer_id != customer.id:
                raise BusinessRuleError(
                    "That product is not registered to this customer.",
                    code="ASSET_NOT_FOUND",
                    errors=[FieldError(field="asset_id", message="Not this customer's product.")],
                )
            warranty_status = brief.warranty_status
        default_priority = payload.priority or DEFAULT_PRIORITY[payload.category]
        # The safety rule (not AI): hazard words raise an automatic priority to P1.
        hazards = safety_terms(f"{payload.subject}\n{payload.description}")
        escalated = bool(hazards) and payload.priority is None and default_priority != "p1"
        priority = "p1" if escalated else default_priority
        now = utcnow()
        ticket = ServiceTicket(
            organization_id=principal.organization_id,
            ticket_number=await next_document_number(session, principal.organization_id, "ticket"),
            customer_id=customer.id,
            asset_id=payload.asset_id,
            channel=channel,
            category=payload.category,
            subject=payload.subject,
            description=payload.description,
            priority=priority,
            warranty_status=warranty_status,
            is_chargeable=warranty_status == "out_of_warranty",
            sla_due_at=sla_due(now, priority, await _settings(session, principal.organization_id)),
            created_by=principal.user_id,
            # the SLA clock starts exactly when the ticket is raised
            created_at=now,
        )
        session.add(ticket)
        await session.flush()
        _event(session, ticket, principal, "created", to_value=default_priority)
        if escalated:
            session.add(
                TicketEvent(
                    ticket_id=ticket.id,
                    event_type="priority_change",
                    from_value=default_priority,
                    to_value=priority,
                    body=f"Safety words found ({', '.join(hazards)}): raised to P1 automatically.",
                    actor_id=None,
                )
            )
        await _tell_staff(
            session,
            ticket,
            principal,
            "ticket_created",
            f"New ticket {ticket.ticket_number} ({priority.upper()})",
            f"{customer.full_name}: {ticket.subject}",
        )
        if not principal.is_customer:
            await _tell_customer(
                session,
                ticket,
                principal,
                "ticket_created",
                f"We logged your request {ticket.ticket_number}",
                ticket.subject,
            )
        if customer.email:
            engagement.enqueue_email(
                session,
                principal.organization_id,
                recipient=customer.email,
                template="ticket_created",
                payload={
                    "customer_name": customer.full_name,
                    "ticket_number": ticket.ticket_number,
                    "subject": ticket.subject,
                    "path": _link(ticket),
                },
            )
        audit.record(
            session,
            organization_id=principal.organization_id,
            action="ticket.created",
            entity_type="ticket",
            entity_id=ticket.id,
            actor=principal,
            after={
                "number": ticket.ticket_number,
                "priority": priority,
                "warranty": warranty_status,
                "channel": channel,
            },
        )
        await session.flush()
        ticket_id = ticket.id
    return await get_ticket(session, principal, ticket_id)


# ------------------------------------------------------------------ workflow


def _require_work(principal: Principal, ticket: ServiceTicket) -> None:
    if not policies.can_work(principal, ticket):
        raise ConflictError(
            "Only the technician assigned to this ticket can do that.", code="NOT_ASSIGNEE"
        )


async def assign(
    session: AsyncSession, principal: Principal, ticket_id: uuid.UUID, technician_id: uuid.UUID
) -> TicketDetail:
    async with session.begin():
        ticket = await _load(session, principal, ticket_id, lock=True)
        if ticket.status not in OPEN_TICKET_STATUSES:
            raise ConflictError("Only open tickets can be assigned.", code="INVALID_STATE")
        technician = await fieldservice.active_technician(
            session, principal.organization_id, technician_id
        )
        if technician is None:
            raise BusinessRuleError(
                "Choose an active technician.",
                code="INVALID_TECHNICIAN",
                errors=[FieldError(field="technician_id", message="Not an active technician.")],
            )
        if ticket.assigned_to == technician.id:
            return await _detail(session, principal, ticket)
        before = ticket.assigned_to
        before_name = None
        if before is not None:
            before_name = (
                await session.execute(select(User.full_name).where(User.id == before))
            ).scalar_one_or_none()
        ticket.assigned_to = technician.id
        if ticket.status == TicketStatus.OPEN.value:
            ticket.status = TicketStatus.ASSIGNED.value
        ticket.version += 1
        _responded(ticket, principal)
        _event(
            session,
            ticket,
            principal,
            "assignment",
            from_value=before_name,
            to_value=technician.full_name,
        )
        await engagement.notify_users(
            session,
            ticket.organization_id,
            [technician.id] if technician.id != principal.user_id else [],
            NotificationContent(
                kind="ticket_assigned",
                title=(
                    f"Ticket {ticket.ticket_number} assigned to you ({ticket.priority.upper()})"
                ),
                body=ticket.subject,
                link=_link(ticket),
                entity_type="ticket",
                entity_id=ticket.id,
            ),
        )
        await _tell_customer(
            session,
            ticket,
            principal,
            "ticket_updated",
            f"{technician.full_name} is looking after {ticket.ticket_number}",
        )
        audit.record(
            session,
            organization_id=ticket.organization_id,
            action="ticket.assigned",
            entity_type="ticket",
            entity_id=ticket.id,
            actor=principal,
            before={"assigned_to": before},
            after={"assigned_to": technician.id},
        )
        await session.flush()
    return await get_ticket(session, principal, ticket_id)


async def _move(
    session: AsyncSession,
    principal: Principal,
    ticket_id: uuid.UUID,
    target: TicketStatus,
    *,
    body: str | None,
    tell_customer: str | None,
) -> None:
    """Common status change for the assignee's work steps."""
    ticket = await _load(session, principal, ticket_id, lock=True)
    _require_work(principal, ticket)
    ensure_ticket_transition(ticket.status, target)
    before = ticket.status
    ticket.status = target.value
    ticket.version += 1
    _responded(ticket, principal)
    _event(
        session,
        ticket,
        principal,
        "status_change",
        from_value=before,
        to_value=target.value,
        body=body,
    )
    if tell_customer:
        await _tell_customer(session, ticket, principal, "ticket_updated", tell_customer, body)
    await session.flush()


async def start(session: AsyncSession, principal: Principal, ticket_id: uuid.UUID) -> TicketDetail:
    async with session.begin():
        await _move(
            session,
            principal,
            ticket_id,
            TicketStatus.IN_PROGRESS,
            body=None,
            tell_customer="Work has started on your request",
        )
    return await get_ticket(session, principal, ticket_id)


async def hold(
    session: AsyncSession, principal: Principal, ticket_id: uuid.UUID, reason: str
) -> TicketDetail:
    async with session.begin():
        await _move(
            session,
            principal,
            ticket_id,
            TicketStatus.ON_HOLD,
            body=reason,
            tell_customer="Your request is on hold",
        )
    return await get_ticket(session, principal, ticket_id)


async def resume(session: AsyncSession, principal: Principal, ticket_id: uuid.UUID) -> TicketDetail:
    async with session.begin():
        await _move(
            session,
            principal,
            ticket_id,
            TicketStatus.IN_PROGRESS,
            body=None,
            tell_customer="Work on your request has resumed",
        )
    return await get_ticket(session, principal, ticket_id)


async def resolve(
    session: AsyncSession, principal: Principal, ticket_id: uuid.UUID, notes: str
) -> TicketDetail:
    async with session.begin():
        ticket = await _load(session, principal, ticket_id, lock=True)
        _require_work(principal, ticket)
        ensure_ticket_transition(ticket.status, TicketStatus.RESOLVED)
        ticket.status = TicketStatus.RESOLVED.value
        ticket.resolved_at = utcnow()
        ticket.resolution_notes = notes
        ticket.version += 1
        _event(
            session,
            ticket,
            principal,
            "status_change",
            from_value=TicketStatus.IN_PROGRESS.value,
            to_value=ticket.status,
            body=notes,
        )
        customer = await _tell_customer(
            session,
            ticket,
            principal,
            "ticket_resolved",
            f"{ticket.ticket_number} is resolved",
            "Please confirm it is fixed, or reopen it if the problem is still there.",
        )
        if customer.email:
            engagement.enqueue_email(
                session,
                ticket.organization_id,
                recipient=customer.email,
                template="ticket_resolved",
                payload={
                    "customer_name": customer.full_name,
                    "ticket_number": ticket.ticket_number,
                    "resolution": notes,
                    "path": _link(ticket),
                },
            )
        audit.record(
            session,
            organization_id=ticket.organization_id,
            action="ticket.resolved",
            entity_type="ticket",
            entity_id=ticket.id,
            actor=principal,
            after={"notes": notes},
        )
        await session.flush()
    return await get_ticket(session, principal, ticket_id)


async def close(
    session: AsyncSession, principal: Principal, ticket_id: uuid.UUID, notes: str | None
) -> TicketDetail:
    """Admin: close a resolved ticket, or close an open/assigned one that needs no work
    (duplicate, withdrawn) with a note."""
    async with session.begin():
        ticket = await _load(session, principal, ticket_id, lock=True)
        ensure_ticket_transition(ticket.status, TicketStatus.CLOSED)
        if ticket.status != TicketStatus.RESOLVED.value and not notes:
            raise BusinessRuleError(
                "Say why the ticket is closed without a fix (e.g. duplicate).",
                code="CLOSE_REASON_REQUIRED",
                errors=[FieldError(field="notes", message="Give a reason.")],
            )
        await _finish(session, principal, ticket, notes)
    return await get_ticket(session, principal, ticket_id)


async def confirm(
    session: AsyncSession, principal: Principal, ticket_id: uuid.UUID
) -> TicketDetail:
    """The customer confirms the fix: the ticket closes."""
    async with session.begin():
        ticket = await _load(session, principal, ticket_id, lock=True)
        if not policies.owns(principal, ticket):
            raise PermissionDeniedError("Only the customer can confirm the fix.")
        if ticket.status != TicketStatus.RESOLVED.value:
            raise ConflictError("Only a resolved ticket can be confirmed.", code="INVALID_STATE")
        await _finish(session, principal, ticket, None)
    return await get_ticket(session, principal, ticket_id)


async def _finish(
    session: AsyncSession, principal: Principal, ticket: ServiceTicket, notes: str | None
) -> None:
    before = ticket.status
    ticket.status = TicketStatus.CLOSED.value
    ticket.closed_at = utcnow()
    if before != TicketStatus.RESOLVED.value:
        ticket.resolution_notes = notes
    ticket.version += 1
    _responded(ticket, principal)
    _event(
        session,
        ticket,
        principal,
        "status_change",
        from_value=before,
        to_value=ticket.status,
        body=notes,
    )
    if principal.is_customer:
        await _tell_staff(
            session,
            ticket,
            principal,
            "ticket_updated",
            f"Customer confirmed the fix for {ticket.ticket_number}",
        )
    else:
        await _tell_customer(
            session, ticket, principal, "ticket_updated", f"{ticket.ticket_number} is closed", notes
        )
    audit.record(
        session,
        organization_id=ticket.organization_id,
        action="ticket.closed",
        entity_type="ticket",
        entity_id=ticket.id,
        actor=principal,
        before={"status": before},
        after={"status": ticket.status, "notes": notes},
    )
    await session.flush()


async def reopen(
    session: AsyncSession, principal: Principal, ticket_id: uuid.UUID, reason: str
) -> TicketDetail:
    """The problem is back: the ticket returns to its technician. The original SLA
    deadline stays (it measures the whole request, not the latest attempt)."""
    async with session.begin():
        ticket = await _load(session, principal, ticket_id, lock=True)
        if not (policies.owns(principal, ticket) or principal.can("ticket:assign")):
            raise PermissionDeniedError("Only the customer or an admin can reopen a ticket.")
        ensure_ticket_transition(ticket.status, TicketStatus.ASSIGNED)
        ticket.status = TicketStatus.ASSIGNED.value
        ticket.resolved_at = None
        ticket.resolution_notes = None
        ticket.version += 1
        _event(
            session,
            ticket,
            principal,
            "status_change",
            from_value=TicketStatus.RESOLVED.value,
            to_value=ticket.status,
            body=reason,
        )
        await _tell_staff(
            session,
            ticket,
            principal,
            "ticket_updated",
            f"{ticket.ticket_number} was reopened",
            reason,
            admins_too=True,
        )
        audit.record(
            session,
            organization_id=ticket.organization_id,
            action="ticket.reopened",
            entity_type="ticket",
            entity_id=ticket.id,
            actor=principal,
            after={"reason": reason},
        )
        await session.flush()
    return await get_ticket(session, principal, ticket_id)


async def comment(
    session: AsyncSession, principal: Principal, ticket_id: uuid.UUID, payload: CommentRequest
) -> TicketDetail:
    if payload.internal and principal.is_customer:
        raise PermissionDeniedError("Internal notes are for staff.")
    async with session.begin():
        ticket = await _load(session, principal, ticket_id, lock=True)
        if ticket.status == TicketStatus.CLOSED.value:
            raise ConflictError("This ticket is closed.", code="TICKET_CLOSED")
        _event(
            session,
            ticket,
            principal,
            "internal_note" if payload.internal else "comment",
            body=payload.body,
            internal=payload.internal,
        )
        if not payload.internal:
            _responded(ticket, principal)
        ticket.version += 1
        preview = payload.body[:140]
        if payload.internal:
            await _tell_staff(
                session,
                ticket,
                principal,
                "ticket_comment",
                f"Internal note on {ticket.ticket_number}",
                preview,
                admins_if_unassigned=False,
            )
        elif principal.is_customer:
            await _tell_staff(
                session,
                ticket,
                principal,
                "ticket_comment",
                f"Customer replied on {ticket.ticket_number}",
                preview,
            )
        else:
            await _tell_customer(
                session,
                ticket,
                principal,
                "ticket_comment",
                f"New reply on {ticket.ticket_number}",
                preview,
            )
            if ticket.assigned_to != principal.user_id:
                await _tell_staff(
                    session,
                    ticket,
                    principal,
                    "ticket_comment",
                    f"Reply on {ticket.ticket_number}",
                    preview,
                    admins_if_unassigned=False,
                )
        await session.flush()
    return await get_ticket(session, principal, ticket_id)


async def record_part(
    session: AsyncSession, principal: Principal, ticket_id: uuid.UUID, payload: PartRequest
) -> TicketDetail:
    """A part used on the job: taken out of stock now, priced at today's catalogue price,
    chargeable when the ticket is."""
    async with session.begin():
        ticket = await _load(session, principal, ticket_id, lock=True)
        _require_work(principal, ticket)
        if ticket.status != TicketStatus.IN_PROGRESS.value:
            raise ConflictError(
                "Record parts while the ticket is in progress.", code="INVALID_STATE"
            )
        product = (
            await session.execute(
                select(Product).where(
                    Product.id == payload.product_id,
                    Product.organization_id == principal.organization_id,
                    Product.archived_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if product is None or not product.is_stocked:
            raise BusinessRuleError(
                "Choose a stocked product.",
                code="PRODUCT_UNAVAILABLE",
                errors=[FieldError(field="product_id", message="Not a stock item.")],
            )
        movement = await inventory.issue_for_ticket(
            session,
            principal.organization_id,
            product.id,
            payload.quantity,
            ticket_id=ticket.id,
            actor_id=principal.user_id,
        )
        session.add(
            TicketPart(
                organization_id=principal.organization_id,
                ticket_id=ticket.id,
                product_id=product.id,
                sku_snapshot=product.sku,
                description_snapshot=product.name,
                quantity=payload.quantity,
                unit_price=product.current_price,
                chargeable=ticket.is_chargeable,
                stock_movement_id=movement.id,
                recorded_by=principal.user_id,
            )
        )
        ticket.version += 1
        _event(
            session,
            ticket,
            principal,
            "part_used",
            to_value=product.sku,
            body=f"{payload.quantity} x {product.name}",
        )
        audit.record(
            session,
            organization_id=principal.organization_id,
            action="ticket.part_used",
            entity_type="ticket",
            entity_id=ticket.id,
            actor=principal,
            after={"sku": product.sku, "quantity": payload.quantity},
        )
        await session.flush()
    return await get_ticket(session, principal, ticket_id)


async def update_ticket(
    session: AsyncSession, principal: Principal, ticket_id: uuid.UUID, payload: TicketUpdate
) -> TicketDetail:
    changes = payload.model_dump(exclude_unset=True, exclude={"version"})
    async with session.begin():
        ticket = await _load(session, principal, ticket_id, lock=True)
        if ticket.status == TicketStatus.CLOSED.value:
            raise ConflictError("This ticket is closed.", code="TICKET_CLOSED")
        if ticket.version != payload.version:
            raise ConflictError(
                "Someone else changed this ticket. Reload and try again.",
                code="VERSION_CONFLICT",
            )
        if "priority" in changes and payload.priority and payload.priority != ticket.priority:
            await _change_priority(session, principal, ticket, payload.priority)
        if "category" in changes and payload.category and payload.category != ticket.category:
            _change_category(session, principal, ticket, payload.category)
        chargeable = changes.get("is_chargeable", ticket.is_chargeable)
        charge = changes.get("charge_amount", ticket.charge_amount)
        if charge is not None and charge < 0:
            raise BusinessRuleError("The charge cannot be negative.", code="CHARGE_INVALID")
        if not chargeable:
            charge = None  # goodwill: nothing to charge
        if (chargeable, charge) != (ticket.is_chargeable, ticket.charge_amount):
            before_charge = (
                f"{'chargeable' if ticket.is_chargeable else 'free'} "
                f"{ticket.charge_amount if ticket.charge_amount is not None else ''}"
            ).strip()
            ticket.is_chargeable = bool(chargeable)
            ticket.charge_amount = charge
            _event(
                session,
                ticket,
                principal,
                "charge_change",
                from_value=before_charge,
                to_value=(
                    f"{'chargeable' if chargeable else 'free'} "
                    f"{charge if charge is not None else ''}"
                ).strip(),
            )
        ticket.version += 1
        audit.record(
            session,
            organization_id=ticket.organization_id,
            action="ticket.updated",
            entity_type="ticket",
            entity_id=ticket.id,
            actor=principal,
            after={k: str(v) for k, v in changes.items()},
        )
        await session.flush()
    return await get_ticket(session, principal, ticket_id)


async def _change_priority(
    session: AsyncSession, principal: Principal, ticket: ServiceTicket, priority: str
) -> None:
    """New priority; the deadline is recalculated from when the ticket was raised."""
    before = ticket.priority
    ticket.priority = priority
    ticket.sla_due_at = sla_due(
        ticket.created_at, priority, await _settings(session, principal.organization_id)
    )
    _event(session, ticket, principal, "priority_change", from_value=before, to_value=priority)


def _change_category(
    session: AsyncSession, principal: Principal, ticket: ServiceTicket, category: str
) -> None:
    before = ticket.category
    ticket.category = category
    _event(session, ticket, principal, "category_change", from_value=before, to_value=category)


async def ensure_triage_allowed(
    session: AsyncSession, principal: Principal, ticket_id: uuid.UUID
) -> uuid.UUID:
    """Before re-running triage: the ticket exists for this admin and is not closed."""
    async with session.begin():
        ticket = await _load(session, principal, ticket_id)
        if ticket.status == TicketStatus.CLOSED.value:
            raise ConflictError("This ticket is closed.", code="TICKET_CLOSED")
        return ticket.organization_id


async def apply_triage(
    session: AsyncSession, principal: Principal, ticket_id: uuid.UUID, payload: TriageApply
) -> TicketDetail:
    """Take the current suggestion's category and priority (admins). The decision is kept on
    the timeline, so overrides and acceptances can be counted later."""
    async with session.begin():
        ticket = await _load(session, principal, ticket_id, lock=True)
        if ticket.status == TicketStatus.CLOSED.value:
            raise ConflictError("This ticket is closed.", code="TICKET_CLOSED")
        if ticket.version != payload.version:
            raise ConflictError(
                "Someone else changed this ticket. Reload and try again.",
                code="VERSION_CONFLICT",
            )
        triage = await _latest_triage(session, ticket.id)
        if triage is None:
            raise NotFoundError("There is no suggestion for this ticket.", code="NO_TRIAGE")
        if _triage_matches(triage, ticket):
            raise ConflictError("The ticket already matches the suggestion.", code="NO_CHANGE")
        if triage.category != ticket.category:
            _change_category(session, principal, ticket, triage.category)
        if triage.suggested_priority != ticket.priority:
            await _change_priority(session, principal, ticket, triage.suggested_priority)
        _event(
            session,
            ticket,
            principal,
            "triage_applied",
            to_value=triage.source,
            body=f"Applied the {'AI' if triage.source == 'llm' else 'rule-based'} suggestion.",
            internal=True,
        )
        _responded(ticket, principal)
        ticket.version += 1
        audit.record(
            session,
            organization_id=ticket.organization_id,
            action="ticket.triage_applied",
            entity_type="ticket",
            entity_id=ticket.id,
            actor=principal,
            after={
                "triage_id": str(triage.id),
                "category": ticket.category,
                "priority": ticket.priority,
            },
        )
        await session.flush()
    return await get_ticket(session, principal, ticket_id)


async def book_visit(
    session: AsyncSession, principal: Principal, ticket_id: uuid.UUID, payload: VisitCreate
) -> TicketDetail:
    """Book a service visit for the ticket at the product's site (or the given address)."""
    try:
        async with session.begin():
            ticket = await _load(session, principal, ticket_id, lock=True)
            if ticket.status not in OPEN_TICKET_STATUSES:
                raise ConflictError(
                    "Visits can be booked for open tickets only.", code="INVALID_STATE"
                )
            _, has_open = await fieldservice.ticket_visits(session, principal, ticket.id)
            if has_open:
                raise ConflictError(
                    "A service visit is already booked for this ticket.",
                    code="VISIT_ALREADY_BOOKED",
                )
            address = payload.site_address
            if address is None and ticket.asset_id is not None:
                address = (
                    await session.execute(
                        select(InstalledAsset.site_address).where(
                            InstalledAsset.id == ticket.asset_id
                        )
                    )
                ).scalar_one()
            if address is None:
                raise BusinessRuleError(
                    "Enter the address for the visit.",
                    code="SITE_ADDRESS_REQUIRED",
                    errors=[FieldError(field="site_address", message="Enter the address.")],
                )
            visit = await fieldservice.book_visit(
                session,
                principal,
                fieldservice.VisitRequest(
                    type=VisitType.SERVICE,
                    customer_id=ticket.customer_id,
                    site_address=address,
                    contact_phone=payload.contact_phone,
                    instructions=payload.instructions,
                    scheduled_start=payload.scheduled_start,
                    scheduled_end=payload.scheduled_end,
                    technician_ids=list(payload.technician_ids),
                    label=f"Service visit for {ticket.ticket_number}",
                    ticket_id=ticket.id,
                ),
            )
            ticket.version += 1
            _responded(ticket, principal)
            _event(
                session,
                ticket,
                principal,
                "visit_booked",
                to_value=visit.appointment_number,
                body=fieldservice.describe_window(visit),
            )
            await session.flush()
    except IntegrityError as exc:
        translated = fieldservice.translate_conflict(exc)
        if translated is None:
            raise
        raise translated from exc
    return await get_ticket(session, principal, ticket_id)
