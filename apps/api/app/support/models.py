"""Service tickets, their append-only timeline and the parts used on them (migration 0008)."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.model_types import CreatedAtMixin, Money, TimestampsMixin, UUIDPk, VersionMixin
from app.core.timeutil import utcnow


def _fk(column: str, target: str, table: str, ondelete: str = "RESTRICT") -> ForeignKey:
    return ForeignKey(target, ondelete=ondelete, name=f"fk_{table}_{column}_{target.split('.')[0]}")


class ServiceTicket(TimestampsMixin, VersionMixin, Base):
    """A customer's problem. Never deleted; who raised it, for whom, about which product and
    the warranty check at creation are fixed by a database trigger."""

    __tablename__ = "service_tickets"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "ticket_number",
            name="uq_service_tickets_organization_id_ticket_number",
        ),
        Index(
            "ix_service_tickets_organization_id_status_sla_due_at",
            "organization_id",
            "status",
            "sla_due_at",
        ),
        Index("ix_service_tickets_organization_id_customer_id", "organization_id", "customer_id"),
        Index("ix_service_tickets_assigned_to_status", "assigned_to", "status"),
        Index("ix_service_tickets_asset_id", "asset_id"),
        Index("ix_service_tickets_organization_id_created_at", "organization_id", "created_at"),
    )

    id: Mapped[UUIDPk]
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), _fk("organization_id", "organizations.id", "service_tickets")
    )
    ticket_number: Mapped[str] = mapped_column(Text)
    customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), _fk("customer_id", "customers.id", "service_tickets")
    )
    asset_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), _fk("asset_id", "installed_assets.id", "service_tickets")
    )
    channel: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(Text)
    subject: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text)
    priority: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default="open", default="open")
    assigned_to: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), _fk("assigned_to", "users.id", "service_tickets")
    )
    warranty_status: Mapped[str] = mapped_column(Text)
    is_chargeable: Mapped[bool] = mapped_column(Boolean, server_default="false", default=False)
    charge_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2, asdecimal=True))
    sla_due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    first_response_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolution_notes: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), _fk("created_by", "users.id", "service_tickets", "SET NULL")
    )


class TicketEvent(Base):
    """Append-only timeline entry (enforced by trigger). `is_internal` entries are staff-only."""

    __tablename__ = "ticket_events"
    __table_args__ = (Index("ix_ticket_events_ticket_id_created_at", "ticket_id", "created_at"),)

    id: Mapped[UUIDPk]
    ticket_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), _fk("ticket_id", "service_tickets.id", "ticket_events")
    )
    event_type: Mapped[str] = mapped_column(Text)
    from_value: Mapped[str | None] = mapped_column(Text)
    to_value: Mapped[str | None] = mapped_column(Text)
    body: Mapped[str | None] = mapped_column(Text)
    is_internal: Mapped[bool] = mapped_column(Boolean, server_default="false", default=False)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), _fk("actor_id", "users.id", "ticket_events", "SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )


class TicketPart(CreatedAtMixin, Base):
    """A part taken from stock for a ticket. Append-only; one stock movement per part row."""

    __tablename__ = "ticket_parts"
    __table_args__ = (
        UniqueConstraint("stock_movement_id", name="uq_ticket_parts_stock_movement_id"),
        Index("ix_ticket_parts_ticket_id", "ticket_id"),
    )

    id: Mapped[UUIDPk]
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), _fk("organization_id", "organizations.id", "ticket_parts")
    )
    ticket_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), _fk("ticket_id", "service_tickets.id", "ticket_parts")
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), _fk("product_id", "products.id", "ticket_parts")
    )
    sku_snapshot: Mapped[str] = mapped_column(Text)
    description_snapshot: Mapped[str] = mapped_column(Text)
    quantity: Mapped[int] = mapped_column(Integer)
    unit_price: Mapped[Money]
    chargeable: Mapped[bool] = mapped_column(Boolean)
    stock_movement_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), _fk("stock_movement_id", "stock_movements.id", "ticket_parts")
    )
    recorded_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), _fk("recorded_by", "users.id", "ticket_parts", "SET NULL")
    )


class TicketTriage(CreatedAtMixin, Base):
    """A triage suggestion for a ticket (rule-based or from an AI model). Append-only; the
    newest row is the current suggestion. Staff decide whether to apply it."""

    __tablename__ = "ticket_triages"
    __table_args__ = (Index("ix_ticket_triages_ticket_id_created_at", "ticket_id", "created_at"),)

    id: Mapped[UUIDPk]
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), _fk("organization_id", "organizations.id", "ticket_triages")
    )
    ticket_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), _fk("ticket_id", "service_tickets.id", "ticket_triages")
    )
    source: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(Text)
    urgency: Mapped[str] = mapped_column(Text)
    suggested_priority: Mapped[str] = mapped_column(Text)
    summary: Mapped[str] = mapped_column(Text)
    confidence: Mapped[Decimal] = mapped_column(Numeric(3, 2, asdecimal=True))
    symptoms: Mapped[list[str]] = mapped_column(JSONB, server_default="[]", default=list)
    safety_terms: Mapped[list[str]] = mapped_column(JSONB, server_default="[]", default=list)
    needs_review: Mapped[bool] = mapped_column(Boolean)
    model: Mapped[str | None] = mapped_column(Text)
    prompt_version: Mapped[str] = mapped_column(Text)
    fallback_reason: Mapped[str | None] = mapped_column(Text)
    interaction_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), _fk("interaction_id", "ai_interactions.id", "ticket_triages")
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), _fk("created_by", "users.id", "ticket_triages", "SET NULL")
    )
