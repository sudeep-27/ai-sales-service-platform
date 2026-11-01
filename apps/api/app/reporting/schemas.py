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
    forecast: ForecastReport
