"""One rating per finished job (migration 0015). Rows are never edited."""

from __future__ import annotations

import uuid

from sqlalchemy import Boolean, ForeignKey, Index, SmallInteger, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.model_types import CreatedAtMixin, UUIDPk


def _fk(column: str, target: str, ondelete: str = "RESTRICT") -> ForeignKey:
    return ForeignKey(
        target, ondelete=ondelete, name=f"fk_feedback_{column}_{target.split('.')[0]}"
    )


class Feedback(CreatedAtMixin, Base):
    __tablename__ = "feedback"
    __table_args__ = (
        UniqueConstraint("subject_type", "subject_id", name="uq_feedback_subject_type_subject_id"),
        Index("ix_feedback_organization_id_created_at", "organization_id", "created_at"),
    )

    id: Mapped[UUIDPk]
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), _fk("organization_id", "organizations.id")
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), _fk("customer_id", "customers.id")
    )
    submitted_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), _fk("submitted_by", "users.id", "SET NULL")
    )
    #: installation (a completed installation visit) or ticket (a resolved/closed ticket)
    subject_type: Mapped[str] = mapped_column(Text)
    subject_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    #: Visit or ticket number, kept so the record reads on its own.
    reference: Mapped[str] = mapped_column(Text)
    #: Who did the work (the ticket's technician or the visit's first technician).
    technician_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), _fk("technician_id", "users.id", "SET NULL")
    )
    rating: Mapped[int] = mapped_column(SmallInteger)
    comment: Mapped[str | None] = mapped_column(Text)
    #: Ratings of 1 or 2: admins are notified to follow up.
    follow_up_required: Mapped[bool] = mapped_column(Boolean)
