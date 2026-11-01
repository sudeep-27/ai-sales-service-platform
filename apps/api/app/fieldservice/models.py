"""Visits, crews, installed products, warranties and maintenance (migration 0007).

Database triggers keep finished visits fixed, copy each visit's time window onto its crew
rows and refuse overlapping bookings for the same technician.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, TSTZRANGE, UUID, ExcludeConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.model_types import CreatedAtMixin, TimestampsMixin, UUIDPk, VersionMixin
from app.core.timeutil import utcnow


def _fk(column: str, target: str, table: str, ondelete: str = "RESTRICT") -> ForeignKey:
    return ForeignKey(target, ondelete=ondelete, name=f"fk_{table}_{column}_{target.split('.')[0]}")


class Appointment(TimestampsMixin, VersionMixin, Base):
    __tablename__ = "appointments"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "appointment_number",
            name="uq_appointments_organization_id_appointment_number",
        ),
        Index(
            "ix_appointments_organization_id_scheduled_start", "organization_id", "scheduled_start"
        ),
        Index("ix_appointments_order_id", "order_id"),
        Index("ix_appointments_customer_id", "customer_id"),
        Index("ix_appointments_ticket_id", "ticket_id"),
        Index(
            "uq_appointments_one_open_service",
            "ticket_id",
            unique=True,
            postgresql_where=text(
                "type = 'service' AND status IN ('scheduled', 'en_route', 'in_progress')"
            ),
        ),
        Index(
            "uq_appointments_one_open_maintenance",
            "maintenance_schedule_id",
            unique=True,
            postgresql_where=text(
                "type = 'maintenance' AND status IN ('scheduled', 'en_route', 'in_progress')"
            ),
        ),
        Index(
            "uq_appointments_one_open_installation",
            "order_id",
            unique=True,
            postgresql_where=text(
                "type = 'installation' AND status IN ('scheduled', 'en_route', 'in_progress')"
            ),
        ),
    )

    id: Mapped[UUIDPk]
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), _fk("organization_id", "organizations.id", "appointments")
    )
    appointment_number: Mapped[str] = mapped_column(Text)
    type: Mapped[str] = mapped_column(Text)
    order_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), _fk("order_id", "orders.id", "appointments")
    )
    ticket_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), _fk("ticket_id", "service_tickets.id", "appointments")
    )
    maintenance_schedule_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        _fk("maintenance_schedule_id", "maintenance_schedules.id", "appointments"),
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), _fk("customer_id", "customers.id", "appointments")
    )
    status: Mapped[str] = mapped_column(Text, server_default="scheduled", default="scheduled")
    scheduled_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    scheduled_end: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    site_address: Mapped[str] = mapped_column(Text)
    contact_phone: Mapped[str | None] = mapped_column(Text)
    instructions: Mapped[str | None] = mapped_column(Text)
    checklist: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, server_default="[]", default=list
    )
    completion_notes: Mapped[str | None] = mapped_column(Text)
    revisit_reason: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancel_reason: Mapped[str | None] = mapped_column(Text)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), _fk("cancelled_by", "users.id", "appointments", "SET NULL")
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), _fk("created_by", "users.id", "appointments", "SET NULL")
    )


class AppointmentTechnician(Base):
    """One technician on a visit. `scheduled_window` and `is_active` are copied from the visit
    by a trigger; the exclusion constraint makes double booking impossible."""

    __tablename__ = "appointment_technicians"
    __table_args__ = (
        ExcludeConstraint(
            ("technician_id", "="),
            ("scheduled_window", "&&"),
            where=text("is_active"),
            using="gist",
            name="ex_appointment_technicians_no_overlap",
        ),
        Index("ix_appointment_technicians_technician_id", "technician_id"),
    )

    appointment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        _fk("appointment_id", "appointments.id", "appointment_technicians", "CASCADE"),
        primary_key=True,
    )
    technician_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        _fk("technician_id", "users.id", "appointment_technicians"),
        primary_key=True,
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), _fk("organization_id", "organizations.id", "appointment_technicians")
    )
    # Always set by the trigger from the visit; the database default is only a placeholder.
    scheduled_window: Mapped[Any] = mapped_column(
        TSTZRANGE, server_default=text("'empty'::tstzrange")
    )
    is_active: Mapped[bool] = mapped_column(Boolean, server_default="true", default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )


class InstalledAsset(TimestampsMixin, Base):
    """A product installed at a customer's site (one row per order line)."""

    __tablename__ = "installed_assets"
    __table_args__ = (
        UniqueConstraint("order_item_id", name="uq_installed_assets_order_item_id"),
        Index("ix_installed_assets_organization_id_customer_id", "organization_id", "customer_id"),
        Index("ix_installed_assets_order_id", "order_id"),
    )

    id: Mapped[UUIDPk]
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), _fk("organization_id", "organizations.id", "installed_assets")
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), _fk("customer_id", "customers.id", "installed_assets")
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), _fk("product_id", "products.id", "installed_assets")
    )
    order_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), _fk("order_id", "orders.id", "installed_assets")
    )
    order_item_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), _fk("order_item_id", "order_items.id", "installed_assets")
    )
    appointment_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), _fk("appointment_id", "appointments.id", "installed_assets")
    )
    quantity: Mapped[int] = mapped_column(Integer)
    site_address: Mapped[str] = mapped_column(Text)
    installed_on: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(Text, server_default="active", default="active")


class AssetSerial(CreatedAtMixin, Base):
    __tablename__ = "asset_serials"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "product_id",
            "serial_number",
            name="uq_asset_serials_organization_id_product_id_serial_number",
        ),
        Index("ix_asset_serials_asset_id", "asset_id"),
    )

    id: Mapped[UUIDPk]
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), _fk("organization_id", "organizations.id", "asset_serials")
    )
    asset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), _fk("asset_id", "installed_assets.id", "asset_serials")
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), _fk("product_id", "products.id", "asset_serials")
    )
    serial_number: Mapped[str] = mapped_column(Text)


class Warranty(CreatedAtMixin, Base):
    """Append-only (enforced by trigger): a warranty is never edited after it is issued."""

    __tablename__ = "warranties"
    __table_args__ = (
        Index("ix_warranties_asset_id_ends_on", "asset_id", "ends_on"),
        Index(
            "uq_warranties_one_manufacturer_per_asset",
            "asset_id",
            unique=True,
            postgresql_where=text("type = 'manufacturer'"),
        ),
    )

    id: Mapped[UUIDPk]
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), _fk("organization_id", "organizations.id", "warranties")
    )
    asset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), _fk("asset_id", "installed_assets.id", "warranties")
    )
    type: Mapped[str] = mapped_column(Text)
    starts_on: Mapped[date] = mapped_column(Date)
    ends_on: Mapped[date] = mapped_column(Date)
    terms: Mapped[str | None] = mapped_column(Text)


class MaintenanceSchedule(TimestampsMixin, Base):
    __tablename__ = "maintenance_schedules"
    __table_args__ = (
        Index(
            "ix_maintenance_schedules_organization_id_status_due_on",
            "organization_id",
            "status",
            "due_on",
        ),
        Index(
            "uq_maintenance_schedules_one_open_per_asset",
            "asset_id",
            unique=True,
            postgresql_where=text("status IN ('upcoming', 'scheduled')"),
        ),
    )

    id: Mapped[UUIDPk]
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), _fk("organization_id", "organizations.id", "maintenance_schedules")
    )
    asset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), _fk("asset_id", "installed_assets.id", "maintenance_schedules")
    )
    task: Mapped[str] = mapped_column(Text)
    due_on: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(Text, server_default="upcoming", default="upcoming")
    appointment_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), _fk("appointment_id", "appointments.id", "maintenance_schedules")
    )
    closed_on: Mapped[date | None] = mapped_column(Date)
    skip_reason: Mapped[str | None] = mapped_column(Text)
