"""Business reports: read-only aggregate queries over sales, leads, service and field work
(ADR-034). Nothing here writes; every query is scoped to the caller's organisation.

Definitions (also shown on the page and in docs/API.md):

* **Booked** - value of orders placed in the period that are not cancelled (incl. GST).
* **Collected** - payments received in the period that were not voided, whichever order
  they belong to.
* **Leads** - leads created in the period, followed to today: quoted (a quotation was
  sent), won (a quotation was accepted), lost, still open.
* **SLA** - a finished ticket (resolved, or closed) met its deadline if it was resolved or
  closed by `sla_due_at`; the same rule as the ticket page (`support.states.sla_state`).
* **Triage agreement** - the latest suggestion's category equals the ticket's category
  now. It measures agreement with staff, not accuracy: staff may accept a wrong one.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import ColumnElement, Text, and_, exists, extract, func, literal_column, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.catalog.models import Category, Product
from app.core.timeutil import today_ist, utcnow
from app.crm.lead_states import LABELS as LEAD_LABELS
from app.crm.lead_states import OPEN_STATUSES, LeadStatus
from app.crm.models import Lead
from app.feedback.models import Feedback
from app.fieldservice.models import Appointment, AppointmentTechnician
from app.identity.models import Role, User, UserRole
from app.identity.permissions import RoleName
from app.identity.principal import Principal
from app.inventory.models import StockLevel
from app.recommendations.models import RecommendationItem, RecommendationRun
from app.reporting import labels
from app.reporting.periods import (
    DB_TIMEZONE,
    FORECAST_MIN_MONTHS,
    Period,
    average_money,
    forecast_message,
    hours,
    month_key,
    month_label,
    rate,
    resolve_period,
)
from app.reporting.schemas import (
    AmountRow,
    CategoryRuns,
    CountRow,
    FeedbackComment,
    FeedbackReport,
    FeedbackTechnician,
    ForecastReport,
    InventoryAlertRow,
    InventoryAlerts,
    LeadsReport,
    MonthSales,
    MonthTickets,
    OpenTicketsPriority,
    OpenTicketsReport,
    PeriodOut,
    PipelineRow,
    PriorityRow,
    ProductPerformanceRow,
    ProductRow,
    QuotationsReport,
    RecommendationsReport,
    ReportOverview,
    SalesReport,
    ServiceReport,
    SourceRow,
    TechnicianRow,
    TriageReport,
)
from app.sales.models import Order, OrderItem, Payment, Quotation, QuotationItem
from app.support.models import ServiceTicket, TicketEvent, TicketTriage
from app.support.states import OPEN_TICKET_STATUSES

ZERO = Decimal("0")
OPEN_LEAD_VALUES = [s.value for s in LeadStatus if s in OPEN_STATUSES]
OPEN_TICKET_VALUES = sorted(s.value for s in OPEN_TICKET_STATUSES)
UPCOMING_VISIT = ("scheduled", "en_route", "in_progress")


def _month(column: Any) -> ColumnElement[str]:
    """`YYYY-MM` of a timestamp in India time. The two constants are written into the SQL
    (not bound) so the same expression in SELECT and GROUP BY is recognised as equal."""
    zone = literal_column(f"'{DB_TIMEZONE}'", Text())
    return func.to_char(func.timezone(zone, column), literal_column("'YYYY-MM'", Text()))


def _within(column: Any, period: Period) -> ColumnElement[bool]:
    return and_(column >= period.starts_at, column < period.ends_at)


def _money(value: object) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(str(value or 0))


async def overview(
    session: AsyncSession, principal: Principal, start: date | None, end: date | None
) -> ReportOverview:
    period = resolve_period(start, end, today_ist())
    org = principal.organization_id
    now = utcnow()
    async with session.begin():
        sales = await _sales(session, org, period)
        leads = await _leads(session, org, period)
        service = await _service(session, org, period, now)
        technicians = await _technicians(session, org, period)
        recommendations = await _recommendations(session, org, period)
        quotations = await _quotations(session, org, period)
        products = await _products(session, org, period)
        inventory = await _inventory(session, org)
        open_tickets = await _open_tickets(session, org, now)
        feedback = await _feedback(session, org, period)
        forecast = await _forecast(session, org)
    return ReportOverview(
        period=PeriodOut(start=period.start, end=period.end, months=len(period.months)),
        generated_at=now,
        sales=sales,
        leads=leads,
        service=service,
        technicians=technicians,
        recommendations=recommendations,
        quotations=quotations,
        products=products,
        inventory=inventory,
        open_tickets=open_tickets,
        feedback=feedback,
        forecast=forecast,
    )


# --------------------------------------------------------------------------------- sales


async def _sales(session: AsyncSession, org: uuid.UUID, period: Period) -> SalesReport:
    live = Order.status != "cancelled"
    placed = and_(Order.organization_id == org, _within(Order.created_at, period))
    orders, booked, cancelled, cancelled_value = (
        await session.execute(
            select(
                func.count().filter(live),
                func.coalesce(func.sum(Order.grand_total).filter(live), 0),
                func.count().filter(Order.status == "cancelled"),
                func.coalesce(func.sum(Order.grand_total).filter(Order.status == "cancelled"), 0),
            ).where(placed)
        )
    ).one()
    received = and_(
        Payment.organization_id == org,
        Payment.status == "recorded",
        _within(Payment.received_at, period),
    )
    collected, payments = (
        await session.execute(
            select(func.coalesce(func.sum(Payment.amount), 0), func.count()).where(received)
        )
    ).one()
    voided, voided_value = (
        await session.execute(
            select(func.count(), func.coalesce(func.sum(Payment.amount), 0)).where(
                Payment.organization_id == org,
                Payment.status == "voided",
                _within(Payment.voided_at, period),
            )
        )
    ).one()
    outstanding, with_balance = (
        await session.execute(
            select(
                func.coalesce(func.sum(Order.balance_due), 0),
                func.count().filter(Order.balance_due > 0),
            ).where(Order.organization_id == org, live)
        )
    ).one()

    booked_by_month = {
        key: (int(count), _money(total))
        for key, count, total in (
            await session.execute(
                select(_month(Order.created_at), func.count(), func.sum(Order.grand_total))
                .where(placed, live)
                .group_by(_month(Order.created_at))
            )
        )
        .tuples()
        .all()
    }
    collected_by_month = {
        key: _money(total)
        for key, total in (
            await session.execute(
                select(_month(Payment.received_at), func.sum(Payment.amount))
                .where(received)
                .group_by(_month(Payment.received_at))
            )
        )
        .tuples()
        .all()
    }
    monthly: list[MonthSales] = []
    for first in period.months:
        key = month_key(first)
        count, total = booked_by_month.get(key, (0, ZERO))
        monthly.append(
            MonthSales(
                month=key,
                label=month_label(first),
                orders=count,
                booked=total,
                collected=collected_by_month.get(key, ZERO),
            )
        )

    line_value = func.sum(OrderItem.line_total)
    by_category = [
        AmountRow(key=slug, label=name, count=int(count), amount=_money(total))
        for slug, name, count, total in (
            await session.execute(
                select(
                    Category.slug, Category.name, func.count(func.distinct(Order.id)), line_value
                )
                .select_from(OrderItem)
                .join(Order, Order.id == OrderItem.order_id)
                .join(Product, Product.id == OrderItem.product_id)
                .join(Category, Category.id == Product.category_id)
                .where(placed, live)
                .group_by(Category.slug, Category.name)
                .order_by(line_value.desc(), Category.name)
            )
        )
        .tuples()
        .all()
    ]
    top_products = [
        ProductRow(
            product_id=product_id,
            sku=sku,
            name=name,
            quantity=format(qty.normalize(), "f"),
            amount=_money(total),
        )
        for product_id, sku, name, qty, total in (
            await session.execute(
                select(
                    Product.id, Product.sku, Product.name, func.sum(OrderItem.quantity), line_value
                )
                .select_from(OrderItem)
                .join(Order, Order.id == OrderItem.order_id)
                .join(Product, Product.id == OrderItem.product_id)
                .where(placed, live)
                .group_by(Product.id, Product.sku, Product.name)
                .order_by(line_value.desc(), Product.name)
                .limit(5)
            )
        )
        .tuples()
        .all()
    ]
    # Credited to whoever prepared the accepted quotation.
    order_value = func.sum(Order.grand_total)
    by_salesperson = [
        AmountRow(
            key=str(user_id) if user_id else "none",
            label=name or "Not recorded",
            count=int(count),
            amount=_money(total),
        )
        for user_id, name, count, total in (
            await session.execute(
                select(User.id, User.full_name, func.count(), order_value)
                .select_from(Order)
                .outerjoin(Quotation, Quotation.id == Order.quotation_id)
                .outerjoin(User, User.id == Quotation.created_by)
                .where(placed, live)
                .group_by(User.id, User.full_name)
                .order_by(order_value.desc(), User.full_name)
            )
        )
        .tuples()
        .all()
    ]
    booked_total = _money(booked)
    return SalesReport(
        orders=int(orders),
        booked=booked_total,
        average_order_value=average_money(booked_total, int(orders)),
        collected=_money(collected),
        payments=int(payments),
        cancelled_orders=int(cancelled),
        cancelled_value=_money(cancelled_value),
        outstanding=_money(outstanding),
        orders_with_balance=int(with_balance),
        voided_payments=int(voided),
        voided_value=_money(voided_value),
        monthly=monthly,
        by_category=by_category,
        by_salesperson=by_salesperson,
        top_products=top_products,
    )


# --------------------------------------------------------------------------------- leads


async def _leads(session: AsyncSession, org: uuid.UUID, period: Period) -> LeadsReport:
    cohort = and_(Lead.organization_id == org, _within(Lead.created_at, period))
    was_quoted = or_(
        Lead.status == "won",
        exists().where(Quotation.lead_id == Lead.id, Quotation.sent_at.is_not(None)),
    )
    won, lost = Lead.status == "won", Lead.status == "lost"
    is_open = Lead.status.in_(OPEN_LEAD_VALUES)
    days_to_win = func.avg(extract("epoch", Lead.closed_at - Lead.created_at)).filter(won)
    created, quoted, won_count, lost_count, still_open, win_seconds = (
        await session.execute(
            select(
                func.count(),
                func.count().filter(was_quoted),
                func.count().filter(won),
                func.count().filter(lost),
                func.count().filter(is_open),
                days_to_win,
            ).where(cohort)
        )
    ).one()
    source_rows = {
        source: (int(c), int(w), int(lo))
        for source, c, w, lo in (
            await session.execute(
                select(
                    Lead.source, func.count(), func.count().filter(won), func.count().filter(lost)
                )
                .where(cohort)
                .group_by(Lead.source)
            )
        )
        .tuples()
        .all()
    }
    by_source = [
        SourceRow(
            source=source,
            label=labels.LEAD_SOURCES.get(source, source),
            created=c,
            won=w,
            lost=lo,
            conversion_rate=rate(w, c),
        )
        for source, (c, w, lo) in sorted(source_rows.items(), key=lambda kv: (-kv[1][0], kv[0]))
    ]
    pipeline_rows = {
        status: (int(count), _money(value))
        for status, count, value in (
            await session.execute(
                select(Lead.status, func.count(), func.coalesce(func.sum(Lead.estimated_value), 0))
                .where(Lead.organization_id == org, is_open)
                .group_by(Lead.status)
            )
        )
        .tuples()
        .all()
    }
    pipeline = [
        PipelineRow(
            status=status,
            label=LEAD_LABELS[LeadStatus(status)],
            count=pipeline_rows.get(status, (0, ZERO))[0],
            estimated_value=pipeline_rows.get(status, (0, ZERO))[1],
        )
        for status in OPEN_LEAD_VALUES
    ]
    created_n, won_n, lost_n = int(created), int(won_count), int(lost_count)
    return LeadsReport(
        created=created_n,
        quoted=int(quoted),
        won=won_n,
        lost=lost_n,
        still_open=int(still_open),
        conversion_rate=rate(won_n, created_n),
        win_rate=rate(won_n, won_n + lost_n),
        average_days_to_win=(None if win_seconds is None else round(float(win_seconds) / 86400, 1)),
        by_source=by_source,
        pipeline=pipeline,
    )


# ------------------------------------------------------------------------------- service


async def _service(
    session: AsyncSession, org: uuid.UUID, period: Period, now: datetime
) -> ServiceReport:
    raised_in = and_(
        ServiceTicket.organization_id == org, _within(ServiceTicket.created_at, period)
    )
    finished = ServiceTicket.status.in_(("resolved", "closed"))
    done_at = func.coalesce(ServiceTicket.resolved_at, ServiceTicket.closed_at)
    met = and_(finished, done_at <= ServiceTicket.sla_due_at)
    missed = and_(finished, done_at > ServiceTicket.sla_due_at)
    resolved = ServiceTicket.resolved_at.is_not(None)
    resolve_seconds = func.avg(
        extract("epoch", ServiceTicket.resolved_at - ServiceTicket.created_at)
    ).filter(resolved)
    raised, resolved_n, still_open, met_n, missed_n, avg_seconds = (
        await session.execute(
            select(
                func.count(),
                func.count().filter(resolved),
                func.count().filter(ServiceTicket.status.in_(OPEN_TICKET_VALUES)),
                func.count().filter(met),
                func.count().filter(missed),
                resolve_seconds,
            ).where(raised_in)
        )
    ).one()
    open_past_due = (
        await session.execute(
            select(func.count()).where(
                ServiceTicket.organization_id == org,
                ServiceTicket.status.in_(OPEN_TICKET_VALUES),
                ServiceTicket.sla_due_at < now,
            )
        )
    ).scalar_one()

    raised_by_month = {
        key: int(count)
        for key, count in (
            await session.execute(
                select(_month(ServiceTicket.created_at), func.count())
                .where(raised_in)
                .group_by(_month(ServiceTicket.created_at))
            )
        )
        .tuples()
        .all()
    }
    resolved_by_month = {
        key: int(count)
        for key, count in (
            await session.execute(
                select(_month(ServiceTicket.resolved_at), func.count())
                .where(
                    ServiceTicket.organization_id == org,
                    _within(ServiceTicket.resolved_at, period),
                )
                .group_by(_month(ServiceTicket.resolved_at))
            )
        )
        .tuples()
        .all()
    }
    monthly = [
        MonthTickets(
            month=month_key(first),
            label=month_label(first),
            raised=raised_by_month.get(month_key(first), 0),
            resolved=resolved_by_month.get(month_key(first), 0),
        )
        for first in period.months
    ]

    priority_rows = {
        priority: (int(r), s, int(m), int(x))
        for priority, r, s, m, x in (
            await session.execute(
                select(
                    ServiceTicket.priority,
                    func.count().filter(resolved),
                    resolve_seconds,
                    func.count().filter(met),
                    func.count().filter(missed),
                )
                .where(raised_in)
                .group_by(ServiceTicket.priority)
            )
        )
        .tuples()
        .all()
    }
    by_priority = [
        PriorityRow(
            priority=priority,
            label=label,
            resolved=priority_rows.get(priority, (0, None, 0, 0))[0],
            average_hours=hours(priority_rows.get(priority, (0, None, 0, 0))[1]),
            sla_met=priority_rows.get(priority, (0, None, 0, 0))[2],
            sla_missed=priority_rows.get(priority, (0, None, 0, 0))[3],
        )
        for priority, label in labels.PRIORITIES.items()
    ]
    by_category = [
        CountRow(key=category, label=labels.TICKET_CATEGORIES.get(category, category), count=n)
        for category, n in (
            await session.execute(
                select(ServiceTicket.category, func.count())
                .where(raised_in)
                .group_by(ServiceTicket.category)
                .order_by(func.count().desc(), ServiceTicket.category)
            )
        )
        .tuples()
        .all()
    ]

    met_count, missed_count = int(met_n), int(missed_n)
    return ServiceReport(
        raised=int(raised),
        resolved=int(resolved_n),
        still_open=int(still_open),
        sla_met=met_count,
        sla_missed=missed_count,
        sla_met_rate=rate(met_count, met_count + missed_count),
        average_resolution_hours=hours(avg_seconds),
        open_past_due=int(open_past_due),
        monthly=monthly,
        by_priority=by_priority,
        by_category=by_category,
        triage=await _triage(session, org, raised_in),
    )


async def _triage(
    session: AsyncSession, org: uuid.UUID, raised_in: ColumnElement[bool]
) -> TriageReport:
    latest = (
        select(
            TicketTriage.ticket_id,
            TicketTriage.category,
            TicketTriage.source,
            TicketTriage.safety_terms,
        )
        .where(TicketTriage.organization_id == org)
        .distinct(TicketTriage.ticket_id)
        .order_by(TicketTriage.ticket_id, TicketTriage.created_at.desc())
        .subquery()
    )
    triaged, by_ai, agrees, hazards = (
        await session.execute(
            select(
                func.count(),
                func.count().filter(latest.c.source == "llm"),
                func.count().filter(latest.c.category == ServiceTicket.category),
                func.count().filter(func.jsonb_array_length(latest.c.safety_terms) > 0),
            )
            .select_from(ServiceTicket)
            .join(latest, latest.c.ticket_id == ServiceTicket.id)
            .where(raised_in)
        )
    ).one()
    applied = (
        await session.execute(
            select(func.count(func.distinct(TicketEvent.ticket_id)))
            .select_from(TicketEvent)
            .join(ServiceTicket, ServiceTicket.id == TicketEvent.ticket_id)
            .where(raised_in, TicketEvent.event_type == "triage_applied")
        )
    ).scalar_one()
    triaged_n, agrees_n = int(triaged), int(agrees)
    return TriageReport(
        triaged=triaged_n,
        by_ai=int(by_ai),
        agrees_with_final_category=agrees_n,
        agreement_rate=rate(agrees_n, triaged_n),
        applied=int(applied),
        hazards_flagged=int(hazards),
    )


# --------------------------------------------------------------------------- technicians


async def _technicians(
    session: AsyncSession, org: uuid.UUID, period: Period
) -> list[TechnicianRow]:
    """Every active technician (zeros included), plus anyone who had visits in the period."""
    visit_stats = {
        tech_id: (int(done), int(revisit), int(upcoming), secs)
        for tech_id, done, revisit, upcoming, secs in (
            await session.execute(
                select(
                    AppointmentTechnician.technician_id,
                    func.count().filter(Appointment.status == "completed"),
                    func.count().filter(Appointment.status == "needs_revisit"),
                    func.count().filter(Appointment.status.in_(UPCOMING_VISIT)),
                    func.coalesce(
                        func.sum(
                            extract(
                                "epoch", Appointment.scheduled_end - Appointment.scheduled_start
                            )
                        ),
                        0,
                    ),
                )
                .join(Appointment, Appointment.id == AppointmentTechnician.appointment_id)
                .where(
                    AppointmentTechnician.organization_id == org,
                    Appointment.status != "cancelled",
                    _within(Appointment.scheduled_start, period),
                )
                .group_by(AppointmentTechnician.technician_id)
            )
        )
        .tuples()
        .all()
    }
    open_tickets = {
        tech_id: int(n)
        for tech_id, n in (
            await session.execute(
                select(ServiceTicket.assigned_to, func.count())
                .where(
                    ServiceTicket.organization_id == org,
                    ServiceTicket.assigned_to.is_not(None),
                    ServiceTicket.status.in_(OPEN_TICKET_VALUES),
                )
                .group_by(ServiceTicket.assigned_to)
            )
        )
        .tuples()
        .all()
    }
    is_technician = (
        select(UserRole.user_id)
        .join(Role, Role.id == UserRole.role_id)
        .where(Role.name == RoleName.TECHNICIAN.value)
    )
    include = and_(User.is_active.is_(True), User.id.in_(is_technician))
    if visit_stats:
        include = or_(include, User.id.in_(list(visit_stats)))
    people = (
        (
            await session.execute(
                select(User.id, User.full_name)
                .where(User.organization_id == org, include)
                .order_by(User.full_name)
            )
        )
        .tuples()
        .all()
    )
    rows = []
    for user_id, name in people:
        done, revisit, upcoming, secs = visit_stats.get(user_id, (0, 0, 0, 0))
        rows.append(
            TechnicianRow(
                technician_id=user_id,
                name=name,
                completed=done,
                needs_revisit=revisit,
                upcoming=upcoming,
                booked_hours=hours(secs) or 0.0,
                revisit_rate=rate(revisit, done + revisit),
                open_tickets=open_tickets.get(user_id, 0),
            )
        )
    return rows


# ------------------------------------------------------------------------ recommendations


async def _recommendations(
    session: AsyncSession, org: uuid.UUID, period: Period
) -> RecommendationsReport:
    requested = RecommendationRun.quote_requested_at.is_not(None)
    rows = [
        CategoryRuns(category=slug, label=name, runs=int(runs), quote_requests=int(quotes))
        for slug, name, runs, quotes in (
            await session.execute(
                select(
                    RecommendationRun.category_slug,
                    Category.name,
                    func.count(),
                    func.count().filter(requested),
                )
                .join(Category, Category.id == RecommendationRun.category_id)
                .where(
                    RecommendationRun.organization_id == org,
                    _within(RecommendationRun.created_at, period),
                )
                .group_by(RecommendationRun.category_slug, Category.name)
                .order_by(func.count().desc(), Category.name)
            )
        )
        .tuples()
        .all()
    ]
    leads_created, leads_won = (
        await session.execute(
            select(func.count(), func.count().filter(Lead.status == "won")).where(
                Lead.organization_id == org,
                Lead.source == "recommendation",
                _within(Lead.created_at, period),
            )
        )
    ).one()
    runs = sum(r.runs for r in rows)
    quotes = sum(r.quote_requests for r in rows)
    outcomes = await _recommendation_outcomes(session, org, period)
    return RecommendationsReport(
        runs=runs,
        quote_requests=quotes,
        quote_request_rate=rate(quotes, runs),
        by_category=rows,
        leads_from_recommendations=int(leads_created),
        won_from_recommendations=int(leads_won),
        quotations_from_runs=outcomes.quotations,
        quoted_first_choice=outcomes.first,
        quoted_top_three=outcomes.top_three,
        quoted_not_recommended=outcomes.not_recommended,
        orders_from_runs=outcomes.ordered,
        first_choice_rate=rate(outcomes.first, outcomes.quotations),
    )


@dataclass(frozen=True, slots=True)
class _Outcomes:
    quotations: int
    first: int
    top_three: int
    not_recommended: int
    ordered: int


async def _recommendation_outcomes(
    session: AsyncSession, org: uuid.UUID, period: Period
) -> _Outcomes:
    """For each quotation prepared from a recommendation (first revision, created in the
    period): the best rank, in that recommendation, of a product the quotation contains,
    and whether the quotation number became an order."""
    best_rank = (
        select(func.min(RecommendationItem.rank))
        .join(QuotationItem, QuotationItem.product_id == RecommendationItem.product_id)
        .where(
            RecommendationItem.run_id == Quotation.recommendation_run_id,
            RecommendationItem.is_excluded.is_(False),
            QuotationItem.quotation_id == Quotation.id,
        )
        .correlate(Quotation)
        .scalar_subquery()
    )
    revision = aliased(Quotation)
    ordered = exists(
        select(Order.id)
        .join(revision, revision.id == Order.quotation_id)
        .where(
            revision.organization_id == Quotation.organization_id,
            revision.quotation_number == Quotation.quotation_number,
        )
        .correlate(Quotation)
    )
    rows = (
        await session.execute(
            select(best_rank, ordered).where(
                Quotation.organization_id == org,
                Quotation.recommendation_run_id.is_not(None),
                Quotation.parent_quotation_id.is_(None),
                _within(Quotation.created_at, period),
            )
        )
    ).all()
    ranks = [rank for rank, _ in rows]
    return _Outcomes(
        quotations=len(rows),
        first=sum(1 for r in ranks if r == 1),
        top_three=sum(1 for r in ranks if r is not None and r <= 3),
        not_recommended=sum(1 for r in ranks if r is None),
        ordered=sum(1 for _, was_ordered in rows if was_ordered),
    )


# ------------------------------------------------------------------------------ forecast


async def _forecast(session: AsyncSession, org: uuid.UUID) -> ForecastReport:
    months = int(
        (
            await session.execute(
                select(func.count(func.distinct(_month(Order.created_at)))).where(
                    Order.organization_id == org, Order.status != "cancelled"
                )
            )
        ).scalar_one()
    )
    return ForecastReport(
        available=False,
        months_with_orders=months,
        months_needed=FORECAST_MIN_MONTHS,
        message=forecast_message(months),
    )


# ----------------------------------------------------------------------------- quotations


async def _quotations(session: AsyncSession, org: uuid.UUID, period: Period) -> QuotationsReport:
    today = today_ist()
    sent_in = and_(
        Quotation.organization_id == org,
        _within(Quotation.sent_at, period),
        Quotation.status != "superseded",
    )
    accepted = Quotation.status.in_(("accepted", "converted"))
    rejected = Quotation.status == "rejected"
    expired = or_(
        Quotation.status == "expired",
        and_(Quotation.status == "sent", Quotation.valid_until < today),
    )
    waiting = and_(Quotation.status == "sent", Quotation.valid_until >= today)
    decided_seconds = func.avg(extract("epoch", Quotation.decided_at - Quotation.sent_at)).filter(
        or_(accepted, rejected), Quotation.decided_at.is_not(None)
    )
    sent, sent_value, won, won_value, lost, lapsed, open_, seconds = (
        await session.execute(
            select(
                func.count(),
                func.coalesce(func.sum(Quotation.grand_total), 0),
                func.count().filter(accepted),
                func.coalesce(func.sum(Quotation.grand_total).filter(accepted), 0),
                func.count().filter(rejected),
                func.count().filter(expired),
                func.count().filter(waiting),
                decided_seconds,
            ).where(sent_in)
        )
    ).one()
    won_n, decided = int(won), int(won) + int(lost) + int(lapsed)
    return QuotationsReport(
        sent=int(sent),
        sent_value=_money(sent_value),
        accepted=won_n,
        accepted_value=_money(won_value),
        rejected=int(lost),
        expired=int(lapsed),
        awaiting_decision=int(open_),
        conversion_rate=rate(won_n, int(sent)),
        win_rate_of_decided=rate(won_n, decided),
        average_days_to_decision=None if seconds is None else round(float(seconds) / 86400, 1),
    )


# ------------------------------------------------------------------------------- products


async def _products(
    session: AsyncSession, org: uuid.UUID, period: Period, limit: int = 10
) -> list[ProductPerformanceRow]:
    placed = and_(
        Order.organization_id == org, _within(Order.created_at, period), Order.status != "cancelled"
    )
    total = _money(
        (
            await session.execute(
                select(func.coalesce(func.sum(OrderItem.line_total), 0))
                .join(Order, Order.id == OrderItem.order_id)
                .where(placed)
            )
        ).scalar_one()
    )
    quoted_counts = (
        select(QuotationItem.product_id, func.count(func.distinct(Quotation.id)).label("n"))
        .join(Quotation, Quotation.id == QuotationItem.quotation_id)
        .where(
            Quotation.organization_id == org,
            _within(Quotation.sent_at, period),
            Quotation.status != "superseded",
        )
        .group_by(QuotationItem.product_id)
        .subquery()
    )
    revenue = func.sum(OrderItem.line_total)
    rows = (
        await session.execute(
            select(
                Product.id,
                Product.sku,
                Product.name,
                Category.name,
                func.sum(OrderItem.quantity),
                func.count(func.distinct(Order.id)),
                revenue,
                func.coalesce(func.max(quoted_counts.c.n), 0),
            )
            .select_from(OrderItem)
            .join(Order, Order.id == OrderItem.order_id)
            .join(Product, Product.id == OrderItem.product_id)
            .join(Category, Category.id == Product.category_id)
            .outerjoin(quoted_counts, quoted_counts.c.product_id == Product.id)
            .where(placed)
            .group_by(Product.id, Product.sku, Product.name, Category.name)
            .order_by(revenue.desc(), Product.name)
            .limit(limit)
        )
    ).all()
    return [
        ProductPerformanceRow(
            product_id=product_id,
            sku=sku,
            name=name,
            category=category,
            quantity=format(Decimal(qty).normalize(), "f"),
            orders=int(orders),
            revenue=_money(amount),
            revenue_share=round(float(_money(amount) / total), 4) if total else None,
            quoted=int(quoted),
        )
        for product_id, sku, name, category, qty, orders, amount, quoted in rows
    ]


# ------------------------------------------------------------------------------ inventory


async def _inventory(session: AsyncSession, org: uuid.UUID, limit: int = 10) -> InventoryAlerts:
    levels = (
        select(
            StockLevel.product_id.label("product_id"),
            func.sum(StockLevel.on_hand).label("on_hand"),
            func.sum(StockLevel.reserved).label("reserved"),
        )
        .where(StockLevel.organization_id == org)
        .group_by(StockLevel.product_id)
        .subquery()
    )
    available = func.coalesce(levels.c.on_hand, 0) - func.coalesce(levels.c.reserved, 0)
    stocked = and_(
        Product.organization_id == org,
        Product.is_stocked.is_(True),
        Product.archived_at.is_(None),
    )
    out = available <= 0
    low = and_(
        available > 0, Product.low_stock_threshold > 0, available <= Product.low_stock_threshold
    )
    out_n, low_n = (
        await session.execute(
            select(func.count().filter(out), func.count().filter(low))
            .select_from(Product)
            .outerjoin(levels, levels.c.product_id == Product.id)
            .where(stocked)
        )
    ).one()
    rows = (
        await session.execute(
            select(
                Product.id,
                Product.sku,
                Product.name,
                available,
                func.coalesce(levels.c.reserved, 0),
                Product.low_stock_threshold,
            )
            .select_from(Product)
            .outerjoin(levels, levels.c.product_id == Product.id)
            .where(stocked, or_(out, low))
            .order_by(available, Product.name)
            .limit(limit)
        )
    ).all()
    return InventoryAlerts(
        out_of_stock=int(out_n),
        low_stock=int(low_n),
        items=[
            InventoryAlertRow(
                product_id=pid,
                sku=sku,
                name=name,
                available=int(avail),
                reserved=int(reserved),
                threshold=int(threshold),
                state="out_of_stock" if avail <= 0 else "low_stock",
            )
            for pid, sku, name, avail, reserved, threshold in rows
        ],
    )


# --------------------------------------------------------------------------- open tickets


async def _open_tickets(session: AsyncSession, org: uuid.UUID, now: datetime) -> OpenTicketsReport:
    is_open = and_(
        ServiceTicket.organization_id == org, ServiceTicket.status.in_(OPEN_TICKET_VALUES)
    )
    overdue = ServiceTicket.sla_due_at < now
    total, overdue_n, unassigned, oldest = (
        await session.execute(
            select(
                func.count(),
                func.count().filter(overdue),
                func.count().filter(ServiceTicket.assigned_to.is_(None)),
                func.min(ServiceTicket.created_at),
            ).where(is_open)
        )
    ).one()
    per_priority = {
        priority: (int(n), int(late))
        for priority, n, late in (
            await session.execute(
                select(ServiceTicket.priority, func.count(), func.count().filter(overdue))
                .where(is_open)
                .group_by(ServiceTicket.priority)
            )
        )
        .tuples()
        .all()
    }
    return OpenTicketsReport(
        open=int(total),
        overdue=int(overdue_n),
        unassigned=int(unassigned),
        oldest_open_days=None
        if oldest is None
        else round((now - oldest).total_seconds() / 86400, 1),
        by_priority=[
            OpenTicketsPriority(
                priority=priority,
                label=label,
                open=per_priority.get(priority, (0, 0))[0],
                overdue=per_priority.get(priority, (0, 0))[1],
            )
            for priority, label in labels.PRIORITIES.items()
        ],
    )


# ------------------------------------------------------------------------------- feedback


async def _feedback(session: AsyncSession, org: uuid.UUID, period: Period) -> FeedbackReport:
    given = and_(Feedback.organization_id == org, _within(Feedback.created_at, period))
    responses, average, low = (
        await session.execute(
            select(
                func.count(),
                func.avg(Feedback.rating),
                func.count().filter(Feedback.follow_up_required.is_(True)),
            ).where(given)
        )
    ).one()
    stars = dict(
        (
            await session.execute(
                select(Feedback.rating, func.count()).where(given).group_by(Feedback.rating)
            )
        )
        .tuples()
        .all()
    )
    rated = exists().where(Feedback.subject_id == ServiceTicket.id)
    finished_at = func.coalesce(ServiceTicket.resolved_at, ServiceTicket.closed_at)
    tickets, tickets_rated = (
        await session.execute(
            select(func.count(), func.count().filter(rated)).where(
                ServiceTicket.organization_id == org, _within(finished_at, period)
            )
        )
    ).one()
    visit_rated = exists().where(Feedback.subject_id == Appointment.id)
    visits, visits_rated = (
        await session.execute(
            select(func.count(), func.count().filter(visit_rated)).where(
                Appointment.organization_id == org,
                Appointment.type == "installation",
                Appointment.status == "completed",
                _within(Appointment.completed_at, period),
            )
        )
    ).one()
    by_technician = [
        FeedbackTechnician(
            technician_id=tech_id,
            name=name or "Not recorded",
            responses=int(n),
            average_rating=None if avg is None else round(float(avg), 2),
        )
        for tech_id, name, n, avg in (
            await session.execute(
                select(
                    Feedback.technician_id, User.full_name, func.count(), func.avg(Feedback.rating)
                )
                .outerjoin(User, User.id == Feedback.technician_id)
                .where(given)
                .group_by(Feedback.technician_id, User.full_name)
                .order_by(func.count().desc(), User.full_name)
            )
        )
        .tuples()
        .all()
    ]
    comments = [
        FeedbackComment(
            subject_type=f.subject_type,
            reference=f.reference,
            rating=f.rating,
            comment=f.comment or "",
            created_at=f.created_at,
        )
        for f in (
            await session.execute(
                select(Feedback)
                .where(given, Feedback.comment.is_not(None))
                .order_by(Feedback.created_at.desc())
                .limit(5)
            )
        ).scalars()
    ]
    finished, rated_jobs = int(tickets) + int(visits), int(tickets_rated) + int(visits_rated)
    return FeedbackReport(
        responses=int(responses),
        average_rating=None if average is None else round(float(average), 2),
        distribution=[int(stars.get(star, 0)) for star in range(1, 6)],
        low_ratings=int(low),
        finished_jobs=finished,
        rated_jobs=rated_jobs,
        response_rate=rate(rated_jobs, finished),
        by_technician=by_technician,
        recent_comments=comments,
    )
