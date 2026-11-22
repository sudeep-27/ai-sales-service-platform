from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import AwareDatetime, Field, StringConstraints, model_validator

from app.core.money import Money
from app.core.schemas import InputModel, OutputModel
from app.core.validators import Email, IndianMobile, PersonName
from app.crm.lead_states import LeadStatus

City = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=80)]
Notes = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]
Summary = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]
Outcome = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=300)]
CategorySlug = Annotated[
    str, StringConstraints(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=80)
]
NonNegativeMoney = Annotated[Money, Field(ge=0)]
LeadSource = Literal[
    "website", "recommendation", "assistant", "phone", "walk_in", "referral", "other"
]
ManualActivity = Literal["call", "visit", "whatsapp", "email", "note"]
LeadSort = Literal[
    "customer_name", "status", "score", "estimated_value", "next_follow_up_at", "created_at"
]


class LeadCreate(InputModel):
    customer_name: PersonName
    phone: IndianMobile
    email: Email | None = None
    city: City
    category_slug: CategorySlug
    source: LeadSource = "phone"
    estimated_value: NonNegativeMoney | None = None
    next_follow_up_at: AwareDatetime
    #: Admins may assign anyone who sells; a salesperson may only assign to themself.
    assigned_to: uuid.UUID | None = None
    requirements_complete: bool = False
    notes: Notes | None = None


class LeadUpdate(InputModel):
    version: int = Field(ge=1)
    city: City | None = None
    category_slug: CategorySlug | None = None
    estimated_value: NonNegativeMoney | None = None
    next_follow_up_at: AwareDatetime | None = None
    requirements_complete: bool | None = None
    notes: Notes | None = None


#: Fields of LeadUpdate that may be cleared with null.
NULLABLE_LEAD_FIELDS = frozenset({"estimated_value", "notes"})


class StatusChange(InputModel):
    status: LeadStatus
    lost_reason: Reason | None = None
    next_follow_up_at: AwareDatetime | None = None
    note: Outcome | None = None

    @model_validator(mode="after")
    def _rules(self) -> Self:
        if self.status is LeadStatus.LOST and not self.lost_reason:
            raise ValueError("Give a reason when marking a lead as lost.")
        if self.status not in (LeadStatus.LOST, LeadStatus.WON) and self.next_follow_up_at is None:
            raise ValueError("Open leads need a next follow-up date.")
        return self


class AssignRequest(InputModel):
    user_id: uuid.UUID | None


class ActivityCreate(InputModel):
    type: ManualActivity
    summary: Summary
    outcome: Outcome | None = None
    next_follow_up_at: AwareDatetime | None = None


class ActivityRead(OutputModel):
    id: uuid.UUID
    type: str
    summary: str
    outcome: str | None
    occurred_at: datetime
    actor_name: str | None


class ScoreReason(OutputModel):
    label: str
    points: int


class LeadListItem(OutputModel):
    id: uuid.UUID
    lead_number: str
    customer_id: uuid.UUID
    customer_name: str
    phone: str | None
    email: str | None
    city: str | None
    category_slug: str | None
    category_name: str | None
    source: str
    status: str
    lost_reason: str | None
    assigned_to: uuid.UUID | None
    assigned_to_name: str | None
    estimated_value: Money | None
    next_follow_up_at: datetime | None
    requirements_complete: bool
    notes: str | None
    created_at: datetime
    last_activity_at: datetime
    last_contact_at: datetime | None
    closed_at: datetime | None
    converted_order_id: uuid.UUID | None
    score: int
    band: str
    version: int


class LinkedQuotation(OutputModel):
    id: uuid.UUID
    quotation_number: str
    status: str
    grand_total: Money
    created_at: datetime


class LeadDetail(LeadListItem):
    score_reasons: list[ScoreReason]
    score_rules_version: str
    activities: list[ActivityRead]
    quotations: list[LinkedQuotation]
    converted_order_number: str | None


class Assignee(OutputModel):
    id: uuid.UUID
    name: str
    role: str


class LeadBrief(OutputModel):
    id: uuid.UUID
    lead_number: str
    customer_name: str
    status: str
    city: str | None
    estimated_value: Money | None
    next_follow_up_at: datetime | None
    score: int
    band: str


class StageCount(OutputModel):
    status: str
    count: int


class WeekCount(OutputModel):
    week_start: datetime
    count: int


class TeamRow(OutputModel):
    user_id: uuid.UUID | None
    name: str
    open: int
    overdue: int
    pipeline: Money
    won_90d: int
    won_value_90d: Money


class LeadSummary(OutputModel):
    """Pipeline figures for the dashboard. Sales executives see only their own leads."""

    scope: Literal["mine", "team"]
    open_count: int
    open_pipeline: Money
    hot_count: int
    overdue_count: int
    won_90d: int
    lost_90d: int
    #: Won ÷ (won + lost) over 90 days, or null when nothing closed.
    win_rate_90d: Decimal | None
    by_status: list[StageCount]
    new_per_week: list[WeekCount]
    overdue: list[LeadBrief]
    top: list[LeadBrief]
    team: list[TeamRow] | None
