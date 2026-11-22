from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    CHAR,
    Boolean,
    Computed,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base
from app.core.model_types import (
    CreatedAtMixin,
    Money,
    Percent,
    Quantity,
    TimestampsMixin,
    UUIDPk,
    VersionMixin,
)


def _fk(column: str, target: str, table: str, ondelete: str = "RESTRICT") -> ForeignKey:
    return ForeignKey(target, ondelete=ondelete, name=f"fk_{table}_{column}_{target.split('.')[0]}")


class Quotation(TimestampsMixin, VersionMixin, Base):
    """Prices and lines are frozen by a database trigger once the quotation leaves draft."""

    __tablename__ = "quotations"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "quotation_number",
            "revision",
            name="uq_quotations_organization_id_quotation_number_revision",
        ),
        Index("ix_quotations_organization_id_customer_id", "organization_id", "customer_id"),
        Index("ix_quotations_organization_id_status", "organization_id", "status", "created_at"),
        Index("ix_quotations_lead_id", "lead_id", postgresql_where=text("lead_id IS NOT NULL")),
        Index(
            "ix_quotations_recommendation_run_id",
            "recommendation_run_id",
            postgresql_where=text("recommendation_run_id IS NOT NULL"),
        ),
        Index(
            "uq_quotations_one_open_revision",
            "organization_id",
            "quotation_number",
            unique=True,
            postgresql_where=text("status IN ('draft', 'pending_approval', 'approved')"),
        ),
        Index(
            "uq_quotations_one_live_revision",
            "organization_id",
            "quotation_number",
            unique=True,
            postgresql_where=text("status IN ('sent', 'accepted', 'converted')"),
        ),
    )

    id: Mapped[UUIDPk]
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), _fk("organization_id", "organizations.id", "quotations")
    )
    quotation_number: Mapped[str] = mapped_column(Text)
    revision: Mapped[int] = mapped_column(Integer, server_default="1", default=1)
    parent_quotation_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), _fk("parent_quotation_id", "quotations.id", "quotations")
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), _fk("customer_id", "customers.id", "quotations")
    )
    lead_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), _fk("lead_id", "leads.id", "quotations")
    )
    #: The recommendation this quotation was prepared from (set once, at creation).
    recommendation_run_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        _fk("recommendation_run_id", "recommendation_runs.id", "quotations"),
    )
    status: Mapped[str] = mapped_column(Text, server_default="draft", default="draft")
    valid_until: Mapped[date] = mapped_column(Date)
    currency: Mapped[str] = mapped_column(CHAR(3), server_default="INR", default="INR")
    subtotal: Mapped[Money] = mapped_column(server_default="0", default=Decimal("0"))
    discount_total: Mapped[Money] = mapped_column(server_default="0", default=Decimal("0"))
    tax_total: Mapped[Money] = mapped_column(server_default="0", default=Decimal("0"))
    grand_total: Mapped[Money] = mapped_column(server_default="0", default=Decimal("0"))
    discount_requires_approval: Mapped[bool] = mapped_column(
        Boolean, server_default="false", default=False
    )
    approved_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), _fk("approved_by", "users.id", "quotations", "SET NULL")
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rejected_reason: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), _fk("created_by", "users.id", "quotations", "SET NULL")
    )

    items: Mapped[list[QuotationItem]] = relationship(
        lazy="raise", order_by="QuotationItem.line_no", cascade="all, delete-orphan"
    )


class QuotationItem(Base):
    __tablename__ = "quotation_items"
    __table_args__ = (
        UniqueConstraint("quotation_id", "line_no", name="uq_quotation_items_quotation_id_line_no"),
    )

    id: Mapped[UUIDPk]
    quotation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), _fk("quotation_id", "quotations.id", "quotation_items", "CASCADE")
    )
    line_no: Mapped[int] = mapped_column(Integer)
    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), _fk("product_id", "products.id", "quotation_items")
    )
    sku_snapshot: Mapped[str] = mapped_column(Text)
    description_snapshot: Mapped[str] = mapped_column(Text)
    quantity: Mapped[Quantity]
    unit_price: Mapped[Money]
    discount_percent: Mapped[Percent] = mapped_column(server_default="0", default=Decimal("0"))
    discount_amount: Mapped[Money] = mapped_column(server_default="0", default=Decimal("0"))
    tax_rate: Mapped[Percent]
    tax_amount: Mapped[Money]
    line_total: Mapped[Money]


class Order(TimestampsMixin, VersionMixin, Base):
    __tablename__ = "orders"
    __table_args__ = (
        UniqueConstraint(
            "organization_id", "order_number", name="uq_orders_organization_id_order_number"
        ),
        UniqueConstraint("quotation_id", name="uq_orders_quotation_id"),
        Index("ix_orders_organization_id_customer_id", "organization_id", "customer_id"),
        Index("ix_orders_organization_id_status", "organization_id", "status", "created_at"),
        Index("ix_orders_organization_id_created_at", "organization_id", "created_at"),
    )

    id: Mapped[UUIDPk]
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), _fk("organization_id", "organizations.id", "orders")
    )
    order_number: Mapped[str] = mapped_column(Text)
    quotation_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), _fk("quotation_id", "quotations.id", "orders")
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), _fk("customer_id", "customers.id", "orders")
    )
    status: Mapped[str] = mapped_column(Text, server_default="confirmed", default="confirmed")
    cancel_reason: Mapped[str | None] = mapped_column(Text)
    currency: Mapped[str] = mapped_column(CHAR(3), server_default="INR", default="INR")
    subtotal: Mapped[Money]
    discount_total: Mapped[Money]
    tax_total: Mapped[Money]
    grand_total: Mapped[Money]
    amount_paid: Mapped[Money] = mapped_column(server_default="0", default=Decimal("0"))
    balance_due: Mapped[Decimal] = mapped_column(
        Numeric(12, 2, asdecimal=True), Computed("grand_total - amount_paid", persisted=True)
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), _fk("created_by", "users.id", "orders", "SET NULL")
    )
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), _fk("cancelled_by", "users.id", "orders", "SET NULL")
    )

    items: Mapped[list[OrderItem]] = relationship(lazy="raise", order_by="OrderItem.line_no")


class OrderItem(Base):
    __tablename__ = "order_items"
    __table_args__ = (
        UniqueConstraint("order_id", "line_no", name="uq_order_items_order_id_line_no"),
    )

    id: Mapped[UUIDPk]
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), _fk("order_id", "orders.id", "order_items")
    )
    quotation_item_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), _fk("quotation_item_id", "quotation_items.id", "order_items")
    )
    line_no: Mapped[int] = mapped_column(Integer)
    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), _fk("product_id", "products.id", "order_items")
    )
    sku_snapshot: Mapped[str] = mapped_column(Text)
    description_snapshot: Mapped[str] = mapped_column(Text)
    quantity: Mapped[Quantity]
    unit_price: Mapped[Money]
    discount_percent: Mapped[Percent]
    discount_amount: Mapped[Money]
    tax_rate: Mapped[Percent]
    tax_amount: Mapped[Money]
    line_total: Mapped[Money]


class Payment(CreatedAtMixin, Base):
    __tablename__ = "payments"
    __table_args__ = (
        UniqueConstraint(
            "organization_id", "payment_number", name="uq_payments_organization_id_payment_number"
        ),
        UniqueConstraint(
            "organization_id", "idempotency_key", name="uq_payments_organization_id_idempotency_key"
        ),
        Index("ix_payments_order_id", "order_id"),
        Index("ix_payments_organization_id_received_at", "organization_id", "received_at"),
    )

    id: Mapped[UUIDPk]
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), _fk("organization_id", "organizations.id", "payments")
    )
    payment_number: Mapped[str] = mapped_column(Text)
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), _fk("order_id", "orders.id", "payments")
    )
    amount: Mapped[Money]
    method: Mapped[str] = mapped_column(Text)
    reference: Mapped[str | None] = mapped_column(Text)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    recorded_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), _fk("recorded_by", "users.id", "payments", "SET NULL")
    )
    status: Mapped[str] = mapped_column(Text, server_default="recorded", default="recorded")
    void_reason: Mapped[str | None] = mapped_column(Text)
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    voided_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), _fk("voided_by", "users.id", "payments", "SET NULL")
    )
    idempotency_key: Mapped[str | None] = mapped_column(Text)
