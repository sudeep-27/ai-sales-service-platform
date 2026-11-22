from __future__ import annotations

import uuid
from datetime import datetime

from app.core.schemas import OutputModel


class NotificationRead(OutputModel):
    id: uuid.UUID
    kind: str
    title: str
    body: str | None
    link: str | None
    entity_type: str | None
    entity_id: uuid.UUID | None
    read_at: datetime | None
    created_at: datetime


class NotificationList(OutputModel):
    items: list[NotificationRead]
    unread_count: int
    #: notifications matching the filter (all, or unread only), for paging
    total: int


class MarkAllReadResult(OutputModel):
    updated: int
