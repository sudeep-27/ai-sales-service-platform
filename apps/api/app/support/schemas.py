from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import Field, StringConstraints

from app.core.money import Money
from app.core.schemas import InputModel, OutputModel
from app.fieldservice.schemas import VisitListItem
from app.support.states import Category, Priority, SlaState

Subject = Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=150)]
Description = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=10, max_length=4000)
]
Body = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
Note = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=2000)]

TicketAction = Literal[
    "assign",
    "start",
    "hold",
    "resume",
    "resolve",
    "close",
    "close_unresolved",
    "confirm",
    "reopen",
    "comment",
    "internal_note",
    "record_part",
    "book_visit",
    "edit",
    "apply_triage",
    "rerun_triage",
]
TicketStatusFilter = Literal[
    "open", "all", "assigned", "in_progress", "on_hold", "resolved", "closed", "unassigned"
]
TicketSort = Literal["sla_due_at", "created_at", "priority"]


class TicketCreate(InputModel):
    """Raise a ticket. Customers raise their own (portal); staff raise one for a customer
    and may set priority and channel. Priority, SLA and warranty are decided on the server
    for customers."""

    customer_id: uuid.UUID | None = None
    asset_id: uuid.UUID | None = None
    category: Category
    subject: Subject
    description: Description
    priority: Priority | None = None
    channel: Literal["phone", "staff", "email"] | None = None


class TicketUpdate(InputModel):
    """Admin changes: priority (the SLA deadline is recalculated from when the ticket was
    raised), whether the work is chargeable (e.g. goodwill) and the charge."""

    version: int = Field(ge=1)
    priority: Priority | None = None
    category: Category | None = None
    is_chargeable: bool | None = None
    charge_amount: Money | None = Field(default=None, ge=0)


class AssignRequest(InputModel):
    technician_id: uuid.UUID


class ReasonRequest(InputModel):
    reason: Note


class ResolveRequest(InputModel):
    notes: Note


class CloseRequest(InputModel):
    """A note is required when closing a ticket that was never resolved (e.g. duplicate)."""

    notes: Note | None = None


class CommentRequest(InputModel):
    body: Body
    internal: bool = False


class PartRequest(InputModel):
    product_id: uuid.UUID
    quantity: int = Field(ge=1, le=100)


# ------------------------------------------------------------------ responses


class TicketListItem(OutputModel):
    id: uuid.UUID
    ticket_number: str
    subject: str
    category: str
    priority: str
    status: str
    channel: str
    customer_id: uuid.UUID
    customer_name: str
    asset_id: uuid.UUID | None
    product_name: str | None
    assigned_to: uuid.UUID | None
    assignee_name: str | None
    warranty_status: str
    sla_due_at: datetime
    sla_state: SlaState
    created_at: datetime


class TicketCustomer(OutputModel):
    id: uuid.UUID
    full_name: str
    #: Staff and assigned technicians only.
    phone: str | None
    email: str | None


class TicketAsset(OutputModel):
    id: uuid.UUID
    product_name: str
    sku: str
    site_address: str
    installed_on: date
    serial_numbers: list[str]
    warranty_ends_on: date | None


class TriageApply(InputModel):
    version: int = Field(ge=1)


class TicketTriageRead(OutputModel):
    """The current triage suggestion (staff only). `source` is `rules` (keyword classifier)
    or `llm` (an AI model, named in `model`)."""

    id: uuid.UUID
    source: str = Field(description="rules or llm")
    category: str
    urgency: str
    suggested_priority: str
    summary: str
    #: Why this priority: the safety rule, the words found and the category's urgency.
    priority_reason: str
    confidence: float
    symptoms: list[str]
    safety_terms: list[str]
    needs_review: bool
    model: str | None
    prompt_version: str
    fallback_reason: str | None
    #: The ticket already has this category and priority.
    matches_ticket: bool
    created_at: datetime


class TicketEventRead(OutputModel):
    id: uuid.UUID
    event_type: str
    from_value: str | None
    to_value: str | None
    body: str | None
    is_internal: bool
    actor_name: str | None
    #: True when the customer wrote it (shown on their side of the conversation).
    by_customer: bool
    created_at: datetime


class TicketPartRead(OutputModel):
    id: uuid.UUID
    product_id: uuid.UUID
    sku: str
    description: str
    quantity: int
    #: Hidden from technicians.
    unit_price: Money | None
    chargeable: bool
    recorded_by_name: str | None
    created_at: datetime


class TicketDetail(TicketListItem):
    description: str
    is_chargeable: bool
    #: Hidden from technicians.
    charge_amount: Money | None
    #: Value of chargeable parts at the price when used (hidden from technicians).
    parts_value: Money | None
    first_response_at: datetime | None
    resolved_at: datetime | None
    closed_at: datetime | None
    resolution_notes: str | None
    created_by_name: str | None
    version: int
    customer: TicketCustomer
    asset: TicketAsset | None
    events: list[TicketEventRead]
    parts: list[TicketPartRead]
    visits: list[VisitListItem]
    #: Hidden from customers.
    triage: TicketTriageRead | None
    actions: list[TicketAction]


class GuidancePassage(OutputModel):
    """A passage from an approved document (knowledge base), with its source."""

    source_id: uuid.UUID
    title: str
    heading: str
    version: str
    content: str
    #: Technician-only checks (never shown to customers or sales staff).
    for_technicians: bool


class TicketGuidance(OutputModel):
    #: The complaint may be a safety hazard: only the safety notice and safety passages are
    #: given to customers, never troubleshooting steps.
    safety_first: bool
    notice: str | None
    passages: list[GuidancePassage]
    note: str


class PastTicket(OutputModel):
    ticket_number: str
    category: str
    status: str
    created_at: datetime
    resolution_notes: str | None


class TicketBrief(OutputModel):
    """A technician-facing summary assembled from the records and approved documents
    (no AI): what is wrong, with what, how urgent and why, what happened before, what to
    check and what to be careful about."""

    ticket_number: str
    headline: str
    problem: str
    problem_source: str = Field(description="triage (AI or rules suggestion) or extract")
    priority: str
    priority_reason: str
    safety_terms: list[str]
    safety_note: str | None
    product: str | None
    serial_numbers: list[str]
    installed_on: date | None
    warranty: str
    previous_tickets: list[PastTicket]
    visits: list[str]
    parts_used: list[str]
    checks: list[GuidancePassage]
    text: str
