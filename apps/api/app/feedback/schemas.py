"""Feedback API shapes (docs/API_SPECIFICATION.md, Feedback)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import Field, StringConstraints

from app.core.schemas import InputModel, OutputModel

SubjectType = Literal["installation", "ticket"]
Comment = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


class FeedbackCreate(InputModel):
    subject_type: SubjectType
    subject_id: uuid.UUID
    rating: int = Field(ge=1, le=5)
    comment: Comment | None = None


class FeedbackRead(OutputModel):
    id: uuid.UUID
    subject_type: str
    subject_id: uuid.UUID
    reference: str
    rating: int
    comment: str | None
    follow_up_required: bool
    created_at: datetime


class PendingFeedback(OutputModel):
    """A finished job of the signed-in customer that has not been rated yet."""

    subject_type: str
    subject_id: uuid.UUID
    reference: str
    title: str
    finished_at: datetime
    link: str
