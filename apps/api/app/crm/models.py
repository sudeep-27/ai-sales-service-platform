from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import CITEXT, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.model_types import TimestampsMixin, UUIDPk, VersionMixin
from app.core.timeutil import utcnow


class Customer(TimestampsMixin, VersionMixin, Base):
    __tablename__ = "customers"
    __table_args__ = (
        UniqueConstraint("user_id", name="uq_customers_user_id"),
        Index(
            "uq_customers_organization_id_phone",
            "organization_id",
            "phone",
            unique=True,
            postgresql_where=text("phone IS NOT NULL AND anonymized_at IS NULL"),
        ),
        Index(
            "uq_customers_organization_id_email",
            "organization_id",
            "email",
            unique=True,
            postgresql_where=text("email IS NOT NULL AND anonymized_at IS NULL"),
        ),
        Index(
            "ix_customers_full_name_trgm",
            "full_name",
            postgresql_using="gin",
            postgresql_ops={"full_name": "gin_trgm_ops"},
        ),
    )

    id: Mapped[UUIDPk]
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "organizations.id",
            ondelete="RESTRICT",
            name="fk_customers_organization_id_organizations",
        ),
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL", name="fk_customers_user_id_users"),
    )
    type: Mapped[str] = mapped_column(Text, server_default="individual", default="individual")
    full_name: Mapped[str] = mapped_column(Text)
    company_name: Mapped[str | None] = mapped_column(Text)
    email: Mapped[str | None] = mapped_column(CITEXT)
    phone: Mapped[str | None] = mapped_column(Text)
    gstin: Mapped[str | None] = mapped_column(Text)
    marketing_consent: Mapped[bool] = mapped_column(Boolean, server_default="false", default=False)
    marketing_consent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    notes: Mapped[str | None] = mapped_column(Text)
    anonymized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Lead(TimestampsMixin, VersionMixin, Base):
    __tablename__ = "leads"
    __table_args__ = (
        Index(
            "ix_leads_organization_id_assigned_to_status",
            "organization_id",
            "assigned_to",
            "status",
        ),
        Index(
            "ix_leads_organization_id_next_follow_up_at",
            "organization_id",
            "next_follow_up_at",
            postgresql_where=text("status NOT IN ('won', 'lost')"),
        ),
        Index("ix_leads_customer_id", "customer_id"),
        Index(
            "ix_leads_organization_id_status_created_at", "organization_id", "status", "created_at"
        ),
        Index("ix_leads_organization_id_created_at", "organization_id", "created_at"),
        UniqueConstraint(
            "organization_id", "lead_number", name="uq_leads_organization_id_lead_number"
        ),
        UniqueConstraint("converted_order_id", name="uq_leads_converted_order_id"),
    )

    id: Mapped[UUIDPk]
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "organizations.id", ondelete="RESTRICT", name="fk_leads_organization_id_organizations"
        ),
    )
    lead_number: Mapped[str] = mapped_column(Text)
    customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("customers.id", ondelete="RESTRICT", name="fk_leads_customer_id_customers"),
    )
    category_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("categories.id", ondelete="RESTRICT", name="fk_leads_category_id_categories"),
    )
    source: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default="new", default="new")
    lost_reason: Mapped[str | None] = mapped_column(Text)
    assigned_to: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL", name="fk_leads_assigned_to_users"),
    )
    estimated_value: Mapped[Decimal | None] = mapped_column(Numeric(12, 2, asdecimal=True))
    next_follow_up_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    requirements: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default="{}", default=dict)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    city: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    requirements_complete: Mapped[bool] = mapped_column(
        Boolean, server_default="false", default=False
    )
    last_activity_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )
    #: Last two-way contact (call, visit, WhatsApp, email); drives the priority score.
    last_contact_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    #: The order this lead turned into (set only by quotation acceptance).
    converted_order_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("orders.id", ondelete="RESTRICT", name="fk_leads_converted_order_id_orders"),
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL", name="fk_leads_created_by_users"),
    )


class LeadActivity(Base):
    __tablename__ = "lead_activities"
    __table_args__ = (Index("ix_lead_activities_lead_id_occurred_at", "lead_id", "occurred_at"),)

    id: Mapped[UUIDPk]
    lead_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("leads.id", ondelete="CASCADE", name="fk_lead_activities_lead_id_leads"),
    )
    type: Mapped[str] = mapped_column(Text)
    summary: Mapped[str] = mapped_column(Text)
    outcome: Mapped[str | None] = mapped_column(Text)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL", name="fk_lead_activities_created_by_users"),
    )
