"""Installation use cases. Each public function is a single transaction.

Locks are always taken order first, then visit, so field-service actions never deadlock with
payments or cancellations (which lock the order). Order status changes go through the sales
service and stock changes through the inventory service (CLAUDE.md rules 2 and 7).
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import ColumnElement, DateTime, Select, delete, func, insert, literal, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit import service as audit
from app.catalog.models import Product
from app.core.errors import BusinessRuleError, ConflictError, FieldError, NotFoundError
from app.core.search import like_pattern
from app.core.timeutil import IST, today_ist, utcnow
from app.crm.models import Customer
from app.engagement import service as engagement
from app.engagement.service import NotificationContent
from app.fieldservice import policies
from app.fieldservice.models import (
    Appointment,
    AppointmentTechnician,
    AssetSerial,
    InstalledAsset,
    MaintenanceSchedule,
    Warranty,
)
from app.fieldservice.schemas import (
    AssetDetail,
    AssetListItem,
    AssetSummary,
    ChecklistItem,
    InstallationCreate,
    MaintenanceDueItem,
    MaintenanceRead,
    OrderInstallation,
    TechnicianOption,
    VisitComplete,
    VisitCreate,
    VisitDetail,
    VisitItem,
    VisitListItem,
    VisitReschedule,
    VisitTechnician,
    WarrantyRead,
)
from app.fieldservice.states import (
    OPEN_VISIT_STATUSES,
    VisitStatus,
    VisitType,
    WarrantyCheck,
    add_months,
    checklist_for,
    checklist_problem,
    ensure_visit_transition,
    normalize_serial,
    validate_window,
    warranty_end,
    warranty_state,
    warranty_status_of,
)
from app.identity.models import Role, User, UserRole
from app.identity.permissions import RoleName
from app.identity.principal import Principal
from app.inventory import service as inventory
from app.sales import service as sales
from app.sales.models import Order
from app.sales.states import OrderStatus
from app.support.models import ServiceTicket
from app.tenancy.numbering import next_document_number

OVERLAP_CONSTRAINT = "ex_appointment_technicians_no_overlap"
OPEN_INSTALLATION_INDEX = "uq_appointments_one_open_installation"
#: matches uq_appointments_one_open_service and uq_appointments_one_open_maintenance
OPEN_UPKEEP_INDEX = "uq_appointments_one_open_"
SERIAL_CONSTRAINT = "uq_asset_serials_organization_id_product_id_serial_number"
_ONE_DAY = timedelta(days=1)


def _visit_link(visit: Appointment) -> str:
    return f"/app/jobs/{visit.id}"


def _customer_link(visit: Appointment) -> str:
    """Where the customer follows this visit: the order, the ticket, or their products."""
    if visit.order_id is not None:
        return f"/app/orders/{visit.order_id}"
    if visit.ticket_id is not None:
        return f"/app/tickets/{visit.ticket_id}"
    return "/app/assets"


def _kind(visit: Appointment) -> str:
    return {
        VisitType.INSTALLATION.value: "installation visit",
        VisitType.SERVICE.value: "service visit",
        VisitType.MAINTENANCE.value: "maintenance visit",
    }.get(visit.type, "visit")


def _when(visit: Appointment) -> str:
    start = visit.scheduled_start.astimezone(IST)
    end = visit.scheduled_end.astimezone(IST)
    return f"{start:%a %d %b %Y, %I:%M %p} to {end:%I:%M %p} IST"


# ------------------------------------------------------------------ technicians


def describe_window(visit: Appointment) -> str:
    """The visit's time in words, IST (for notifications and timelines)."""
    return _when(visit)


def _technicians_query(organization_id: uuid.UUID) -> Select[tuple[User]]:
    return (
        select(User)
        .join(UserRole, UserRole.user_id == User.id)
        .join(Role, Role.id == UserRole.role_id)
        .where(
            User.organization_id == organization_id,
            User.is_active.is_(True),
            Role.name == RoleName.TECHNICIAN.value,
        )
    )


def _overlapping(
    start: datetime, end: datetime, *, exclude_visit: uuid.UUID | None
) -> Select[tuple[uuid.UUID]]:
    """Technicians booked on another active visit that overlaps [start, end)."""
    window = func.tstzrange(
        literal(start, DateTime(timezone=True)), literal(end, DateTime(timezone=True)), "[)"
    )
    query = select(AppointmentTechnician.technician_id).where(
        AppointmentTechnician.is_active.is_(True),
        AppointmentTechnician.scheduled_window.op("&&", is_comparison=True)(window),
    )
    if exclude_visit is not None:
        query = query.where(AppointmentTechnician.appointment_id != exclude_visit)
    return query


async def list_technicians(
    session: AsyncSession,
    principal: Principal,
    *,
    start: datetime | None,
    end: datetime | None,
    exclude_visit: uuid.UUID | None = None,
) -> list[TechnicianOption]:
    """Active technicians; with a window, each is marked busy if already booked in it."""
    async with session.begin():
        users = list(
            (
                await session.execute(
                    _technicians_query(principal.organization_id).order_by(User.full_name)
                )
            ).scalars()
        )
        busy: set[uuid.UUID] | None = None
        if start is not None and end is not None and end > start:
            busy = set(
                (
                    await session.execute(_overlapping(start, end, exclude_visit=exclude_visit))
                ).scalars()
            )
    return [
        TechnicianOption(
            id=u.id,
            full_name=u.full_name,
            phone=u.phone,
            busy=None if busy is None else u.id in busy,
        )
        for u in users
    ]


async def _check_crew(
    session: AsyncSession,
    organization_id: uuid.UUID,
    technician_ids: list[uuid.UUID],
    start: datetime,
    end: datetime,
    *,
    exclude_visit: uuid.UUID | None,
) -> dict[uuid.UUID, User]:
    users = {
        u.id: u
        for u in (
            await session.execute(
                _technicians_query(organization_id).where(User.id.in_(technician_ids))
            )
        ).scalars()
    }
    missing = [str(t) for t in technician_ids if t not in users]
    if missing:
        raise BusinessRuleError(
            "Choose active technicians from your team.",
            code="INVALID_TECHNICIAN",
            errors=[FieldError(field="technician_ids", message="Not an active technician.")],
        )
    busy = set(
        (
            await session.execute(
                _overlapping(start, end, exclude_visit=exclude_visit).where(
                    AppointmentTechnician.technician_id.in_(technician_ids)
                )
            )
        ).scalars()
    )
    if busy:
        names = ", ".join(sorted(users[t].full_name for t in busy))
        raise ConflictError(
            f"Already booked at that time: {names}. Pick another time or technician.",
            code="TECHNICIAN_UNAVAILABLE",
        )
    return users


def _translate(exc: IntegrityError) -> ConflictError | None:
    text = str(exc.orig)
    if OVERLAP_CONSTRAINT in text:
        return ConflictError(
            "A technician was just booked at an overlapping time. Pick another time or technician.",
            code="TECHNICIAN_UNAVAILABLE",
        )
    if OPEN_INSTALLATION_INDEX in text:
        return ConflictError(
            "This order already has an installation visit booked.", code="VISIT_ALREADY_BOOKED"
        )
    if OPEN_UPKEEP_INDEX in text:
        return ConflictError("A visit is already booked for this.", code="VISIT_ALREADY_BOOKED")
    if SERIAL_CONSTRAINT in text:
        return ConflictError(
            "One of these serial numbers is already registered to another installation.",
            code="SERIAL_ALREADY_REGISTERED",
        )
    return None


# ------------------------------------------------------------------ reading visits


async def _crew(
    session: AsyncSession, visit_ids: Sequence[uuid.UUID]
) -> dict[uuid.UUID, list[User]]:
    if not visit_ids:
        return {}
    rows = (
        await session.execute(
            select(AppointmentTechnician.appointment_id, User)
            .join(User, User.id == AppointmentTechnician.technician_id)
            .where(AppointmentTechnician.appointment_id.in_(list(visit_ids)))
            .order_by(User.full_name)
        )
    ).all()
    crew: dict[uuid.UUID, list[User]] = {}
    for visit_id, user in rows:
        crew.setdefault(visit_id, []).append(user)
    return crew


def _crew_out(principal: Principal, users: Iterable[User]) -> list[VisitTechnician]:
    staff = not principal.is_customer
    return [
        VisitTechnician(id=u.id, full_name=u.full_name, phone=u.phone if staff else None)
        for u in users
    ]


async def _load_visit(
    session: AsyncSession, principal: Principal, visit_id: uuid.UUID, *, lock: bool = False
) -> Appointment:
    query = policies.scope_visits(select(Appointment).where(Appointment.id == visit_id), principal)
    if lock:
        query = query.with_for_update()
    visit = (
        await session.execute(query.execution_options(populate_existing=True))
    ).scalar_one_or_none()
    if visit is None:
        raise NotFoundError("Visit not found.")
    return visit


async def _locked(
    session: AsyncSession, principal: Principal, visit_id: uuid.UUID
) -> tuple[Appointment, sales.FulfilmentOrder | None]:
    """Find the visit (scoped), lock its order, then lock the visit (always in that order)."""
    visit = await _load_visit(session, principal, visit_id)
    order = None
    if visit.order_id is not None:
        order = await sales.fulfilment_order(
            session, principal.organization_id, visit.order_id, lock=True
        )
    if visit.maintenance_schedule_id is not None:
        await _lock_schedule(session, principal.organization_id, visit.maintenance_schedule_id)
    return await _load_visit(session, principal, visit_id, lock=True), order


async def _lock_schedule(
    session: AsyncSession, organization_id: uuid.UUID, schedule_id: uuid.UUID
) -> MaintenanceSchedule:
    schedule = (
        await session.execute(
            select(MaintenanceSchedule)
            .where(
                MaintenanceSchedule.id == schedule_id,
                MaintenanceSchedule.organization_id == organization_id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if schedule is None:
        raise NotFoundError("Maintenance task not found.")
    return schedule


async def _release_schedule(session: AsyncSession, visit: Appointment) -> None:
    """A maintenance visit that will not do the work hands its task back for rebooking."""
    if visit.maintenance_schedule_id is None:
        return
    schedule = await _lock_schedule(session, visit.organization_id, visit.maintenance_schedule_id)
    if schedule.status == "scheduled" and schedule.appointment_id == visit.id:
        schedule.status = "upcoming"
        schedule.appointment_id = None
        await session.flush()


async def _crew_ids(session: AsyncSession, visit_id: uuid.UUID) -> list[uuid.UUID]:
    return list(
        (
            await session.execute(
                select(AppointmentTechnician.technician_id).where(
                    AppointmentTechnician.appointment_id == visit_id
                )
            )
        ).scalars()
    )


@dataclass(frozen=True, slots=True)
class VisitRefs:
    """Human-readable numbers of what a visit serves."""

    order_number: str | None = None
    ticket_number: str | None = None
    ticket_subject: str | None = None
    maintenance_task: str | None = None
    product_name: str | None = None


async def _refs(session: AsyncSession, visits: Sequence[Appointment]) -> dict[uuid.UUID, VisitRefs]:
    order_ids = {v.order_id for v in visits if v.order_id is not None}
    ticket_ids = {v.ticket_id for v in visits if v.ticket_id is not None}
    schedule_ids = {
        v.maintenance_schedule_id for v in visits if v.maintenance_schedule_id is not None
    }
    orders: dict[uuid.UUID, str] = {}
    if order_ids:
        orders = dict(
            (
                await session.execute(
                    select(Order.id, Order.order_number).where(Order.id.in_(order_ids))
                )
            )
            .tuples()
            .all()
        )
    tickets: dict[uuid.UUID, tuple[str, str, str | None]] = {}
    if ticket_ids:
        for tid, number, subject, product_name in (
            await session.execute(
                select(
                    ServiceTicket.id,
                    ServiceTicket.ticket_number,
                    ServiceTicket.subject,
                    Product.name,
                )
                .outerjoin(InstalledAsset, InstalledAsset.id == ServiceTicket.asset_id)
                .outerjoin(Product, Product.id == InstalledAsset.product_id)
                .where(ServiceTicket.id.in_(ticket_ids))
            )
        ).tuples():
            tickets[tid] = (number, subject, product_name)
    schedules: dict[uuid.UUID, tuple[str, str]] = {}
    if schedule_ids:
        for sid, task, product_name in (
            await session.execute(
                select(MaintenanceSchedule.id, MaintenanceSchedule.task, Product.name)
                .join(InstalledAsset, InstalledAsset.id == MaintenanceSchedule.asset_id)
                .join(Product, Product.id == InstalledAsset.product_id)
                .where(MaintenanceSchedule.id.in_(schedule_ids))
            )
        ).tuples():
            schedules[sid] = (task, product_name)
    out: dict[uuid.UUID, VisitRefs] = {}
    for v in visits:
        ticket = tickets.get(v.ticket_id) if v.ticket_id else None
        schedule = schedules.get(v.maintenance_schedule_id) if v.maintenance_schedule_id else None
        out[v.id] = VisitRefs(
            order_number=orders.get(v.order_id) if v.order_id else None,
            ticket_number=ticket[0] if ticket else None,
            ticket_subject=ticket[1] if ticket else None,
            maintenance_task=schedule[0] if schedule else None,
            product_name=(ticket[2] if ticket else None) or (schedule[1] if schedule else None),
        )
    return out


def _list_item(
    principal: Principal,
    visit: Appointment,
    customer_name: str,
    refs: VisitRefs,
    crew: list[User],
) -> VisitListItem:
    return VisitListItem(
        id=visit.id,
        appointment_number=visit.appointment_number,
        type=visit.type,
        status=visit.status,
        scheduled_start=visit.scheduled_start,
        scheduled_end=visit.scheduled_end,
        customer_id=visit.customer_id,
        customer_name=customer_name,
        site_address=visit.site_address,
        order_id=visit.order_id,
        order_number=refs.order_number,
        ticket_id=visit.ticket_id,
        ticket_number=refs.ticket_number,
        maintenance_schedule_id=visit.maintenance_schedule_id,
        maintenance_task=refs.maintenance_task,
        technicians=_crew_out(principal, crew),
    )


async def _visit_detail(
    session: AsyncSession, principal: Principal, visit: Appointment
) -> VisitDetail:
    customer = (
        await session.execute(select(Customer).where(Customer.id == visit.customer_id))
    ).scalar_one()
    crew = (await _crew(session, [visit.id])).get(visit.id, [])
    order = None
    if visit.order_id is not None:
        order = await sales.fulfilment_order(session, principal.organization_id, visit.order_id)
    stocked: set[uuid.UUID] = set()
    if order is not None and order.items:
        stocked = set(
            (
                await session.execute(
                    select(Product.id).where(
                        Product.id.in_([i.product_id for i in order.items]),
                        Product.is_stocked.is_(True),
                    )
                )
            ).scalars()
        )
    people = {uid for uid in (visit.created_by, visit.cancelled_by) if uid is not None}
    names: dict[uuid.UUID, str] = {}
    if people:
        names = dict(
            (await session.execute(select(User.id, User.full_name).where(User.id.in_(people))))
            .tuples()
            .all()
        )
    assets = await _asset_summaries(session, visit.id)
    if visit.status == VisitStatus.COMPLETED.value:
        checklist = [ChecklistItem(label=e["label"], done=e["done"]) for e in visit.checklist]
    else:
        checklist = [ChecklistItem(label=label, done=False) for label in checklist_for(visit.type)]
    refs = (await _refs(session, [visit]))[visit.id]
    base = _list_item(principal, visit, customer.full_name, refs, crew)
    on_crew = any(u.id == principal.user_id for u in crew)
    return VisitDetail(
        **base.model_dump(),
        about=refs.ticket_subject or refs.maintenance_task,
        product_name=refs.product_name,
        customer_phone=customer.phone,
        contact_phone=visit.contact_phone,
        instructions=None if principal.is_customer else visit.instructions,
        checklist=checklist,
        completion_notes=visit.completion_notes,
        revisit_reason=visit.revisit_reason,
        started_at=visit.started_at,
        completed_at=visit.completed_at,
        cancel_reason=visit.cancel_reason,
        cancelled_at=visit.cancelled_at,
        cancelled_by_name=names.get(visit.cancelled_by) if visit.cancelled_by else None,
        created_by_name=names.get(visit.created_by) if visit.created_by else None,
        created_at=visit.created_at,
        version=visit.version,
        items=[
            VisitItem(
                line_no=i.line_no,
                product_id=i.product_id,
                sku=i.sku,
                description=i.description,
                quantity=i.quantity,
                units=inventory.units(i.quantity),
                stocked=i.product_id in stocked,
            )
            for i in (order.items if order else ())
        ],
        assets=assets,
        actions=policies.visit_actions(principal, visit.status, on_crew=on_crew),
    )


async def get_visit(
    session: AsyncSession, principal: Principal, visit_id: uuid.UUID
) -> VisitDetail:
    async with session.begin():
        visit = await _load_visit(session, principal, visit_id)
        return await _visit_detail(session, principal, visit)


@dataclass(frozen=True, slots=True)
class VisitFilters:
    q: str | None = None
    status: str = "open"
    date_from: date | None = None
    date_to: date | None = None
    technician_id: uuid.UUID | None = None
    order_id: uuid.UUID | None = None
    customer_id: uuid.UUID | None = None
    sort: str = "scheduled_start"
    descending: bool = False
    page: int = 1
    page_size: int = 20


def _ist_midnight(day: date) -> datetime:
    return datetime(day.year, day.month, day.day, tzinfo=IST)


async def list_visits(
    session: AsyncSession, principal: Principal, filters: VisitFilters
) -> tuple[list[VisitListItem], int]:
    query: Select[Any] = (
        select(Appointment, Customer.full_name, Order.order_number)
        .join(Customer, Customer.id == Appointment.customer_id)
        .outerjoin(Order, Order.id == Appointment.order_id)
    )
    query = policies.scope_visits(query, principal)
    if filters.status == "open":
        query = query.where(Appointment.status.in_([s.value for s in OPEN_VISIT_STATUSES]))
    elif filters.status == "finished":
        query = query.where(Appointment.status.notin_([s.value for s in OPEN_VISIT_STATUSES]))
    elif filters.status != "all":
        query = query.where(Appointment.status == filters.status)
    if filters.date_from is not None:
        query = query.where(Appointment.scheduled_end > _ist_midnight(filters.date_from))
    if filters.date_to is not None:
        query = query.where(Appointment.scheduled_start < _ist_midnight(filters.date_to) + _ONE_DAY)
    if filters.technician_id is not None:
        query = query.where(
            Appointment.id.in_(
                select(AppointmentTechnician.appointment_id).where(
                    AppointmentTechnician.technician_id == filters.technician_id
                )
            )
        )
    if filters.order_id is not None:
        query = query.where(Appointment.order_id == filters.order_id)
    if filters.customer_id is not None:
        query = query.where(Appointment.customer_id == filters.customer_id)
    pattern = like_pattern(filters.q) if filters.q else None
    if pattern is not None:
        matches: list[ColumnElement[bool]] = [
            Appointment.appointment_number.ilike(pattern, escape="\\"),
            Customer.full_name.ilike(pattern, escape="\\"),
            Appointment.site_address.ilike(pattern, escape="\\"),
            Order.order_number.ilike(pattern, escape="\\"),
        ]
        query = query.where(or_(*matches))
    columns: dict[str, Any] = {
        "scheduled_start": Appointment.scheduled_start,
        "created_at": Appointment.created_at,
    }
    column = columns[filters.sort]
    ordered = column.desc() if filters.descending else column.asc()
    async with session.begin():
        total = (
            await session.execute(select(func.count()).select_from(query.subquery()))
        ).scalar_one()
        rows = (
            await session.execute(
                query.order_by(ordered, Appointment.appointment_number)
                .offset((filters.page - 1) * filters.page_size)
                .limit(filters.page_size)
            )
        ).all()
        crew = await _crew(session, [row[0].id for row in rows])
        refs = await _refs(session, [row[0] for row in rows])
    items = [
        _list_item(principal, visit, customer_name, refs[visit.id], crew.get(visit.id, []))
        for visit, customer_name, _ in rows
    ]
    return items, int(total)


async def order_installation(
    session: AsyncSession, principal: Principal, order_id: uuid.UUID
) -> OrderInstallation:
    async with session.begin():
        order = await sales.fulfilment_order(
            session, principal.organization_id, order_id, scope=principal
        )
        rows = (
            await session.execute(
                policies.scope_visits(
                    select(Appointment).where(Appointment.order_id == order_id), principal
                ).order_by(Appointment.scheduled_start)
            )
        ).scalars()
        visits = list(rows)
        crew = await _crew(session, [v.id for v in visits])
        refs = await _refs(session, visits)
        customer = (
            await session.execute(select(Customer).where(Customer.id == order.customer_id))
        ).scalar_one()
        last_address = (
            await session.execute(
                select(Appointment.site_address)
                .where(
                    Appointment.organization_id == principal.organization_id,
                    Appointment.customer_id == order.customer_id,
                )
                .order_by(Appointment.created_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
    has_open = any(v.status in OPEN_VISIT_STATUSES for v in visits)
    blocked = _schedule_blocked(order.status, has_open)
    may_book = principal.can("appointment:write")
    return OrderInstallation(
        order_id=order.id,
        order_status=order.status,
        visits=[
            _list_item(principal, v, customer.full_name, refs[v.id], crew.get(v.id, []))
            for v in visits
        ],
        can_schedule=may_book and blocked is None,
        schedule_blocked_reason=blocked if may_book else None,
        default_site_address=last_address if may_book else None,
        default_contact_phone=customer.phone if may_book else None,
    )


def _schedule_blocked(order_status: str, has_open_visit: bool) -> str | None:
    """None when an installation visit can be booked for an order in this state."""
    if has_open_visit:
        return "An installation visit is already booked."
    if order_status == OrderStatus.AWAITING_STOCK.value:
        return "Reserve stock for every item before booking the installation."
    if order_status in (OrderStatus.CONFIRMED.value, OrderStatus.INSTALLING.value):
        return None
    if order_status == OrderStatus.CANCELLED.value:
        return "The order is cancelled."
    return "The installation is already done."


# ------------------------------------------------------------------ booking


async def _notify_customer(
    session: AsyncSession, visit: Appointment, content: NotificationContent
) -> Customer:
    customer = (
        await session.execute(select(Customer).where(Customer.id == visit.customer_id))
    ).scalar_one()
    if customer.user_id is not None:
        await engagement.notify_users(session, visit.organization_id, [customer.user_id], content)
    return customer


def _email_customer(
    session: AsyncSession, visit: Appointment, customer: Customer, template: str, **extra: str
) -> None:
    if not customer.email:
        return
    engagement.enqueue_email(
        session,
        visit.organization_id,
        recipient=customer.email,
        template=template,
        payload={
            "customer_name": customer.full_name,
            "visit_number": visit.appointment_number,
            "when": _when(visit),
            "path": _customer_link(visit),
            **extra,
        },
    )


@dataclass(frozen=True, slots=True)
class VisitRequest:
    """Everything needed to book any kind of visit (the caller has checked its target)."""

    type: VisitType
    customer_id: uuid.UUID
    site_address: str
    contact_phone: str | None
    instructions: str | None
    scheduled_start: datetime
    scheduled_end: datetime
    technician_ids: list[uuid.UUID]
    #: Shown to the customer, e.g. "Installation for SO-2026-00004".
    label: str
    order_id: uuid.UUID | None = None
    ticket_id: uuid.UUID | None = None
    maintenance_schedule_id: uuid.UUID | None = None


async def book_visit(
    session: AsyncSession, principal: Principal, request: VisitRequest
) -> Appointment:
    """Create a visit with its crew inside the caller's transaction, and tell the customer
    and the crew. Overlapping bookings are refused (friendly check, then the constraint)."""
    validate_window(request.scheduled_start, request.scheduled_end, utcnow())
    crew = await _check_crew(
        session,
        principal.organization_id,
        request.technician_ids,
        request.scheduled_start,
        request.scheduled_end,
        exclude_visit=None,
    )
    visit = Appointment(
        organization_id=principal.organization_id,
        appointment_number=await next_document_number(session, principal.organization_id, "job"),
        type=request.type.value,
        order_id=request.order_id,
        ticket_id=request.ticket_id,
        maintenance_schedule_id=request.maintenance_schedule_id,
        customer_id=request.customer_id,
        scheduled_start=request.scheduled_start,
        scheduled_end=request.scheduled_end,
        site_address=request.site_address,
        contact_phone=request.contact_phone,
        instructions=request.instructions or None,
        created_by=principal.user_id,
    )
    session.add(visit)
    await session.flush()
    await session.execute(
        insert(AppointmentTechnician),
        [
            {
                "appointment_id": visit.id,
                "technician_id": t,
                "organization_id": principal.organization_id,
            }
            for t in request.technician_ids
        ],
    )
    customer = await _notify_customer(
        session,
        visit,
        NotificationContent(
            kind="visit_scheduled",
            title=f"{request.label} booked",
            body=_when(visit),
            link=_customer_link(visit),
            entity_type="appointment",
            entity_id=visit.id,
        ),
    )
    _email_customer(session, visit, customer, "visit_scheduled")
    await engagement.notify_users(
        session,
        visit.organization_id,
        list(request.technician_ids),
        NotificationContent(
            kind="job_assigned",
            title=f"New job {visit.appointment_number}",
            body=f"{_when(visit)} · {visit.site_address}",
            link=_visit_link(visit),
            entity_type="appointment",
            entity_id=visit.id,
        ),
    )
    audit.record(
        session,
        organization_id=visit.organization_id,
        action="appointment.scheduled",
        entity_type="appointment",
        entity_id=visit.id,
        actor=principal,
        after={
            "type": visit.type,
            "for": request.label,
            "start": visit.scheduled_start,
            "end": visit.scheduled_end,
            "technicians": ", ".join(sorted(u.full_name for u in crew.values())),
        },
    )
    await session.flush()
    return visit


def translate_conflict(exc: IntegrityError) -> ConflictError | None:
    """Map a known constraint violation from a visit change to a friendly 409."""
    return _translate(exc)


async def schedule_installation(
    session: AsyncSession, principal: Principal, payload: InstallationCreate
) -> VisitDetail:
    validate_window(payload.scheduled_start, payload.scheduled_end, utcnow())
    try:
        async with session.begin():
            order = await sales.fulfilment_order(
                session,
                principal.organization_id,
                payload.order_id,
                scope=principal,
                lock=True,
            )
            has_open = (
                await session.execute(
                    select(func.count())
                    .select_from(Appointment)
                    .where(
                        Appointment.order_id == order.id,
                        Appointment.type == VisitType.INSTALLATION.value,
                        Appointment.status.in_([s.value for s in OPEN_VISIT_STATUSES]),
                    )
                )
            ).scalar_one() > 0
            blocked = _schedule_blocked(order.status, has_open)
            if blocked is not None:
                code = "VISIT_ALREADY_BOOKED" if has_open else "ORDER_NOT_READY"
                raise ConflictError(blocked, code=code)
            visit = await book_visit(
                session,
                principal,
                VisitRequest(
                    type=VisitType.INSTALLATION,
                    customer_id=order.customer_id,
                    site_address=payload.site_address,
                    contact_phone=payload.contact_phone,
                    instructions=payload.instructions,
                    scheduled_start=payload.scheduled_start,
                    scheduled_end=payload.scheduled_end,
                    technician_ids=list(payload.technician_ids),
                    label=f"Installation for {order.order_number}",
                    order_id=order.id,
                ),
            )
            if order.status == OrderStatus.CONFIRMED.value:
                await sales.advance_fulfilment(
                    session,
                    principal.organization_id,
                    order.id,
                    OrderStatus.SCHEDULED,
                    actor=principal,
                    reason=f"Installation visit {visit.appointment_number} booked",
                )
            visit_id = visit.id
    except IntegrityError as exc:
        translated = _translate(exc)
        if translated is None:
            raise
        raise translated from exc
    return await get_visit(session, principal, visit_id)


async def reschedule(
    session: AsyncSession, principal: Principal, visit_id: uuid.UUID, payload: VisitReschedule
) -> VisitDetail:
    validate_window(payload.scheduled_start, payload.scheduled_end, utcnow())
    try:
        async with session.begin():
            visit, _ = await _locked(session, principal, visit_id)
            if visit.status != VisitStatus.SCHEDULED.value:
                raise ConflictError(
                    "Only a visit that has not started can be rescheduled.", code="INVALID_STATE"
                )
            if visit.version != payload.version:
                raise ConflictError(
                    "Someone else changed this visit. Reload and try again.",
                    code="VERSION_CONFLICT",
                )
            await _check_crew(
                session,
                principal.organization_id,
                payload.technician_ids,
                payload.scheduled_start,
                payload.scheduled_end,
                exclude_visit=visit.id,
            )
            before_crew = set(await _crew_ids(session, visit.id))
            after_crew = set(payload.technician_ids)
            moved = (visit.scheduled_start, visit.scheduled_end) != (
                payload.scheduled_start,
                payload.scheduled_end,
            )
            before = {"start": visit.scheduled_start, "end": visit.scheduled_end}
            removed = before_crew - after_crew
            if removed:
                await session.execute(
                    delete(AppointmentTechnician).where(
                        AppointmentTechnician.appointment_id == visit.id,
                        AppointmentTechnician.technician_id.in_(removed),
                    )
                )
            visit.scheduled_start = payload.scheduled_start
            visit.scheduled_end = payload.scheduled_end
            visit.version += 1
            await session.flush()  # the trigger moves the crew's windows (may clash)
            added = after_crew - before_crew
            if added:
                await session.execute(
                    insert(AppointmentTechnician),
                    [
                        {
                            "appointment_id": visit.id,
                            "technician_id": t,
                            "organization_id": principal.organization_id,
                        }
                        for t in sorted(added)
                    ],
                )
            change = NotificationContent(
                kind="visit_changed",
                title=f"Visit {visit.appointment_number} moved",
                body=_when(visit),
                link=_visit_link(visit),
                entity_type="appointment",
                entity_id=visit.id,
            )
            if moved:
                customer = await _notify_customer(
                    session,
                    visit,
                    NotificationContent(
                        kind="visit_changed",
                        title=f"Your {_kind(visit)} has a new time",
                        body=_when(visit),
                        link=_customer_link(visit),
                        entity_type="appointment",
                        entity_id=visit.id,
                    ),
                )
                _email_customer(session, visit, customer, "visit_rescheduled")
                await engagement.notify_users(
                    session, visit.organization_id, sorted(before_crew & after_crew), change
                )
            await engagement.notify_users(
                session,
                visit.organization_id,
                sorted(added),
                NotificationContent(
                    kind="job_assigned",
                    title=f"New job {visit.appointment_number}",
                    body=f"{_when(visit)} · {visit.site_address}",
                    link=_visit_link(visit),
                    entity_type="appointment",
                    entity_id=visit.id,
                ),
            )
            await engagement.notify_users(
                session,
                visit.organization_id,
                sorted(removed),
                NotificationContent(
                    kind="visit_cancelled",
                    title=f"You are no longer on job {visit.appointment_number}",
                    body=None,
                    link="/app/jobs",
                    entity_type="appointment",
                    entity_id=visit.id,
                ),
            )
            audit.record(
                session,
                organization_id=visit.organization_id,
                action="appointment.rescheduled",
                entity_type="appointment",
                entity_id=visit.id,
                actor=principal,
                before={**before, "crew": len(before_crew)},
                after={
                    "start": visit.scheduled_start,
                    "end": visit.scheduled_end,
                    "crew": len(after_crew),
                },
            )
            await session.flush()
    except IntegrityError as exc:
        translated = _translate(exc)
        if translated is None:
            raise
        raise translated from exc
    return await get_visit(session, principal, visit_id)


async def cancel(
    session: AsyncSession, principal: Principal, visit_id: uuid.UUID, reason: str
) -> VisitDetail:
    async with session.begin():
        visit, order = await _locked(session, principal, visit_id)
        ensure_visit_transition(visit.status, VisitStatus.CANCELLED)
        crew = await _crew_ids(session, visit.id)
        visit.status = VisitStatus.CANCELLED.value
        visit.cancel_reason = reason
        visit.cancelled_at = utcnow()
        visit.cancelled_by = principal.user_id
        visit.version += 1
        await session.flush()  # frees the crew's time (trigger)
        await _release_schedule(session, visit)
        if order is not None and order.status == OrderStatus.SCHEDULED.value:
            await sales.advance_fulfilment(
                session,
                principal.organization_id,
                order.id,
                OrderStatus.CONFIRMED,
                actor=principal,
                reason=f"Installation visit {visit.appointment_number} cancelled",
            )
        customer = await _notify_customer(
            session,
            visit,
            NotificationContent(
                kind="visit_cancelled",
                title=f"Visit {visit.appointment_number} cancelled",
                body=reason,
                link=_customer_link(visit),
                entity_type="appointment",
                entity_id=visit.id,
            ),
        )
        _email_customer(session, visit, customer, "visit_cancelled", reason=reason)
        await engagement.notify_users(
            session,
            visit.organization_id,
            [t for t in crew if t != principal.user_id],
            NotificationContent(
                kind="visit_cancelled",
                title=f"Job {visit.appointment_number} cancelled",
                body=reason,
                link=_visit_link(visit),
                entity_type="appointment",
                entity_id=visit.id,
            ),
        )
        audit.record(
            session,
            organization_id=visit.organization_id,
            action="appointment.cancelled",
            entity_type="appointment",
            entity_id=visit.id,
            actor=principal,
            after={"status": visit.status, "reason": reason},
        )
        await session.flush()
    return await get_visit(session, principal, visit_id)


# ------------------------------------------------------------------ technician work


async def _working(
    session: AsyncSession, principal: Principal, visit_id: uuid.UUID
) -> tuple[Appointment, sales.FulfilmentOrder | None]:
    visit, order = await _locked(session, principal, visit_id)
    on_crew = principal.user_id in await _crew_ids(session, visit.id)
    if not policies.can_work_on(principal, on_crew=on_crew):
        # Visible (e.g. to the salesperson) but not theirs to work on.
        raise ConflictError(
            "Only a technician on this visit's crew can update it.", code="NOT_ON_CREW"
        )
    return visit, order


async def mark_en_route(
    session: AsyncSession, principal: Principal, visit_id: uuid.UUID
) -> VisitDetail:
    async with session.begin():
        visit, _ = await _working(session, principal, visit_id)
        ensure_visit_transition(visit.status, VisitStatus.EN_ROUTE)
        visit.status = VisitStatus.EN_ROUTE.value
        visit.version += 1
        await _notify_customer(
            session,
            visit,
            NotificationContent(
                kind="visit_changed",
                title="Your technician is on the way",
                body=f"Visit {visit.appointment_number}",
                link=_customer_link(visit),
                entity_type="appointment",
                entity_id=visit.id,
            ),
        )
        await session.flush()
    return await get_visit(session, principal, visit_id)


async def start(session: AsyncSession, principal: Principal, visit_id: uuid.UUID) -> VisitDetail:
    async with session.begin():
        visit, order = await _working(session, principal, visit_id)
        ensure_visit_transition(visit.status, VisitStatus.IN_PROGRESS)
        visit.status = VisitStatus.IN_PROGRESS.value
        visit.started_at = utcnow()
        visit.version += 1
        if order is not None and visit.type == VisitType.INSTALLATION.value:
            await sales.advance_fulfilment(
                session,
                principal.organization_id,
                order.id,
                OrderStatus.INSTALLING,
                actor=principal,
                reason=f"Installation visit {visit.appointment_number} started",
            )
        audit.record(
            session,
            organization_id=visit.organization_id,
            action="appointment.started",
            entity_type="appointment",
            entity_id=visit.id,
            actor=principal,
        )
        await session.flush()
    return await get_visit(session, principal, visit_id)


async def _notify_office(
    session: AsyncSession,
    order: sales.FulfilmentOrder,
    principal: Principal,
    content: NotificationContent,
) -> None:
    """The salesperson who owns the order (if it is not the actor) and every admin."""
    await engagement.notify_role(session, order.organization_id, RoleName.ADMIN, content)
    if order.created_by is not None and order.created_by != principal.user_id:
        await engagement.notify_users(session, order.organization_id, [order.created_by], content)


async def revisit(
    session: AsyncSession, principal: Principal, visit_id: uuid.UUID, reason: str
) -> VisitDetail:
    """The work could not be finished on this visit. The order stays 'installing' with its
    stock reserved, and the office books another visit."""
    async with session.begin():
        visit, order = await _working(session, principal, visit_id)
        ensure_visit_transition(visit.status, VisitStatus.NEEDS_REVISIT)
        visit.status = VisitStatus.NEEDS_REVISIT.value
        visit.revisit_reason = reason
        visit.version += 1
        await session.flush()
        await _release_schedule(session, visit)
        if order is not None:
            await _notify_office(
                session,
                order,
                principal,
                NotificationContent(
                    kind="installation_revisit",
                    title=f"{order.order_number} needs another visit",
                    body=reason,
                    link=f"/app/orders/{order.id}",
                    entity_type="appointment",
                    entity_id=visit.id,
                ),
            )
        audit.record(
            session,
            organization_id=visit.organization_id,
            action="appointment.needs_revisit",
            entity_type="appointment",
            entity_id=visit.id,
            actor=principal,
            after={"reason": reason},
        )
        await session.flush()
    return await get_visit(session, principal, visit_id)


@dataclass(frozen=True, slots=True)
class _Line:
    item: sales.FulfilmentItem
    product: Product
    units: int
    serials: list[str]


def _completion_lines(
    order: sales.FulfilmentOrder, products: dict[uuid.UUID, Product], payload: VisitComplete
) -> list[_Line]:
    """Physical order lines with their (validated, normalised) serial numbers."""
    physical = {i.line_no: i for i in order.items if products[i.product_id].is_stocked}
    serials: dict[int, list[str]] = {}
    errors: list[FieldError] = []
    seen: set[tuple[uuid.UUID, str]] = set()
    for index, entry in enumerate(payload.serials):
        field = f"serials.{index}"
        item = physical.get(entry.line_no)
        if item is None:
            errors.append(FieldError(field=f"{field}.line_no", message="No such product line."))
            continue
        if entry.line_no in serials:
            errors.append(FieldError(field=f"{field}.line_no", message="Line listed twice."))
            continue
        normalised: list[str] = []
        for position, raw in enumerate(entry.serial_numbers):
            try:
                value = normalize_serial(raw)
            except ValueError as exc:
                errors.append(
                    FieldError(field=f"{field}.serial_numbers.{position}", message=str(exc))
                )
                continue
            key = (item.product_id, value)
            if key in seen:
                errors.append(
                    FieldError(field=f"{field}.serial_numbers.{position}", message="Entered twice.")
                )
                continue
            seen.add(key)
            normalised.append(value)
        units = inventory.units(item.quantity)
        if len(entry.serial_numbers) > units:
            errors.append(
                FieldError(
                    field=f"{field}.serial_numbers",
                    message=f"Line {entry.line_no} has only {units} unit(s).",
                )
            )
        serials[entry.line_no] = normalised
    if errors:
        raise BusinessRuleError("Check the serial numbers.", code="SERIALS_INVALID", errors=errors)
    return [
        _Line(
            item=item,
            product=products[item.product_id],
            units=inventory.units(item.quantity),
            serials=serials.get(line_no, []),
        )
        for line_no, item in sorted(physical.items())
    ]


async def complete(
    session: AsyncSession, principal: Principal, visit_id: uuid.UUID, payload: VisitComplete
) -> VisitDetail:
    """Finish a visit after every checklist step is confirmed.

    Installation: the reserved stock is issued, each physical product is registered to the
    customer with its serial numbers, manufacturer warranty and first maintenance date, and
    the order becomes 'installed'. Maintenance: the task is done and the next one is planned.
    Each happens in one transaction."""
    try:
        async with session.begin():
            visit, order = await _working(session, principal, visit_id)
            ensure_visit_transition(visit.status, VisitStatus.COMPLETED)
            if visit.version != payload.version:
                raise ConflictError(
                    "Someone else changed this visit. Reload and try again.",
                    code="VERSION_CONFLICT",
                )
            problem = checklist_problem(
                [(e.label, e.done) for e in payload.checklist], checklist_for(visit.type)
            )
            if problem is not None:
                raise BusinessRuleError(problem, code="CHECKLIST_INCOMPLETE")
            if visit.type == VisitType.INSTALLATION.value:
                if order is None:
                    raise ConflictError("This visit has no order.", code="INVALID_STATE")
                summary = await _complete_installation(session, principal, visit, order, payload)
            else:
                if payload.serials:
                    raise BusinessRuleError(
                        "Serial numbers are recorded when products are installed.",
                        code="SERIALS_INVALID",
                    )
                summary = await _complete_upkeep(session, visit)
            visit.status = VisitStatus.COMPLETED.value
            visit.completed_at = utcnow()
            visit.checklist = [{"label": e.label, "done": e.done} for e in payload.checklist]
            visit.completion_notes = payload.notes or None
            visit.version += 1
            await session.flush()
            if order is not None:
                await sales.advance_fulfilment(
                    session,
                    principal.organization_id,
                    order.id,
                    OrderStatus.INSTALLED,
                    actor=principal,
                    reason=f"Installation visit {visit.appointment_number} completed",
                )
                content = NotificationContent(
                    kind="installation_completed",
                    title=f"Installation complete for {order.order_number}",
                    body=summary,
                    link="/app/assets",
                    entity_type="appointment",
                    entity_id=visit.id,
                )
                customer = await _notify_customer(session, visit, content)
                _email_customer(session, visit, customer, "installation_completed")
                await _notify_office(
                    session,
                    order,
                    principal,
                    NotificationContent(
                        kind="installation_completed",
                        title=f"{order.order_number} installed",
                        body=f"Visit {visit.appointment_number} completed.",
                        link=f"/app/orders/{order.id}",
                        entity_type="appointment",
                        entity_id=visit.id,
                    ),
                )
            else:
                await _notify_customer(
                    session,
                    visit,
                    NotificationContent(
                        kind="visit_changed",
                        title=f"Your {_kind(visit)} is complete",
                        body=summary,
                        link=_customer_link(visit),
                        entity_type="appointment",
                        entity_id=visit.id,
                    ),
                )
            audit.record(
                session,
                organization_id=visit.organization_id,
                action="appointment.completed",
                entity_type="appointment",
                entity_id=visit.id,
                actor=principal,
                after={"type": visit.type, "summary": summary},
            )
            await session.flush()
    except IntegrityError as exc:
        translated = _translate(exc)
        if translated is None:
            raise
        raise translated from exc
    return await get_visit(session, principal, visit_id)


async def _complete_installation(
    session: AsyncSession,
    principal: Principal,
    visit: Appointment,
    order: sales.FulfilmentOrder,
    payload: VisitComplete,
) -> str:
    products = {
        p.id: p
        for p in (
            await session.execute(
                select(Product).where(Product.id.in_([i.product_id for i in order.items]))
            )
        ).scalars()
    }
    lines = _completion_lines(order, products, payload)
    reserved = await inventory.reserved_units(session, [ln.item.id for ln in lines])
    short = [ln.item.sku for ln in lines if reserved.get(ln.item.id, 0) < ln.units]
    if short:
        raise ConflictError(
            f"Stock is not reserved for: {', '.join(short)}.", code="STOCK_NOT_RESERVED"
        )
    await inventory.issue_for_order_items(
        session, principal.organization_id, [ln.item.id for ln in lines], principal.user_id
    )
    installed_on = today_ist()
    for line in lines:
        asset = InstalledAsset(
            organization_id=principal.organization_id,
            customer_id=order.customer_id,
            product_id=line.item.product_id,
            order_id=order.id,
            order_item_id=line.item.id,
            appointment_id=visit.id,
            quantity=line.units,
            site_address=visit.site_address,
            installed_on=installed_on,
        )
        session.add(asset)
        await session.flush()
        session.add_all(
            AssetSerial(
                organization_id=principal.organization_id,
                asset_id=asset.id,
                product_id=line.item.product_id,
                serial_number=serial,
            )
            for serial in line.serials
        )
        if line.product.warranty_months > 0:
            session.add(
                Warranty(
                    organization_id=principal.organization_id,
                    asset_id=asset.id,
                    type="manufacturer",
                    starts_on=installed_on,
                    ends_on=warranty_end(installed_on, line.product.warranty_months),
                    terms=f"{line.product.warranty_months}-month manufacturer warranty "
                    "from the installation date.",
                )
            )
        _plan_maintenance(session, asset, line.product, installed_on)
    return f"{len(lines)} product(s) registered with their warranties."


def _plan_maintenance(
    session: AsyncSession, asset: InstalledAsset, product: Product, from_day: date
) -> None:
    """The next routine maintenance for a product that has an interval."""
    if product.maintenance_interval_months and product.maintenance_task:
        session.add(
            MaintenanceSchedule(
                organization_id=asset.organization_id,
                asset_id=asset.id,
                task=product.maintenance_task,
                due_on=add_months(from_day, product.maintenance_interval_months),
            )
        )


async def _complete_upkeep(session: AsyncSession, visit: Appointment) -> str:
    """Service visit: nothing else changes (the ticket is resolved on its own page).
    Maintenance visit: the task is done and the next one is planned from today."""
    if visit.maintenance_schedule_id is None:
        return f"Visit {visit.appointment_number} completed."
    schedule = await _lock_schedule(session, visit.organization_id, visit.maintenance_schedule_id)
    today = today_ist()
    schedule.status = "done"
    schedule.closed_on = today
    await session.flush()
    asset, product = (
        await session.execute(
            select(InstalledAsset, Product)
            .join(Product, Product.id == InstalledAsset.product_id)
            .where(InstalledAsset.id == schedule.asset_id)
        )
    ).one()
    if asset.status == "active":
        _plan_maintenance(session, asset, product, today)
    return f"{schedule.task} done."


# ------------------------------------------------------------------ installed products


async def _asset_summaries(session: AsyncSession, visit_id: uuid.UUID) -> list[AssetSummary]:
    rows = (
        await session.execute(
            select(InstalledAsset, Product.name)
            .join(Product, Product.id == InstalledAsset.product_id)
            .where(InstalledAsset.appointment_id == visit_id)
            .order_by(InstalledAsset.created_at)
        )
    ).all()
    if not rows:
        return []
    ids = [asset.id for asset, _ in rows]
    serials = await _serials(session, ids)
    ends = await _warranty_ends(session, ids)
    return [
        AssetSummary(
            id=asset.id,
            product_name=name,
            quantity=asset.quantity,
            serial_numbers=serials.get(asset.id, []),
            warranty_ends_on=ends.get(asset.id),
        )
        for asset, name in rows
    ]


async def _serials(session: AsyncSession, asset_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[str]]:
    out: dict[uuid.UUID, list[str]] = {}
    for asset_id, serial in (
        await session.execute(
            select(AssetSerial.asset_id, AssetSerial.serial_number)
            .where(AssetSerial.asset_id.in_(asset_ids))
            .order_by(AssetSerial.created_at, AssetSerial.serial_number)
        )
    ).tuples():
        out.setdefault(asset_id, []).append(serial)
    return out


async def _warranty_ends(
    session: AsyncSession, asset_ids: list[uuid.UUID]
) -> dict[uuid.UUID, date]:
    """The last day any warranty covers each asset."""
    return dict(
        (
            await session.execute(
                select(Warranty.asset_id, func.max(Warranty.ends_on))
                .where(Warranty.asset_id.in_(asset_ids))
                .group_by(Warranty.asset_id)
            )
        )
        .tuples()
        .all()
    )


def _assets_query(principal: Principal) -> tuple[Select[Any], ColumnElement[Any]]:
    """Installed products with their latest warranty end and next maintenance date.
    Returns the query and its warranty-end column (for filtering)."""
    cover = (
        select(Warranty.asset_id, func.max(Warranty.ends_on).label("ends_on"))
        .group_by(Warranty.asset_id)
        .subquery("cover")
    )
    upcoming = (
        select(MaintenanceSchedule.asset_id, func.min(MaintenanceSchedule.due_on).label("due_on"))
        .where(MaintenanceSchedule.status.in_(["upcoming", "scheduled"]))
        .group_by(MaintenanceSchedule.asset_id)
        .subquery("upcoming")
    )
    query: Select[Any] = (
        select(
            InstalledAsset,
            Product.name,
            Product.sku,
            Customer.full_name,
            Order.order_number,
            cover.c.ends_on,
            upcoming.c.due_on,
        )
        .join(Product, Product.id == InstalledAsset.product_id)
        .join(Customer, Customer.id == InstalledAsset.customer_id)
        .outerjoin(Order, Order.id == InstalledAsset.order_id)
        .outerjoin(cover, cover.c.asset_id == InstalledAsset.id)
        .outerjoin(upcoming, upcoming.c.asset_id == InstalledAsset.id)
    )
    return policies.scope_assets(query, principal), cover.c.ends_on


def _asset_item(row: Any, today: date) -> AssetListItem:
    asset, product_name, sku, customer_name, order_number, ends_on, due_on = row
    return AssetListItem(
        id=asset.id,
        product_id=asset.product_id,
        product_name=product_name,
        sku=sku,
        customer_id=asset.customer_id,
        customer_name=customer_name,
        quantity=asset.quantity,
        installed_on=asset.installed_on,
        site_address=asset.site_address,
        status=asset.status,
        warranty_ends_on=ends_on,
        warranty_state=warranty_state(ends_on, today),
        next_maintenance_on=due_on,
        order_id=asset.order_id,
        order_number=order_number,
    )


@dataclass(frozen=True, slots=True)
class AssetFilters:
    q: str | None = None
    customer_id: uuid.UUID | None = None
    warranty: str = "any"
    page: int = 1
    page_size: int = 20


async def list_assets(
    session: AsyncSession, principal: Principal, filters: AssetFilters
) -> tuple[list[AssetListItem], int]:
    today = today_ist()
    query, ends_on = _assets_query(principal)
    if filters.customer_id is not None:
        query = query.where(InstalledAsset.customer_id == filters.customer_id)
    if filters.warranty == "active":
        query = query.where(ends_on >= today)
    elif filters.warranty == "expired":
        query = query.where(ends_on < today)
    elif filters.warranty == "none":
        query = query.where(ends_on.is_(None))
    pattern = like_pattern(filters.q) if filters.q else None
    if pattern is not None:
        serial_match = select(AssetSerial.asset_id).where(
            AssetSerial.serial_number.ilike(pattern, escape="\\")
        )
        matches: list[ColumnElement[bool]] = [
            Product.name.ilike(pattern, escape="\\"),
            Product.sku.ilike(pattern, escape="\\"),
            Customer.full_name.ilike(pattern, escape="\\"),
            Order.order_number.ilike(pattern, escape="\\"),
            InstalledAsset.id.in_(serial_match),
        ]
        query = query.where(or_(*matches))
    async with session.begin():
        total = (
            await session.execute(select(func.count()).select_from(query.subquery()))
        ).scalar_one()
        rows = (
            await session.execute(
                query.order_by(InstalledAsset.installed_on.desc(), InstalledAsset.created_at.desc())
                .offset((filters.page - 1) * filters.page_size)
                .limit(filters.page_size)
            )
        ).all()
    return [_asset_item(row, today) for row in rows], int(total)


async def get_asset(
    session: AsyncSession, principal: Principal, asset_id: uuid.UUID
) -> AssetDetail:
    today = today_ist()
    async with session.begin():
        row = (
            await session.execute(_assets_query(principal)[0].where(InstalledAsset.id == asset_id))
        ).first()
        if row is None:
            raise NotFoundError("Installed product not found.")
        asset: InstalledAsset = row[0]
        serials = (await _serials(session, [asset.id])).get(asset.id, [])
        warranties = list(
            (
                await session.execute(
                    select(Warranty)
                    .where(Warranty.asset_id == asset.id)
                    .order_by(Warranty.starts_on, Warranty.created_at)
                )
            ).scalars()
        )
        maintenance = list(
            (
                await session.execute(
                    select(MaintenanceSchedule)
                    .where(MaintenanceSchedule.asset_id == asset.id)
                    .order_by(MaintenanceSchedule.due_on, MaintenanceSchedule.created_at)
                )
            ).scalars()
        )
        visit_number = None
        if asset.appointment_id is not None:
            visit_number = (
                await session.execute(
                    select(Appointment.appointment_number).where(
                        Appointment.id == asset.appointment_id
                    )
                )
            ).scalar_one_or_none()
    base = _asset_item(row, today)
    return AssetDetail(
        **base.model_dump(),
        serial_numbers=serials,
        warranties=[
            WarrantyRead(
                id=w.id,
                type=w.type,
                starts_on=w.starts_on,
                ends_on=w.ends_on,
                terms=w.terms,
                state=warranty_state(w.ends_on, today),
            )
            for w in warranties
        ],
        maintenance=[
            MaintenanceRead(
                id=m.id,
                task=m.task,
                due_on=m.due_on,
                status=m.status,
                closed_on=m.closed_on,
                skip_reason=m.skip_reason,
                appointment_id=m.appointment_id,
            )
            for m in maintenance
        ],
        appointment_id=asset.appointment_id,
        appointment_number=visit_number,
    )


# ------------------------------------------------------------------ maintenance


@dataclass(frozen=True, slots=True)
class MaintenanceFilters:
    status: str = "due"
    within_days: int = 30
    q: str | None = None
    page: int = 1
    page_size: int = 20


async def list_maintenance(
    session: AsyncSession, principal: Principal, filters: MaintenanceFilters
) -> tuple[list[MaintenanceDueItem], int]:
    """Maintenance tasks for planning. `due` = not yet booked and due within the window
    (overdue included); `open` = due or booked; otherwise one status or everything."""
    today = today_ist()
    query: Select[Any] = (
        select(
            MaintenanceSchedule,
            InstalledAsset,
            Product.name,
            Product.sku,
            Customer.full_name,
            Appointment.appointment_number,
            Appointment.scheduled_start,
        )
        .join(InstalledAsset, InstalledAsset.id == MaintenanceSchedule.asset_id)
        .join(Product, Product.id == InstalledAsset.product_id)
        .join(Customer, Customer.id == InstalledAsset.customer_id)
        .outerjoin(Appointment, Appointment.id == MaintenanceSchedule.appointment_id)
    )
    query = policies.scope_assets(query, principal)
    if filters.status == "due":
        query = query.where(
            MaintenanceSchedule.status == "upcoming",
            MaintenanceSchedule.due_on <= today + timedelta(days=filters.within_days),
        )
    elif filters.status == "open":
        query = query.where(MaintenanceSchedule.status.in_(["upcoming", "scheduled"]))
    elif filters.status != "all":
        query = query.where(MaintenanceSchedule.status == filters.status)
    pattern = like_pattern(filters.q) if filters.q else None
    if pattern is not None:
        matches: list[ColumnElement[bool]] = [
            MaintenanceSchedule.task.ilike(pattern, escape="\\"),
            Product.name.ilike(pattern, escape="\\"),
            Customer.full_name.ilike(pattern, escape="\\"),
            InstalledAsset.site_address.ilike(pattern, escape="\\"),
        ]
        query = query.where(or_(*matches))
    async with session.begin():
        total = (
            await session.execute(select(func.count()).select_from(query.subquery()))
        ).scalar_one()
        rows = (
            await session.execute(
                query.order_by(MaintenanceSchedule.due_on, Product.name)
                .offset((filters.page - 1) * filters.page_size)
                .limit(filters.page_size)
            )
        ).all()
    return [_maintenance_item(row, today) for row in rows], int(total)


def _maintenance_item(row: Any, today: date) -> MaintenanceDueItem:
    schedule, asset, product_name, sku, customer_name, visit_number, visit_start = row
    return MaintenanceDueItem(
        id=schedule.id,
        task=schedule.task,
        due_on=schedule.due_on,
        status=schedule.status,
        overdue=schedule.status == "upcoming" and schedule.due_on < today,
        asset_id=asset.id,
        product_name=product_name,
        sku=sku,
        customer_id=asset.customer_id,
        customer_name=customer_name,
        site_address=asset.site_address,
        appointment_id=schedule.appointment_id,
        appointment_number=visit_number,
        scheduled_start=visit_start,
    )


async def _schedule_with_asset(
    session: AsyncSession, principal: Principal, schedule_id: uuid.UUID
) -> tuple[MaintenanceSchedule, InstalledAsset, Product]:
    """Lock a visible maintenance task and load its product (404 when out of scope)."""
    found = (
        await session.execute(
            policies.scope_assets(
                select(MaintenanceSchedule.id)
                .join(InstalledAsset, InstalledAsset.id == MaintenanceSchedule.asset_id)
                .where(MaintenanceSchedule.id == schedule_id),
                principal,
            )
        )
    ).scalar_one_or_none()
    if found is None:
        raise NotFoundError("Maintenance task not found.")
    schedule = await _lock_schedule(session, principal.organization_id, schedule_id)
    asset, product = (
        await session.execute(
            select(InstalledAsset, Product)
            .join(Product, Product.id == InstalledAsset.product_id)
            .where(InstalledAsset.id == schedule.asset_id)
        )
    ).one()
    return schedule, asset, product


async def book_maintenance(
    session: AsyncSession, principal: Principal, schedule_id: uuid.UUID, payload: VisitCreate
) -> VisitDetail:
    validate_window(payload.scheduled_start, payload.scheduled_end, utcnow())
    try:
        async with session.begin():
            schedule, asset, product = await _schedule_with_asset(session, principal, schedule_id)
            if schedule.status == "scheduled":
                raise ConflictError(
                    "A visit is already booked for this task.", code="VISIT_ALREADY_BOOKED"
                )
            if schedule.status != "upcoming" or asset.status != "active":
                raise ConflictError("This maintenance task is closed.", code="MAINTENANCE_CLOSED")
            visit = await book_visit(
                session,
                principal,
                VisitRequest(
                    type=VisitType.MAINTENANCE,
                    customer_id=asset.customer_id,
                    site_address=payload.site_address or asset.site_address,
                    contact_phone=payload.contact_phone,
                    instructions=payload.instructions,
                    scheduled_start=payload.scheduled_start,
                    scheduled_end=payload.scheduled_end,
                    technician_ids=list(payload.technician_ids),
                    label=f"Maintenance visit for your {product.name}",
                    maintenance_schedule_id=schedule.id,
                ),
            )
            schedule.status = "scheduled"
            schedule.appointment_id = visit.id
            await session.flush()
            visit_id = visit.id
    except IntegrityError as exc:
        translated = _translate(exc)
        if translated is None:
            raise
        raise translated from exc
    return await get_visit(session, principal, visit_id)


async def skip_maintenance(
    session: AsyncSession, principal: Principal, schedule_id: uuid.UUID, reason: str
) -> MaintenanceRead:
    """The customer declined this round (or it is not needed); the next one is planned."""
    async with session.begin():
        schedule, asset, product = await _schedule_with_asset(session, principal, schedule_id)
        if schedule.status == "scheduled":
            raise ConflictError(
                "Cancel the booked visit before skipping this task.", code="VISIT_ALREADY_BOOKED"
            )
        if schedule.status != "upcoming":
            raise ConflictError("This maintenance task is closed.", code="MAINTENANCE_CLOSED")
        today = today_ist()
        schedule.status = "skipped"
        schedule.closed_on = today
        schedule.skip_reason = reason
        await session.flush()
        if asset.status == "active":
            _plan_maintenance(session, asset, product, max(today, schedule.due_on))
        audit.record(
            session,
            organization_id=principal.organization_id,
            action="maintenance.skipped",
            entity_type="maintenance_schedule",
            entity_id=schedule.id,
            actor=principal,
            after={"task": schedule.task, "reason": reason},
        )
        await session.flush()
        return MaintenanceRead(
            id=schedule.id,
            task=schedule.task,
            due_on=schedule.due_on,
            status=schedule.status,
            closed_on=schedule.closed_on,
            skip_reason=schedule.skip_reason,
            appointment_id=schedule.appointment_id,
        )


# ------------------------------------------------------------------ used by support


@dataclass(frozen=True, slots=True)
class AssetBrief:
    """What a service ticket needs to know about an installed product."""

    id: uuid.UUID
    customer_id: uuid.UUID
    product_id: uuid.UUID
    product_name: str
    sku: str
    site_address: str
    installed_on: date
    serial_numbers: tuple[str, ...]
    warranty_ends_on: date | None
    warranty_status: WarrantyCheck


async def asset_brief(
    session: AsyncSession, organization_id: uuid.UUID, asset_id: uuid.UUID, today: date
) -> AssetBrief | None:
    row = (
        await session.execute(
            select(InstalledAsset, Product.name, Product.sku)
            .join(Product, Product.id == InstalledAsset.product_id)
            .where(InstalledAsset.id == asset_id, InstalledAsset.organization_id == organization_id)
        )
    ).first()
    if row is None:
        return None
    asset, product_name, sku = row
    cover = list(
        (
            await session.execute(
                select(Warranty.type, Warranty.starts_on, Warranty.ends_on).where(
                    Warranty.asset_id == asset.id
                )
            )
        ).tuples()
    )
    serials = (await _serials(session, [asset.id])).get(asset.id, [])
    return AssetBrief(
        id=asset.id,
        customer_id=asset.customer_id,
        product_id=asset.product_id,
        product_name=product_name,
        sku=sku,
        site_address=asset.site_address,
        installed_on=asset.installed_on,
        serial_numbers=tuple(serials),
        warranty_ends_on=max((ends for _, _, ends in cover), default=None),
        warranty_status=warranty_status_of(cover, today),
    )


async def active_technician(
    session: AsyncSession, organization_id: uuid.UUID, user_id: uuid.UUID
) -> User | None:
    return (
        await session.execute(_technicians_query(organization_id).where(User.id == user_id))
    ).scalar_one_or_none()


def visits_for_tickets_clause(principal: Principal) -> Select[tuple[uuid.UUID | None]]:
    """Tickets with a visit `principal` is on the crew of (for technician scoping)."""
    return (
        select(Appointment.ticket_id)
        .join(AppointmentTechnician, AppointmentTechnician.appointment_id == Appointment.id)
        .where(
            Appointment.ticket_id.is_not(None),
            AppointmentTechnician.technician_id == principal.user_id,
        )
    )


async def ticket_visits(
    session: AsyncSession, principal: Principal, ticket_id: uuid.UUID
) -> tuple[list[VisitListItem], bool]:
    """Visits for a ticket that `principal` may see, and whether one is still open (in the
    caller's transaction)."""
    visits = list(
        (
            await session.execute(
                select(Appointment)
                .where(
                    Appointment.ticket_id == ticket_id,
                    Appointment.organization_id == principal.organization_id,
                )
                .order_by(Appointment.scheduled_start)
            )
        ).scalars()
    )
    has_open = any(v.status in OPEN_VISIT_STATUSES for v in visits)
    visible = visits  # staff and the ticket's own customer see every visit for it
    if principal.role is RoleName.TECHNICIAN:
        mine = set(
            (
                await session.execute(
                    policies.scope_visits(
                        select(Appointment.id).where(Appointment.ticket_id == ticket_id),
                        principal,
                    )
                )
            ).scalars()
        )
        visible = [v for v in visits if v.id in mine]
    if not visible:
        return [], has_open
    crew = await _crew(session, [v.id for v in visible])
    refs = await _refs(session, visible)
    names = dict(
        (
            await session.execute(
                select(Customer.id, Customer.full_name).where(
                    Customer.id.in_({v.customer_id for v in visible})
                )
            )
        )
        .tuples()
        .all()
    )
    return [
        _list_item(principal, v, names[v.customer_id], refs[v.id], crew.get(v.id, []))
        for v in visible
    ], has_open


# ------------------------------------------------------------------ feedback subjects


@dataclass(frozen=True, slots=True)
class FinishedInstallation:
    """A completed installation visit of the signed-in customer."""

    id: uuid.UUID
    reference: str
    title: str
    customer_id: uuid.UUID
    technician_id: uuid.UUID | None
    finished_at: datetime
    link: str


async def finished_installations_for_customer(
    session: AsyncSession, principal: Principal, visit_id: uuid.UUID | None = None
) -> list[FinishedInstallation]:
    """The customer's completed installation visits (one, when `visit_id` is given), in the
    caller's transaction. Staff get none: feedback comes from customers."""
    if not principal.is_customer or principal.customer_id is None:
        return []
    query = (
        select(Appointment, Order.order_number)
        .outerjoin(Order, Order.id == Appointment.order_id)
        .where(
            Appointment.organization_id == principal.organization_id,
            Appointment.customer_id == principal.customer_id,
            Appointment.type == VisitType.INSTALLATION.value,
            Appointment.status == VisitStatus.COMPLETED.value,
        )
    )
    if visit_id is not None:
        query = query.where(Appointment.id == visit_id)
    rows = (await session.execute(query.order_by(Appointment.completed_at.desc()).limit(50))).all()
    leads: dict[uuid.UUID, uuid.UUID] = {}
    if rows:
        for appointment_id, technician_id in (
            await session.execute(
                select(AppointmentTechnician.appointment_id, AppointmentTechnician.technician_id)
                .where(AppointmentTechnician.appointment_id.in_([a.id for a, _ in rows]))
                .order_by(AppointmentTechnician.appointment_id, AppointmentTechnician.created_at)
            )
        ).tuples():
            leads.setdefault(appointment_id, technician_id)
    return [
        FinishedInstallation(
            id=visit.id,
            reference=visit.appointment_number,
            title=f"Installation for order {order_number}" if order_number else "Installation",
            customer_id=visit.customer_id,
            technician_id=leads.get(visit.id),
            finished_at=visit.completed_at or visit.updated_at,
            link=f"/app/orders/{visit.order_id}" if visit.order_id else "/app/assets",
        )
        for visit, order_number in rows
    ]
