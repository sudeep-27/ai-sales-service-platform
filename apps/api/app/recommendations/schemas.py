from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import Field, StringConstraints, field_validator

from app.core.money import Money
from app.core.schemas import InputModel, OutputModel

RunAction = Literal["request_quote", "start_quotation", "view_lead"]
CategorySlug = Literal["solar", "cctv", "purifier"]


# ---------------------------------------------------------------- questionnaire


class QuestionOption(OutputModel):
    value: str
    label: str


class QuestionOut(OutputModel):
    key: str
    label: str
    type: Literal["number", "integer", "money", "select", "boolean", "text"]
    required: bool
    unit: str | None
    help: str | None
    options: list[QuestionOption]
    default: Any
    minimum: float | None
    maximum: float | None


class QuestionnaireOut(OutputModel):
    category: str = Field(description="solar, cctv or purifier")
    category_name: str
    title: str
    intro: str
    questions: list[QuestionOut]
    #: Groups of fields where at least one must be answered.
    one_of: list[list[str]]


# ---------------------------------------------------------------- runs


class RunCreate(InputModel):
    #: The answers; checked against the category's questionnaire on the server.
    inputs: dict[str, Any]
    #: Staff only: the lead (and so the customer) this recommendation is for.
    lead_id: uuid.UUID | None = None
    #: Staff only: the customer, when there is no lead yet.
    customer_id: uuid.UUID | None = None

    @field_validator("inputs")
    @classmethod
    def _small(cls, value: dict[str, Any]) -> dict[str, Any]:
        if len(value) > 30:
            raise ValueError("too many answers")
        return value


class QuoteRequest(InputModel):
    notes: Annotated[str, StringConstraints(min_length=1, max_length=1000)] | None = None


class DerivedOut(OutputModel):
    key: str
    label: str
    value: float
    unit: str | None
    text: str
    note: str | None


class FactorOut(OutputModel):
    key: str
    label: str
    weight: float
    raw: str
    normalised: float
    contribution: float
    sentence: str


class RecommendedProduct(OutputModel):
    product_id: uuid.UUID
    sku: str
    name: str
    rank: int
    total_score: float = Field(ge=0, le=1)
    price: Money = Field(description="Price when the recommendation was made.")
    headline: str
    factors: list[FactorOut]
    warnings: list[str]


class ExcludedProduct(OutputModel):
    product_id: uuid.UUID
    sku: str
    name: str
    price: Money
    reasons: list[str]


class RunListItem(OutputModel):
    id: uuid.UUID
    category: str = Field(description="solar, cctv or purifier")
    category_name: str
    created_at: datetime
    created_by_name: str | None
    customer_id: uuid.UUID | None
    customer_name: str | None
    lead_id: uuid.UUID | None
    lead_number: str | None
    eligible_count: int
    top_product_name: str | None
    top_score: float | None
    quote_requested_at: datetime | None


class RunDetail(RunListItem):
    inputs: dict[str, Any]
    derived: list[DerivedOut]
    assumptions: list[str]
    recommendations: list[RecommendedProduct]
    excluded: list[ExcludedProduct]
    #: When nothing fits: the closest options and what ruled them out.
    nearest: list[ExcludedProduct]
    engine_version: str
    ruleset_version: str
    actions: list[RunAction]
