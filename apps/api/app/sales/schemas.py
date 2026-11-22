from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import Field, StringConstraints

from app.core.money import Money
from app.core.schemas import InputModel, OutputModel

Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]


class QuotationLineIn(InputModel):
    product_id: uuid.UUID
    quantity: Decimal = Field(gt=0, le=10_000, max_digits=12, decimal_places=3)
    discount_percent: Decimal = Field(
        default=Decimal("0"), ge=0, le=100, max_digits=5, decimal_places=2
    )


class QuotationCreate(InputModel):
    customer_id: uuid.UUID
    lead_id: uuid.UUID | None = None
    #: The recommendation run this quotation is prepared from (outcome tracking, Prompt 6).
    recommendation_run_id: uuid.UUID | None = None
    valid_until: date | None = None
    notes: Annotated[str, StringConstraints(max_length=2000)] | None = None
    items: list[QuotationLineIn] = Field(min_length=1, max_length=50)


class QuotationUpdate(InputModel):
    """Replace a draft's lines, validity and notes. Prices and tax always come from the
    catalogue on the server; the client sends products, quantities and discounts only."""

    version: int = Field(ge=1)
    valid_until: date | None = None
    notes: Annotated[str, StringConstraints(max_length=2000)] | None = None
    items: list[QuotationLineIn] = Field(min_length=1, max_length=50)


class QuotationPreviewRequest(InputModel):
    items: list[QuotationLineIn] = Field(min_length=1, max_length=50)


class RejectRequest(InputModel):
    reason: Reason


class QuotationItemRead(OutputModel):
    line_no: int
    product_id: uuid.UUID
    sku_snapshot: str
    description_snapshot: str
    quantity: Decimal
    unit_price: Money
    discount_percent: Decimal
    discount_amount: Money
    tax_rate: Decimal
    tax_amount: Money
    line_total: Money


class QuotationRead(OutputModel):
    id: uuid.UUID
    quotation_number: str
    revision: int
    parent_quotation_id: uuid.UUID | None
    customer_id: uuid.UUID
    lead_id: uuid.UUID | None
    recommendation_run_id: uuid.UUID | None
    status: str
    valid_until: date
    currency: str
    subtotal: Money
    discount_total: Money
    tax_total: Money
    grand_total: Money
    discount_requires_approval: bool
    approved_at: datetime | None
    sent_at: datetime | None
    decided_at: datetime | None
    rejected_reason: str | None
    notes: str | None
    created_at: datetime
    version: int
    items: list[QuotationItemRead]


QuotationAction = Literal[
    "edit",
    "submit_approval",
    "approve",
    "return_to_draft",
    "send",
    "revise",
    "accept",
    "reject",
]


class QuotationCustomer(OutputModel):
    id: uuid.UUID
    full_name: str
    company_name: str | None
    phone: str | None
    email: str | None
    gstin: str | None


class RevisionSummary(OutputModel):
    id: uuid.UUID
    revision: int
    status: str
    is_expired: bool
    grand_total: Money
    created_at: datetime
    sent_at: datetime | None


class QuotationDetail(QuotationRead):
    """A quotation with everything its page needs. `actions` lists what the current user may
    do right now; the server still checks every action when it is requested."""

    is_expired: bool
    customer: QuotationCustomer
    lead_number: str | None
    created_by_name: str | None
    approved_by_name: str | None
    order_id: uuid.UUID | None
    order_number: str | None
    discount_limit_percent: Decimal
    revisions: list[RevisionSummary]
    actions: list[QuotationAction]


class QuotationListItem(OutputModel):
    id: uuid.UUID
    quotation_number: str
    revision: int
    status: str
    is_expired: bool
    customer_id: uuid.UUID
    customer_name: str
    lead_id: uuid.UUID | None
    lead_number: str | None
    currency: str
    grand_total: Money
    valid_until: date
    created_at: datetime
    sent_at: datetime | None
    created_by_name: str | None


QuotationSort = Literal["created_at", "grand_total", "valid_until", "quotation_number"]
QuotationStatusFilter = Literal[
    "active",
    "all",
    "open",
    "draft",
    "pending_approval",
    "approved",
    "sent",
    "expired",
    "rejected",
    "converted",
    "superseded",
]


class PreviewLine(OutputModel):
    line_no: int
    product_id: uuid.UUID
    sku: str
    description: str
    quantity: Decimal
    unit_price: Money
    discount_percent: Decimal
    discount_amount: Money
    tax_rate: Decimal
    tax_amount: Money
    line_total: Money
    exceeds_discount_limit: bool


class QuotationPreview(OutputModel):
    """Totals calculated by the server for lines that have not been saved yet."""

    currency: str
    items: list[PreviewLine]
    subtotal: Money
    discount_total: Money
    tax_total: Money
    grand_total: Money
    discount_requires_approval: bool
    discount_limit_percent: Decimal


class OrderItemRead(QuotationItemRead):
    pass


class OrderBase(OutputModel):
    id: uuid.UUID
    order_number: str
    quotation_id: uuid.UUID | None
    customer_id: uuid.UUID
    status: str
    cancel_reason: str | None
    cancelled_at: datetime | None
    currency: str
    subtotal: Money
    discount_total: Money
    tax_total: Money
    grand_total: Money
    amount_paid: Money
    balance_due: Money
    created_at: datetime
    version: int


class OrderRead(OrderBase):
    items: list[OrderItemRead]


class CancelRequest(InputModel):
    reason: Reason


class VoidRequest(InputModel):
    reason: Reason


PaymentMethod = Literal["cash", "upi", "bank_transfer", "cheque", "card", "other"]


class PaymentCreate(InputModel):
    """A payment the business has received and checked (cash counted, UPI/bank credit seen).
    Card numbers or bank credentials are never accepted or stored — only a reference."""

    amount: Money
    method: PaymentMethod
    reference: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] | None = (
        None
    )
    received_at: datetime | None = None


class PaymentRead(OutputModel):
    id: uuid.UUID
    payment_number: str
    order_id: uuid.UUID
    amount: Money
    method: str
    reference: str | None
    received_at: datetime
    status: str
    void_reason: str | None
    voided_at: datetime | None
    created_at: datetime


PaymentStatus = Literal["unpaid", "partially_paid", "paid"]
OrderAction = Literal["record_payment", "void_payment", "cancel", "reserve_stock", "close"]


class PaymentDetail(PaymentRead):
    recorded_by_name: str | None
    voided_by_name: str | None


class OrderItemDetail(OrderItemRead):
    #: False for services and other items that are not kept in stock.
    stocked: bool
    #: Units reserved for this line right now (None when the item is not stocked).
    reserved_units: int | None


class OrderDetail(OrderBase):
    """An order with everything its page needs. `actions` lists what the caller may do now;
    every action endpoint re-checks permission, ownership and state."""

    payment_status: PaymentStatus
    customer: QuotationCustomer
    quotation_number: str | None
    quotation_revision: int | None
    lead_id: uuid.UUID | None
    lead_number: str | None
    created_by_name: str | None
    cancelled_by_name: str | None
    items: list[OrderItemDetail]
    payments: list[PaymentDetail]
    actions: list[OrderAction]


class OrderListItem(OutputModel):
    id: uuid.UUID
    order_number: str
    status: str
    payment_status: PaymentStatus
    customer_id: uuid.UUID
    customer_name: str
    quotation_id: uuid.UUID | None
    quotation_number: str | None
    quotation_revision: int | None
    currency: str
    grand_total: Money
    amount_paid: Money
    balance_due: Money
    created_at: datetime
    created_by_name: str | None


OrderSort = Literal["created_at", "grand_total", "balance_due", "order_number"]
OrderStatusFilter = Literal[
    "open",
    "all",
    "confirmed",
    "awaiting_stock",
    "scheduled",
    "installing",
    "installed",
    "closed",
    "cancelled",
]
PaymentFilter = Literal["any", "unpaid", "partially_paid", "paid", "outstanding"]
