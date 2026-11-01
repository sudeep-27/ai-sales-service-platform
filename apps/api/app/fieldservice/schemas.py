from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import AwareDatetime, Field, StringConstraints, field_validator

from app.core.schemas import InputModel, OutputModel
from app.core.validators import IndianMobile
from app.fieldservice.states import WarrantyState

Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]
Address = Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=300)]
Notes = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]
Instructions = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)]

VisitStatusName = Literal[
    "scheduled", "en_route", "in_progress", "completed", "needs_revisit", "cancelled"
]
VisitTypeName = Literal["installation", "maintenance", "service", "site_survey"]
VisitAction = Literal["reschedule", "cancel", "en_route", "start", "complete", "revisit"]
VisitStatusFilter = Literal[
    "open",
    "finished",
    "all",
    "scheduled",
    "en_route",
    "in_progress",
    "completed",
    "needs_revisit",
    "cancelled",
]
VisitSort = Literal["scheduled_start", "created_at"]


def _distinct(ids: list[uuid.UUID]) -> list[uuid.UUID]:
    if len(set(ids)) != len(ids):
        raise ValueError("A technician can be on the crew only once.")
    return ids


class _Window(InputModel):
    scheduled_start: AwareDatetime
    scheduled_end: AwareDatetime
    technician_ids: list[uuid.UUID] = Field(min_length=1, max_length=5)

    @field_validator("technician_ids")
    @classmethod
    def _crew_once(cls, ids: list[uuid.UUID]) -> list[uuid.UUID]:
        return _distinct(ids)


class InstallationCreate(_Window):
    """Book the installation visit for an order. The crew is checked against every other
    active visit; the database refuses overlapping bookings even under concurrency."""

    order_id: uuid.UUID
    site_address: Address
    contact_phone: IndianMobile | None = None
    instructions: Instructions | None = None


class VisitCreate(_Window):
    """Book a service or maintenance visit; the address defaults to the product's site."""

    site_address: Address | None = None
    contact_phone: IndianMobile | None = None
    instructions: Instructions | None = None


class MaintenanceSkip(InputModel):
    reason: Reason


class VisitReschedule(_Window):
    version: int = Field(ge=1)


class VisitCancel(InputModel):
    reason: Reason


class VisitRevisit(InputModel):
    reason: Reason


class ChecklistEntry(InputModel):
    label: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    done: bool


class SerialEntry(InputModel):
    line_no: int = Field(ge=1, le=1000)
    serial_numbers: list[
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    ] = Field(max_length=100)


class VisitComplete(InputModel):
    version: int = Field(ge=1)
    checklist: list[ChecklistEntry] = Field(max_length=20)
    notes: Notes | None = None
    serials: list[SerialEntry] = Field(default_factory=list, max_length=50)


# ------------------------------------------------------------------ responses


class TechnicianOption(OutputModel):
    id: uuid.UUID
    full_name: str
    phone: str | None
    #: Booked on another active visit overlapping the requested window (None = not asked).
    busy: bool | None = None


class VisitTechnician(OutputModel):
    id: uuid.UUID
    full_name: str
    #: Staff only; customers see names.
    phone: str | None = None


class VisitListItem(OutputModel):
    id: uuid.UUID
    appointment_number: str
    #: installation | maintenance | service | site_survey
    type: str
    #: scheduled | en_route | in_progress | completed | needs_revisit | cancelled
    status: str
    scheduled_start: datetime
    scheduled_end: datetime
    customer_id: uuid.UUID
    customer_name: str
    site_address: str
    order_id: uuid.UUID | None
    order_number: str | None
    ticket_id: uuid.UUID | None = None
    ticket_number: str | None = None
    maintenance_schedule_id: uuid.UUID | None = None
    maintenance_task: str | None = None
    technicians: list[VisitTechnician]


class VisitItem(OutputModel):
    """What to install (no prices)."""

    line_no: int
    product_id: uuid.UUID
    sku: str
    description: str
    quantity: Decimal
    units: int
    #: Physical goods from stock: issued and registered to the customer on completion.
    stocked: bool


class ChecklistItem(OutputModel):
    label: str
    done: bool


class AssetSummary(OutputModel):
    id: uuid.UUID
    product_name: str
    quantity: int
    serial_numbers: list[str]
    warranty_ends_on: date | None


class VisitDetail(VisitListItem):
    """A visit with everything its page needs. `actions` lists what the caller may do now;
    every action endpoint re-checks permission, assignment and state."""

    #: What a service or maintenance visit is about (ticket subject or maintenance task).
    about: str | None = None
    #: The installed product a service or maintenance visit is for.
    product_name: str | None = None
    customer_phone: str | None
    contact_phone: str | None
    #: Internal notes for the crew (not shown to customers).
    instructions: str | None
    checklist: list[ChecklistItem]
    completion_notes: str | None
    revisit_reason: str | None
    started_at: datetime | None
    completed_at: datetime | None
    cancel_reason: str | None
    cancelled_at: datetime | None
    cancelled_by_name: str | None
    created_by_name: str | None
    created_at: datetime
    version: int
    items: list[VisitItem]
    assets: list[AssetSummary]
    actions: list[VisitAction]


class OrderInstallation(OutputModel):
    """The installation side of an order: its visits and whether another can be booked."""

    order_id: uuid.UUID
    order_status: str
    visits: list[VisitListItem]
    can_schedule: bool
    #: Why booking is not possible right now (shown to staff who may book).
    schedule_blocked_reason: str | None
    default_site_address: str | None
    default_contact_phone: str | None


# ------------------------------------------------------------------ installed products


class WarrantyRead(OutputModel):
    id: uuid.UUID
    #: manufacturer | installer | amc
    type: str
    starts_on: date
    ends_on: date
    terms: str | None
    state: WarrantyState


class MaintenanceRead(OutputModel):
    id: uuid.UUID
    task: str
    due_on: date
    #: upcoming | scheduled | done | skipped
    status: str
    closed_on: date | None = None
    skip_reason: str | None = None
    appointment_id: uuid.UUID | None = None


class MaintenanceDueItem(OutputModel):
    """A maintenance task with its product, customer and (if booked) visit."""

    id: uuid.UUID
    task: str
    due_on: date
    status: str
    overdue: bool
    asset_id: uuid.UUID
    product_name: str
    sku: str
    customer_id: uuid.UUID
    customer_name: str
    site_address: str
    appointment_id: uuid.UUID | None
    appointment_number: str | None
    scheduled_start: datetime | None


MaintenanceStatusFilter = Literal["due", "open", "scheduled", "done", "skipped", "all"]


class AssetListItem(OutputModel):
    id: uuid.UUID
    product_id: uuid.UUID
    product_name: str
    sku: str
    customer_id: uuid.UUID
    customer_name: str
    quantity: int
    installed_on: date
    site_address: str
    #: active | replaced | removed
    status: str
    warranty_ends_on: date | None
    warranty_state: WarrantyState
    next_maintenance_on: date | None
    order_id: uuid.UUID | None
    order_number: str | None


class AssetDetail(AssetListItem):
    serial_numbers: list[str]
    warranties: list[WarrantyRead]
    maintenance: list[MaintenanceRead]
    appointment_id: uuid.UUID | None
    appointment_number: str | None


WarrantyFilter = Literal["any", "active", "expired", "none"]
