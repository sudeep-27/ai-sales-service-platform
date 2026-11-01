from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import CHAR, ForeignKey, Integer, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.model_types import TimestampsMixin, UUIDPk


class Organization(TimestampsMixin, Base):
    __tablename__ = "organizations"

    id: Mapped[UUIDPk]
    name: Mapped[str] = mapped_column(Text)
    slug: Mapped[str] = mapped_column(Text, unique=True)
    timezone: Mapped[str] = mapped_column(
        Text, server_default="Asia/Kolkata", default="Asia/Kolkata"
    )
    currency: Mapped[str] = mapped_column(CHAR(3), server_default="INR", default="INR")
    settings: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default="{}", default=dict)


class DocumentSequence(Base):
    """Per-organisation, per-year counters for human-readable document numbers."""

    __tablename__ = "document_sequences"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "organizations.id",
            ondelete="RESTRICT",
            name="fk_document_sequences_organization_id_organizations",
        ),
        primary_key=True,
    )
    doc_type: Mapped[str] = mapped_column(Text, primary_key=True)
    year: Mapped[int] = mapped_column(Integer, primary_key=True)
    last_value: Mapped[int] = mapped_column(Integer)
