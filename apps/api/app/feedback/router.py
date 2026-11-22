from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.api.deps import SessionDep
from app.feedback import service
from app.feedback.schemas import FeedbackCreate, FeedbackRead, PendingFeedback, SubjectType
from app.identity.dependencies import PrincipalDep, require
from app.identity.principal import Principal

router = APIRouter(prefix="/feedback", tags=["feedback"])

Rater = Annotated[Principal, Depends(require("feedback:submit"))]


@router.post("", response_model=FeedbackRead, status_code=status.HTTP_201_CREATED)
async def submit_feedback(
    payload: FeedbackCreate, principal: Rater, session: SessionDep
) -> FeedbackRead:
    """Rate a finished job once (customers, their own: a completed installation or a resolved
    or closed ticket). A rating of 1 or 2 notifies the admins."""
    return await service.submit(session, principal, payload)


@router.get("/pending", response_model=list[PendingFeedback])
async def pending_feedback(principal: Rater, session: SessionDep) -> list[PendingFeedback]:
    """The customer's finished jobs that have not been rated yet."""
    return await service.pending(session, principal)


@router.get("/{subject_type}/{subject_id}", response_model=FeedbackRead)
async def feedback_for(
    subject_type: SubjectType, subject_id: uuid.UUID, principal: PrincipalDep, session: SessionDep
) -> FeedbackRead:
    """The rating of one job: the customer's own, or any for staff allowed to read feedback
    (404 otherwise, and when the job has not been rated)."""
    return await service.for_subject(session, principal, subject_type, subject_id)
