"""Assistant conversations, messages and actions awaiting confirmation (migration 0014).

A conversation belongs to one user and is visible only to them. Messages are never edited;
deleting a conversation deletes its messages and unconfirmed actions. Product cards and
sources are stored as snapshots of what was shown.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Index, Integer, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.model_types import CreatedAtMixin, TimestampsMixin, UUIDPk


def _fk(table: str, column: str, target: str, ondelete: str = "RESTRICT") -> ForeignKey:
    return ForeignKey(target, ondelete=ondelete, name=f"fk_{table}_{column}_{target.split('.')[0]}")


class Conversation(TimestampsMixin, Base):
    __tablename__ = "assistant_conversations"
    __table_args__ = (
        Index("ix_assistant_conversations_user_id_updated_at", "user_id", "updated_at"),
    )

    id: Mapped[UUIDPk]
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), _fk("assistant_conversations", "organization_id", "organizations.id")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), _fk("assistant_conversations", "user_id", "users.id")
    )
    title: Mapped[str] = mapped_column(Text)
    message_count: Mapped[int] = mapped_column(Integer, server_default="0", default=0)


class AssistantAction(CreatedAtMixin, Base):
    """Something the assistant prepared that only happens when the user confirms it."""

    __tablename__ = "assistant_actions"
    __table_args__ = (Index("ix_assistant_actions_conversation_id", "conversation_id"),)

    id: Mapped[UUIDPk]
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), _fk("assistant_actions", "organization_id", "organizations.id")
    )
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        _fk("assistant_actions", "conversation_id", "assistant_conversations.id", "CASCADE"),
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), _fk("assistant_actions", "user_id", "users.id")
    )
    kind: Mapped[str] = mapped_column(Text)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    summary: Mapped[str] = mapped_column(Text)
    #: pending | confirmed | cancelled; a pending action past expires_at is expired.
    status: Mapped[str] = mapped_column(Text, server_default="pending", default="pending")
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Message(CreatedAtMixin, Base):
    __tablename__ = "assistant_messages"
    __table_args__ = (
        Index("ix_assistant_messages_conversation_id_created_at", "conversation_id", "created_at"),
    )

    id: Mapped[UUIDPk]
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), _fk("assistant_messages", "organization_id", "organizations.id")
    )
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        _fk("assistant_messages", "conversation_id", "assistant_conversations.id", "CASCADE"),
    )
    role: Mapped[str] = mapped_column(Text)
    content: Mapped[str] = mapped_column(Text)
    #: Assistant messages: ai | search | safety | fallback | blocked (None for the user's).
    mode: Mapped[str | None] = mapped_column(Text)
    notice: Mapped[str | None] = mapped_column(Text)
    products: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default="[]", default=list)
    sources: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default="[]", default=list)
    follow_ups: Mapped[list[str]] = mapped_column(JSONB, server_default="[]", default=list)
    links: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default="[]", default=list)
    tools: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default="[]", default=list)
    action_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        _fk("assistant_messages", "action_id", "assistant_actions.id", "SET NULL"),
    )
    interaction_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        _fk("assistant_messages", "interaction_id", "ai_interactions.id"),
    )
