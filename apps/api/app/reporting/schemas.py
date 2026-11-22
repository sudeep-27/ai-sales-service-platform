"""Response shapes for the business reports (docs/API.md, Reports)."""

from __future__ import annotations

import uuid
from datetime import date, datetime

from app.core.money import Money
from app.core.schemas import OutputModel


class PeriodOut(OutputModel):
    start: date
    end: date
    months: int


class MonthSales(OutputModel):
    month: str  # "2026-10"
    label: str  # "Oct 2026"
    orders: int
    booked: Money
    collected: Money


class AmountRow(OutputModel):
    key: str
    label: str
    count: int
    amount: Money


class ProductRow(OutputModel):
    product_id: uuid.UUID
    sku: str
    name: str
    quantity: str
    amount: Money


class SalesReport(OutputModel):
    orders: int
    booked: Money
    average_order_value: Money | None
    collected: Money
    payments: int
    cancelled_orders: int
    cancelled_value: Money
    #: Snapshot today, whatever the period: unpaid balance on orders that are not cancelled.
    outstanding: Money
    orders_with_balance: int
    #: Payments voided in the period (by void date): recorded by mistake, bounced, or
    #: refunded (an order with payments can only be cancelled after they are voided; the
    #: refund itself is paid outside the system, SECURITY R13).
    voided_payments: int
    voided_value: Money
    monthly: list[MonthSales]
    by_category: list[AmountRow]
    by_salesperson: list[AmountRow]
    top_products: list[ProductRow]


class SourceRow(OutputModel):
    source: str
    label: str
    created: int
    won: int
    lost: int
    conversion_rate: float | None


class PipelineRow(OutputModel):
    status: str
    label: str
    count: int
    estimated_value: Money


class LeadsReport(OutputModel):
    created: int
    quoted: int
    won: int
    lost: int
    still_open: int
    conversion_rate: float | None
    win_rate: float | None
    average_days_to_win: float | None
    by_source: list[SourceRow]
    #: Snapshot today: every open lead, whenever it was created.
    pipeline: list[PipelineRow]


class MonthTickets(OutputModel):
    month: str
    label: str
    raised: int
    resolved: int


class PriorityRow(OutputModel):
    priority: str
    label: str
    resolved: int
    average_hours: float | None
    sla_met: int
    sla_missed: int


class CountRow(OutputModel):
    key: str
    label: str
    count: int


class TriageReport(OutputModel):
    triaged: int
    by_ai: int
    agrees_with_final_category: int
    agreement_rate: float | None
    applied: int
    hazards_flagged: int


class ServiceReport(OutputModel):
    raised: int
    resolved: int
    still_open: int
    sla_met: int
    sla_missed: int
    sla_met_rate: float | None
    average_resolution_hours: float | None
    #: Snapshot now: open tickets whose deadline has already passed.
    open_past_due: int
    monthly: list[MonthTickets]
    by_priority: list[PriorityRow]
    by_category: list[CountRow]
    triage: TriageReport


class TechnicianRow(OutputModel):
    technician_id: uuid.UUID
    name: str
    completed: int
    needs_revisit: int
    upcoming: int
    booked_hours: float
    revisit_rate: float | None
    #: Snapshot now.
    open_tickets: int


class CategoryRuns(OutputModel):
    category: str
    label: str
    runs: int
    quote_requests: int


class RecommendationsReport(OutputModel):
    runs: int
    quote_requests: int
    quote_request_rate: float | None
    by_category: list[CategoryRuns]
    leads_from_recommendations: int
    won_from_recommendations: int
    #: Outcomes: quotations prepared from a recommendation in the period, and where the
    #: quoted product stood in that recommendation's ranking.
    quotations_from_runs: int
    quoted_first_choice: int
    quoted_top_three: int
    quoted_not_recommended: int
    orders_from_runs: int
    first_choice_rate: float | None


class QuotationsReport(OutputModel):
    """Quotations sent in the period (by send date). Superseded versions are left out: a
    revision replaces them, so each offer is counted once, by its latest sent version."""

    sent: int
    sent_value: Money
    accepted: int
    accepted_value: Money
    rejected: int
    #: Past their validity date without a decision.
    expired: int
    #: Sent, still valid, waiting for the customer.
    awaiting_decision: int
    #: accepted / sent (null when nothing was sent).
    conversion_rate: float | None
    #: accepted / (accepted + rejected + expired).
    win_rate_of_decided: float | None
    average_days_to_decision: float | None


class ProductPerformanceRow(OutputModel):
    product_id: uuid.UUID
    sku: str
    name: str
    category: str
    #: Units on orders placed in the period (cancelled orders excluded).
    quantity: str
    orders: int
    #: Line totals incl. GST after discounts.
    revenue: Money
    #: Share of the period's order line revenue (0-1).
    revenue_share: float | None
    #: Sent quotations in the period (latest versions) that included the product.
    quoted: int


class InventoryAlertRow(OutputModel):
    product_id: uuid.UUID
    sku: str
    name: str
    available: int
    reserved: int
    threshold: int
    #: out_of_stock (nothing available) or low_stock (at or below the threshold).
    state: str


class InventoryAlerts(OutputModel):
    """Snapshot now: stocked, not archived products."""

    out_of_stock: int
    low_stock: int
    items: list[InventoryAlertRow]


class OpenTicketsPriority(OutputModel):
    priority: str
    label: str
    open: int
    overdue: int


class OpenTicketsReport(OutputModel):
    """Snapshot now: tickets not yet resolved or closed, whenever they were raised."""

    open: int
    #: Past their resolution deadline.
    overdue: int
    unassigned: int
    oldest_open_days: float | None
    by_priority: list[OpenTicketsPriority]


class FeedbackTechnician(OutputModel):
    technician_id: uuid.UUID | None
    name: str
    responses: int
    average_rating: float | None


class FeedbackComment(OutputModel):
    subject_type: str
    reference: str
    rating: int
    comment: str
    created_at: datetime


class FeedbackReport(OutputModel):
    """Ratings given in the period (by date given)."""

    responses: int
    average_rating: float | None
    #: Count per star, 1 to 5.
    distribution: list[int]
    low_ratings: int
    #: Jobs finished in the period (tickets resolved, installations completed) and how many
    #: of them have been rated so far.
    finished_jobs: int
    rated_jobs: int
    response_rate: float | None
    by_technician: list[FeedbackTechnician]
    recent_comments: list[FeedbackComment]


class ForecastReport(OutputModel):
    available: bool
    months_with_orders: int
    months_needed: int
    message: str


class ReportOverview(OutputModel):
    period: PeriodOut
    generated_at: datetime
    sales: SalesReport
    leads: LeadsReport
    service: ServiceReport
    technicians: list[TechnicianRow]
    recommendations: RecommendationsReport
    quotations: QuotationsReport
    products: list[ProductPerformanceRow]
    inventory: InventoryAlerts
    open_tickets: OpenTicketsReport
    feedback: FeedbackReport
    forecast: ForecastReport
