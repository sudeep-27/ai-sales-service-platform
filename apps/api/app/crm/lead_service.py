"""Leads: creation (with customer matching), assignment, status rules, interaction history,
follow-ups, notes and conversion tracking.

Every change writes a `lead_activities` row (the lead's history) and touches
`last_activity_at`; contact activities also set `last_contact_at`, which feeds the
rule-based priority score (app/ai/leadscore/rules.py).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, Literal

from sqlalchemy import Select, and_, case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.ai.leadscore.rules import (
    RULES_VERSION,
    LeadFacts,
    band_for,
    score_expression,
    score_lead,
)
from app.audit import service as audit
from app.catalog.models import Category
from app.core.errors import (
    BusinessRuleError,
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
)
from app.core.search import like_pattern
from app.core.timeutil import IST, utcnow
from app.crm import lead_policies as policies
from app.crm.lead_schemas import (
    NULLABLE_LEAD_FIELDS,
    ActivityCreate,
    ActivityRead,
    Assignee,
    LeadBrief,
    LeadCreate,
    LeadDetail,
    LeadListItem,
    LeadSummary,
    LeadUpdate,
    LinkedQuotation,
    ScoreReason,
    StageCount,
    StatusChange,
    TeamRow,
    WeekCount,
)
from app.crm.lead_states import LABELS, OPEN_STATUSES, LeadStatus, ensure_transition
from app.crm.models import Customer, Lead, LeadActivity
from app.engagement.service import NotificationContent, notify_users
from app.identity.models import Role, User, UserRole
from app.identity.permissions import RoleName
from app.identity.principal import Principal
from app.sales.models import Order, Quotation
from app.tenancy.numbering import next_document_number

CONTACT_TYPES = frozenset({"call", "visit", "whatsapp", "email"})
OPEN_VALUES = [s.value for s in OPEN_STATUSES]
SELLING_ROLES = (RoleName.ADMIN.value, RoleName.SALES_EXECUTIVE.value)
STATUS_ORDER = {s.value: i for i, s in enumerate(LeadStatus)}
Assignee_ = aliased(User, name="assignee")


# ------------------------------------------------------------------ helpers


def _start_of_today(now: datetime) -> datetime:
    local = now.astimezone(IST)
    return local.replace(hour=0, minute=0, second=0, microsecond=0)


def _check_follow_up(value: datetime, now: datetime) -> None:
    if value < _start_of_today(now):
        raise BusinessRuleError(
            "The follow-up date cannot be in the past.", code="FOLLOW_UP_IN_PAST"
        )
    if value > now + timedelta(days=366):
        raise BusinessRuleError(
            "Schedule follow-ups within the next year.", code="FOLLOW_UP_TOO_FAR"
        )


def _activity(
    session: AsyncSession,
    lead: Lead,
    kind: str,
    summary: str,
    *,
    actor_id: uuid.UUID | None,
    outcome: str | None = None,
    now: datetime | None = None,
) -> None:
    when = now or utcnow()
    session.add(
        LeadActivity(
            lead_id=lead.id,
            type=kind,
            summary=summary[:500],
            outcome=outcome,
            occurred_at=when,
            created_by=actor_id,
        )
    )
    lead.last_activity_at = when
    if kind in CONTACT_TYPES:
        lead.last_contact_at = when


async def _category_id(session: AsyncSession, organization_id: uuid.UUID, slug: str) -> uuid.UUID:
    category_id = (
        await session.execute(
            select(Category.id).where(
                Category.organization_id == organization_id, Category.slug == slug
            )
        )
    ).scalar_one_or_none()
    if category_id is None:
        raise BusinessRuleError("Unknown product category.", code="CATEGORY_NOT_FOUND")
    return category_id


async def _eligible_owner(
    session: AsyncSession, organization_id: uuid.UUID, user_id: uuid.UUID
) -> User:
    user = (
        await session.execute(
            select(User)
            .join(UserRole, UserRole.user_id == User.id)
            .join(Role, Role.id == UserRole.role_id)
            .where(
                User.id == user_id,
                User.organization_id == organization_id,
                User.is_active.is_(True),
                Role.name.in_(SELLING_ROLES),
            )
        )
    ).scalar_one_or_none()
    if user is None:
        raise BusinessRuleError(
            "Leads can only be assigned to active admins or sales executives.",
            code="INVALID_ASSIGNEE",
        )
    return user


async def _lock_lead(session: AsyncSession, principal: Principal, lead_id: uuid.UUID) -> Lead:
    lead: Lead | None = (
        await session.execute(
            policies.scope_leads(
                select(Lead).where(Lead.id == lead_id), principal
            ).with_for_update()
        )
    ).scalar_one_or_none()
    if lead is None:
        raise NotFoundError("Lead not found.")
    return lead


async def _find_or_create_customer(
    session: AsyncSession, principal: Principal, payload: LeadCreate
) -> Customer:
    """Reuse the customer with this phone (or email); otherwise create one."""
    base = select(Customer).where(
        Customer.organization_id == principal.organization_id, Customer.anonymized_at.is_(None)
    )
    customer = (
        await session.execute(base.where(Customer.phone == payload.phone))
    ).scalar_one_or_none()
    if customer is None and payload.email:
        customer = (
            await session.execute(base.where(Customer.email == payload.email))
        ).scalar_one_or_none()
    if customer is not None:
        return customer
    customer = Customer(
        organization_id=principal.organization_id,
        full_name=payload.customer_name,
        phone=payload.phone,
        email=payload.email,
    )
    session.add(customer)
    await session.flush()
    audit.record(
        session,
        organization_id=principal.organization_id,
        action="customer.created",
        entity_type="customer",
        entity_id=customer.id,
        actor=principal,
        after={"via": "lead"},
    )
    return customer


# ------------------------------------------------------------------ reading


@dataclass(frozen=True, slots=True)
class LeadFilters:
    q: str | None = None
    status: str = "open"
    category: str | None = None
    owner: str = "all"
    overdue: bool = False
    sort: str = "score"
    descending: bool = True
    page: int = 1
    page_size: int = 20


def _base_query(principal: Principal, now: datetime) -> Select[Any]:
    score = score_expression(Lead, now).label("score")
    query = (
        select(
            Lead,
            Customer.full_name,
            Customer.phone,
            Customer.email,
            Category.slug,
            Category.name,
            Assignee_.full_name,
            score,
        )
        .join(Customer, Customer.id == Lead.customer_id)
        .outerjoin(Category, Category.id == Lead.category_id)
        .outerjoin(Assignee_, Assignee_.id == Lead.assigned_to)
    )
    return policies.scope_leads(query, principal)


def _item(row: Any) -> LeadListItem:
    lead, customer_name, phone, email, cat_slug, cat_name, assignee, score = row
    return LeadListItem(
        id=lead.id,
        lead_number=lead.lead_number,
        customer_id=lead.customer_id,
        customer_name=customer_name,
        phone=phone,
        email=email,
        city=lead.city,
        category_slug=cat_slug,
        category_name=cat_name,
        source=lead.source,
        status=lead.status,
        lost_reason=lead.lost_reason,
        assigned_to=lead.assigned_to,
        assigned_to_name=assignee,
        estimated_value=lead.estimated_value,
        next_follow_up_at=lead.next_follow_up_at,
        requirements_complete=lead.requirements_complete,
        notes=lead.notes,
        created_at=lead.created_at,
        last_activity_at=lead.last_activity_at,
        last_contact_at=lead.last_contact_at,
        closed_at=lead.closed_at,
        converted_order_id=lead.converted_order_id,
        score=int(score),
        band=band_for(int(score)),
        version=lead.version,
    )


def _apply_filters(
    query: Select[Any], filters: LeadFilters, principal: Principal, now: datetime
) -> Select[Any]:
    if filters.status == "open":
        query = query.where(Lead.status.in_(OPEN_VALUES))
    elif filters.status != "all":
        query = query.where(Lead.status == filters.status)
    if filters.category:
        query = query.where(Category.slug == filters.category)
    if filters.owner == "me":
        query = query.where(Lead.assigned_to == principal.user_id)
    elif filters.owner == "unassigned":
        query = query.where(Lead.assigned_to.is_(None))
    elif filters.owner != "all":
        try:
            query = query.where(Lead.assigned_to == uuid.UUID(filters.owner))
        except ValueError as exc:
            raise BusinessRuleError("Unknown owner filter.", code="INVALID_FILTER") from exc
    if filters.overdue:
        query = query.where(Lead.status.in_(OPEN_VALUES), Lead.next_follow_up_at < now)
    pattern = like_pattern(filters.q or "")
    if pattern:
        conditions = [
            Customer.full_name.ilike(pattern, escape="\\"),
            Lead.lead_number.ilike(pattern, escape="\\"),
            Lead.city.ilike(pattern, escape="\\"),
            Customer.email.ilike(pattern, escape="\\"),
        ]
        digits = "".join(ch for ch in (filters.q or "") if ch.isdigit())
        if len(digits) >= 4:
            conditions.append(Customer.phone.like(f"%{digits[:15]}%"))
        query = query.where(or_(*conditions))
    return query


async def list_leads(
    session: AsyncSession, principal: Principal, filters: LeadFilters
) -> tuple[list[LeadListItem], int]:
    now = utcnow()
    async with session.begin():
        query = _apply_filters(_base_query(principal, now), filters, principal, now)
        total = (
            await session.execute(select(func.count()).select_from(query.subquery()))
        ).scalar_one()
        status_rank = case(
            *[(Lead.status == value, rank) for value, rank in STATUS_ORDER.items()], else_=99
        )
        columns: dict[str, Any] = {
            "customer_name": Customer.full_name,
            "status": status_rank,
            "score": score_expression(Lead, now),
            "estimated_value": func.coalesce(Lead.estimated_value, -1),
            "next_follow_up_at": Lead.next_follow_up_at,
            "created_at": Lead.created_at,
        }
        column = columns[filters.sort]
        ordered = column.desc().nulls_last() if filters.descending else column.asc().nulls_last()
        rows = (
            await session.execute(
                query.order_by(ordered, Lead.lead_number)
                .offset((filters.page - 1) * filters.page_size)
                .limit(filters.page_size)
            )
        ).all()
    return [_item(row) for row in rows], int(total)


async def get_lead(session: AsyncSession, principal: Principal, lead_id: uuid.UUID) -> LeadDetail:
    now = utcnow()
    async with session.begin():
        row = (await session.execute(_base_query(principal, now).where(Lead.id == lead_id))).first()
        if row is None:
            raise NotFoundError("Lead not found.")
        lead: Lead = row[0]
        activities = (
            await session.execute(
                select(LeadActivity, User.full_name)
                .outerjoin(User, User.id == LeadActivity.created_by)
                .where(LeadActivity.lead_id == lead.id)
                .order_by(LeadActivity.occurred_at.desc(), LeadActivity.id.desc())
            )
        ).all()
        quotations = (
            await session.execute(
                select(Quotation)
                .where(Quotation.lead_id == lead.id)
                .order_by(Quotation.created_at.desc())
            )
        ).scalars()
        linked = [LinkedQuotation.model_validate(q) for q in quotations]
        order_number = None
        if lead.converted_order_id:
            order_number = (
                await session.execute(
                    select(Order.order_number).where(Order.id == lead.converted_order_id)
                )
            ).scalar_one_or_none()
    score = score_lead(
        LeadFacts(
            source=lead.source,
            status=lead.status,
            estimated_value=lead.estimated_value,
            requirements_complete=lead.requirements_complete,
            created_at=lead.created_at,
            last_activity_at=lead.last_activity_at,
            last_contact_at=lead.last_contact_at,
        ),
        now,
    )
    base = _item(row).model_dump()
    base.update(score=score.score, band=score.band)
    return LeadDetail(
        **base,
        score_reasons=[ScoreReason(label=r.label, points=r.points) for r in score.reasons],
        score_rules_version=RULES_VERSION,
        activities=[
            ActivityRead(
                id=a.id,
                type=a.type,
                summary=a.summary,
                outcome=a.outcome,
                occurred_at=a.occurred_at,
                actor_name=name,
            )
            for a, name in activities
        ],
        quotations=linked,
        converted_order_number=order_number,
    )


async def list_assignees(session: AsyncSession, principal: Principal) -> list[Assignee]:
    async with session.begin():
        rows = (
            await session.execute(
                select(User.id, User.full_name, Role.name)
                .join(UserRole, UserRole.user_id == User.id)
                .join(Role, Role.id == UserRole.role_id)
                .where(
                    User.organization_id == principal.organization_id,
                    User.is_active.is_(True),
                    Role.name.in_(SELLING_ROLES),
                )
                .order_by(User.full_name)
            )
        ).all()
    return [Assignee(id=uid, name=name, role=role) for uid, name, role in rows]


# ------------------------------------------------------------------ writing


async def create_lead(
    session: AsyncSession, principal: Principal, payload: LeadCreate
) -> uuid.UUID:
    now = utcnow()
    _check_follow_up(payload.next_follow_up_at, now)
    async with session.begin():
        assigned_to = payload.assigned_to
        if (
            assigned_to is not None
            and assigned_to != principal.user_id
            and not principal.can("lead:assign")
        ):
            raise PermissionDeniedError(
                "You can assign new leads only to yourself.", code="ASSIGNMENT_NOT_ALLOWED"
            )
        if assigned_to is not None:
            await _eligible_owner(session, principal.organization_id, assigned_to)
        category_id = await _category_id(session, principal.organization_id, payload.category_slug)
        customer = await _find_or_create_customer(session, principal, payload)
        lead = Lead(
            organization_id=principal.organization_id,
            lead_number=await next_document_number(session, principal.organization_id, "lead"),
            customer_id=customer.id,
            category_id=category_id,
            source=payload.source,
            status=LeadStatus.NEW.value,
            assigned_to=assigned_to,
            estimated_value=payload.estimated_value,
            next_follow_up_at=payload.next_follow_up_at,
            city=payload.city,
            notes=payload.notes,
            requirements_complete=payload.requirements_complete,
            created_by=principal.user_id,
            last_activity_at=now,
        )
        session.add(lead)
        await session.flush()
        _activity(session, lead, "created", "Lead created", actor_id=principal.user_id, now=now)
        if assigned_to is not None and assigned_to != principal.user_id:
            await _notify_assignee(session, lead, customer.full_name, assigned_to)
        audit.record(
            session,
            organization_id=principal.organization_id,
            action="lead.created",
            entity_type="lead",
            entity_id=lead.id,
            actor=principal,
            after={"lead_number": lead.lead_number, "assigned_to": assigned_to},
        )
        lead_id = lead.id
    return lead_id


async def update_lead(
    session: AsyncSession, principal: Principal, lead_id: uuid.UUID, payload: LeadUpdate
) -> None:
    changes = payload.model_dump(exclude_unset=True, exclude={"version"})
    for field, value in changes.items():
        if value is None and field not in NULLABLE_LEAD_FIELDS:
            raise BusinessRuleError(f"{field} cannot be empty.", code="FIELD_REQUIRED")
    now = utcnow()
    async with session.begin():
        lead = await _lock_lead(session, principal, lead_id)
        policies.ensure_can_work_on(principal, lead)
        if lead.version != payload.version:
            raise ConflictError(
                "This lead was changed by someone else. Reload and try again.",
                code="VERSION_CONFLICT",
            )
        if lead.status not in OPEN_VALUES:
            raise BusinessRuleError("Closed leads cannot be edited.", code="LEAD_CLOSED")
        if "next_follow_up_at" in changes:
            _check_follow_up(changes["next_follow_up_at"], now)
        if "category_slug" in changes:
            lead.category_id = await _category_id(
                session, principal.organization_id, changes.pop("category_slug")
            )
        for field, value in changes.items():
            setattr(lead, field, value)
        lead.version += 1
        _activity(
            session, lead, "note", "Lead details updated", actor_id=principal.user_id, now=now
        )


async def change_status(
    session: AsyncSession, principal: Principal, lead_id: uuid.UUID, payload: StatusChange
) -> None:
    now = utcnow()
    if payload.next_follow_up_at is not None and payload.status is not LeadStatus.LOST:
        _check_follow_up(payload.next_follow_up_at, now)
    async with session.begin():
        lead = await _lock_lead(session, principal, lead_id)
        policies.ensure_can_work_on(principal, lead)
        before = lead.status
        ensure_transition(before, payload.status)
        lead.status = payload.status.value
        if payload.status is LeadStatus.LOST:
            lead.lost_reason = payload.lost_reason
            lead.next_follow_up_at = None
            lead.closed_at = now
        else:
            lead.lost_reason = None
            lead.closed_at = None
            lead.next_follow_up_at = payload.next_follow_up_at
        lead.version += 1
        reason = f" — {payload.lost_reason}" if payload.status is LeadStatus.LOST else ""
        _activity(
            session,
            lead,
            "status_change",
            f"{LABELS[LeadStatus(before)]} → {LABELS[payload.status]}{reason}",
            actor_id=principal.user_id,
            outcome=payload.note,
            now=now,
        )
        audit.record(
            session,
            organization_id=principal.organization_id,
            action="lead.status_changed",
            entity_type="lead",
            entity_id=lead.id,
            actor=principal,
            before={"status": before},
            after={"status": lead.status},
        )


async def assign_lead(
    session: AsyncSession, principal: Principal, lead_id: uuid.UUID, user_id: uuid.UUID | None
) -> None:
    async with session.begin():
        lead = await _lock_lead(session, principal, lead_id)
        # Without lead:assign a salesperson may only claim an unassigned lead for themself.
        is_claim = lead.assigned_to is None and user_id == principal.user_id
        if not principal.can("lead:assign") and not is_claim:
            raise PermissionDeniedError(
                "Only an admin can reassign leads.", code="ASSIGNMENT_NOT_ALLOWED"
            )
        if lead.status not in OPEN_VALUES:
            raise BusinessRuleError("Closed leads cannot be reassigned.", code="LEAD_CLOSED")
        if user_id == lead.assigned_to:
            raise BusinessRuleError("The lead already has this owner.", code="NO_CHANGE")
        owner = (
            await _eligible_owner(session, principal.organization_id, user_id) if user_id else None
        )
        before = lead.assigned_to
        lead.assigned_to = user_id
        lead.version += 1
        summary = f"Assigned to {owner.full_name}" if owner else "Unassigned"
        _activity(session, lead, "assignment", summary, actor_id=principal.user_id)
        if owner is not None and owner.id != principal.user_id:
            customer_name = (
                await session.execute(
                    select(Customer.full_name).where(Customer.id == lead.customer_id)
                )
            ).scalar_one()
            await _notify_assignee(session, lead, customer_name, owner.id)
        audit.record(
            session,
            organization_id=principal.organization_id,
            action="lead.assigned",
            entity_type="lead",
            entity_id=lead.id,
            actor=principal,
            before={"assigned_to": before},
            after={"assigned_to": user_id},
        )


async def _notify_assignee(
    session: AsyncSession, lead: Lead, customer_name: str, user_id: uuid.UUID
) -> None:
    await notify_users(
        session,
        lead.organization_id,
        [user_id],
        NotificationContent(
            kind="lead_assigned",
            title=f"New lead for you: {customer_name}",
            body=f"{lead.lead_number}" + (f" · {lead.city}" if lead.city else ""),
            link=f"/app/leads/{lead.id}",
            entity_type="lead",
            entity_id=lead.id,
        ),
    )


async def add_activity(
    session: AsyncSession, principal: Principal, lead_id: uuid.UUID, payload: ActivityCreate
) -> None:
    now = utcnow()
    if payload.next_follow_up_at is not None:
        _check_follow_up(payload.next_follow_up_at, now)
    async with session.begin():
        lead = await _lock_lead(session, principal, lead_id)
        policies.ensure_can_work_on(principal, lead)
        if lead.status not in OPEN_VALUES:
            raise BusinessRuleError(
                "Closed leads cannot receive new activities. Reopen the lead first.",
                code="LEAD_CLOSED",
            )
        _activity(
            session,
            lead,
            payload.type,
            payload.summary,
            actor_id=principal.user_id,
            outcome=payload.outcome,
            now=now,
        )
        if payload.next_follow_up_at is not None:
            lead.next_follow_up_at = payload.next_follow_up_at
        lead.version += 1


# ------------------------------------------------------------------ conversion tracking
# Called by the sales service inside its own transaction.


async def record_quotation_sent(
    session: AsyncSession, lead_id: uuid.UUID, quotation_number: str, actor_id: uuid.UUID | None
) -> None:
    lead = (
        await session.execute(select(Lead).where(Lead.id == lead_id).with_for_update())
    ).scalar_one_or_none()
    if lead is None:
        return
    summary = f"Quotation {quotation_number} sent"
    if lead.status in OPEN_VALUES and lead.status != LeadStatus.QUOTED.value:
        summary += f" · {LABELS[LeadStatus(lead.status)]} → Quoted"
        lead.status = LeadStatus.QUOTED.value
        lead.version += 1
    _activity(session, lead, "quotation", summary, actor_id=actor_id)


async def record_conversion(
    session: AsyncSession,
    lead_id: uuid.UUID,
    order_id: uuid.UUID,
    order_number: str,
    actor_id: uuid.UUID | None,
) -> None:
    """Mark the lead won because one of its quotations became an order."""
    lead = (
        await session.execute(select(Lead).where(Lead.id == lead_id).with_for_update())
    ).scalar_one_or_none()
    if lead is None or lead.converted_order_id is not None:
        return  # another quotation for the same lead already converted it
    now = utcnow()
    before = lead.status
    lead.status = LeadStatus.WON.value
    lead.converted_order_id = order_id
    lead.closed_at = now
    lead.next_follow_up_at = None
    lead.lost_reason = None
    lead.version += 1
    _activity(
        session,
        lead,
        "conversion",
        f"Converted to order {order_number} · {LABELS[LeadStatus(before)]} → Won",
        actor_id=actor_id,
        now=now,
    )


# ------------------------------------------------------------------ recommendations
# Called by the recommendations service inside its own transaction.


@dataclass(frozen=True, slots=True)
class LeadRef:
    id: uuid.UUID
    lead_number: str
    customer_id: uuid.UUID


async def lead_ref(session: AsyncSession, principal: Principal, lead_id: uuid.UUID) -> LeadRef:
    """A lead the caller may see (404 otherwise), for attaching a recommendation to it."""
    row = (
        await session.execute(
            policies.scope_leads(
                select(Lead.id, Lead.lead_number, Lead.customer_id).where(Lead.id == lead_id),
                principal,
            )
        )
    ).first()
    if row is None:
        raise NotFoundError("Lead not found.")
    return LeadRef(id=row[0], lead_number=row[1], customer_id=row[2])


async def quote_request(
    session: AsyncSession,
    principal: Principal,
    *,
    customer_id: uuid.UUID,
    category_id: uuid.UUID,
    estimated_value: Decimal | None,
    summary: str,
    notes: str | None,
    source: Literal["recommendation", "assistant"] = "recommendation",
) -> LeadRef:
    """A customer asked for a quotation (from a recommendation, or an enquiry they confirmed
    in the assistant).

    Reuses their open lead in the same category (adding a note, telling its owner);
    otherwise creates an unassigned lead with that source, follow-up tomorrow, and tells
    every admin and sales executive so someone claims it.
    """
    now = utcnow()
    origin = "a recommendation" if source == "recommendation" else "the assistant"
    body = summary if not notes else f"{summary} Customer note: {notes}"
    customer_name = (
        await session.execute(select(Customer.full_name).where(Customer.id == customer_id))
    ).scalar_one()
    existing = (
        await session.execute(
            select(Lead)
            .where(
                Lead.organization_id == principal.organization_id,
                Lead.customer_id == customer_id,
                Lead.category_id == category_id,
                Lead.status.in_(OPEN_VALUES),
            )
            .order_by(Lead.created_at.desc())
            .limit(1)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if existing is not None:
        lead = existing
        if lead.estimated_value is None:
            lead.estimated_value = estimated_value
        lead.requirements_complete = True
        lead.version += 1
        _activity(
            session,
            lead,
            "note",
            f"Asked for a quotation from {origin}. {body}",
            actor_id=principal.user_id,
            now=now,
        )
        content = NotificationContent(
            kind="quote_requested",
            title=f"{customer_name} asked for a quotation",
            body=f"{lead.lead_number} · {summary}"[:300],
            link=f"/app/leads/{lead.id}",
            entity_type="lead",
            entity_id=lead.id,
        )
        recipients = [lead.assigned_to] if lead.assigned_to else None
    else:
        lead = Lead(
            organization_id=principal.organization_id,
            lead_number=await next_document_number(session, principal.organization_id, "lead"),
            customer_id=customer_id,
            category_id=category_id,
            source=source,
            status=LeadStatus.NEW.value,
            assigned_to=None,
            estimated_value=estimated_value,
            next_follow_up_at=now + timedelta(days=1),
            requirements={source: summary},
            requirements_complete=True,
            notes=notes,
            created_by=principal.user_id,
            last_activity_at=now,
        )
        session.add(lead)
        await session.flush()
        _activity(
            session,
            lead,
            "created",
            f"Quotation requested from {origin}. {body}",
            actor_id=principal.user_id,
            now=now,
        )
        audit.record(
            session,
            organization_id=principal.organization_id,
            action="lead.created",
            entity_type="lead",
            entity_id=lead.id,
            actor=principal,
            after={"lead_number": lead.lead_number, "source": source},
        )
        content = NotificationContent(
            kind="quote_requested",
            title=f"New quote request: {customer_name}",
            body=f"{lead.lead_number} · {summary}"[:300],
            link=f"/app/leads/{lead.id}",
            entity_type="lead",
            entity_id=lead.id,
        )
        recipients = None
    if recipients is None:
        sellers = await list_assignees_in_tx(session, principal.organization_id)
        recipients = [uid for uid, _ in sellers if uid is not None]
    await notify_users(session, principal.organization_id, recipients, content)
    return LeadRef(id=lead.id, lead_number=lead.lead_number, customer_id=customer_id)


# ------------------------------------------------------------------ dashboard summary


async def summary(session: AsyncSession, principal: Principal) -> LeadSummary:
    now = utcnow()
    since = now - timedelta(days=90)
    mine = not principal.is_admin
    score = score_expression(Lead, now)

    def scoped(query: Select[Any]) -> Select[Any]:
        query = query.where(Lead.organization_id == principal.organization_id)
        return query.where(Lead.assigned_to == principal.user_id) if mine else query

    is_open = Lead.status.in_(OPEN_VALUES)
    is_overdue = and_(is_open, Lead.next_follow_up_at < now)
    won_recent = and_(Lead.status == "won", Lead.closed_at >= since)
    lost_recent = and_(Lead.status == "lost", Lead.closed_at >= since)

    async with session.begin():
        totals = (
            await session.execute(
                scoped(
                    select(
                        func.count().filter(is_open),
                        func.coalesce(func.sum(Lead.estimated_value).filter(is_open), 0),
                        func.count().filter(and_(is_open, score >= 70)),
                        func.count().filter(is_overdue),
                        func.count().filter(won_recent),
                        func.count().filter(lost_recent),
                    )
                )
            )
        ).one()
        status_rows = (
            await session.execute(
                scoped(select(Lead.status, func.count()).where(is_open).group_by(Lead.status))
            )
        ).all()
        by_status: dict[str, int] = {status: int(count) for status, count in status_rows}
        week_start = _start_of_today(now) - timedelta(days=_start_of_today(now).weekday())
        first_week = week_start - timedelta(weeks=7)
        created = (
            (
                await session.execute(
                    scoped(select(Lead.created_at).where(Lead.created_at >= first_week))
                )
            )
            .scalars()
            .all()
        )
        weeks = [first_week + timedelta(weeks=i) for i in range(8)]
        counts = [0] * 8
        for created_at in created:
            index = min(7, int((created_at - first_week) / timedelta(weeks=1)))
            counts[index] += 1

        brief_cols = (
            Lead.id,
            Lead.lead_number,
            Customer.full_name,
            Lead.status,
            Lead.city,
            Lead.estimated_value,
            Lead.next_follow_up_at,
            score.label("score"),
        )
        brief_base = scoped(select(*brief_cols).join(Customer, Customer.id == Lead.customer_id))
        overdue_rows = (
            await session.execute(
                brief_base.where(is_overdue).order_by(Lead.next_follow_up_at.asc()).limit(5)
            )
        ).all()
        top_rows = (
            await session.execute(
                brief_base.where(is_open).order_by(score.desc(), Lead.lead_number).limit(5)
            )
        ).all()

        team: list[TeamRow] | None = None
        if not mine:
            team_rows = (
                await session.execute(
                    select(
                        Lead.assigned_to,
                        func.count().filter(is_open),
                        func.count().filter(is_overdue),
                        func.coalesce(func.sum(Lead.estimated_value).filter(is_open), 0),
                        func.count().filter(won_recent),
                        # Won value is what the customer actually ordered, not the estimate.
                        func.coalesce(func.sum(Order.grand_total).filter(won_recent), 0),
                    )
                    .outerjoin(Order, Order.id == Lead.converted_order_id)
                    .where(Lead.organization_id == principal.organization_id)
                    .group_by(Lead.assigned_to)
                )
            ).all()
            stats = {row[0]: row[1:] for row in team_rows}
            people = await list_assignees_in_tx(session, principal.organization_id)
            team = []
            for user_id, name in [*people, (None, "Unassigned")]:
                o, d, p, w, wv = stats.get(user_id, (0, 0, Decimal("0"), 0, Decimal("0")))
                team.append(
                    TeamRow(
                        user_id=user_id,
                        name=name,
                        open=int(o),
                        overdue=int(d),
                        pipeline=Decimal(p),
                        won_90d=int(w),
                        won_value_90d=Decimal(wv),
                    )
                )

    open_count, pipeline, hot, overdue, won, lost = totals
    closed = int(won) + int(lost)

    def brief(row: Any) -> LeadBrief:
        lead_id, number, name, status, city, value, follow_up, s = row
        return LeadBrief(
            id=lead_id,
            lead_number=number,
            customer_name=name,
            status=status,
            city=city,
            estimated_value=value,
            next_follow_up_at=follow_up,
            score=int(s),
            band=band_for(int(s)),
        )

    return LeadSummary(
        scope="mine" if mine else "team",
        open_count=int(open_count),
        open_pipeline=Decimal(pipeline),
        hot_count=int(hot),
        overdue_count=int(overdue),
        won_90d=int(won),
        lost_90d=int(lost),
        win_rate_90d=(Decimal(int(won)) / Decimal(closed)).quantize(Decimal("0.0001"))
        if closed
        else None,
        by_status=[
            StageCount(status=s.value, count=int(by_status.get(s.value, 0)))
            for s in LeadStatus
            if s in OPEN_STATUSES
        ],
        new_per_week=[WeekCount(week_start=w, count=c) for w, c in zip(weeks, counts, strict=True)],
        overdue=[brief(r) for r in overdue_rows],
        top=[brief(r) for r in top_rows],
        team=team,
    )


async def list_assignees_in_tx(
    session: AsyncSession, organization_id: uuid.UUID
) -> list[tuple[uuid.UUID | None, str]]:
    rows = (
        await session.execute(
            select(User.id, User.full_name)
            .join(UserRole, UserRole.user_id == User.id)
            .join(Role, Role.id == UserRole.role_id)
            .where(
                User.organization_id == organization_id,
                User.is_active.is_(True),
                Role.name.in_(SELLING_ROLES),
            )
            .order_by(User.full_name)
        )
    ).all()
    return [(uid, name) for uid, name in rows]
