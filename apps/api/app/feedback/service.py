"""Customer feedback (PRD W8): after an installation is completed or a ticket is resolved,
the customer can rate it once (1-5, optional comment). A rating of 1 or 2 notifies every
admin so someone follows up. Only the customer the job was for can rate it; the job's
existence and status are checked through the field-service and support services.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit import service as audit
from app.core.errors import BusinessRuleError, ConflictError, NotFoundError, PermissionDeniedError
from app.engagement import service as engagement
from app.engagement.service import NotificationContent
from app.feedback.models import Feedback
from app.feedback.schemas import FeedbackCreate, FeedbackRead, PendingFeedback
from app.fieldservice import service as fieldservice
from app.identity.permissions import RoleName
from app.identity.principal import Principal
from app.support import service as support

LOW_RATING = 2


async def _finished(
    session: AsyncSession, principal: Principal, subject_type: str, subject_id: uuid.UUID | None
) -> list[Any]:
    if subject_type == "ticket":
        return list(await support.finished_tickets_for_customer(session, principal, subject_id))
    return list(
        await fieldservice.finished_installations_for_customer(session, principal, subject_id)
    )


async def _rated(session: AsyncSession, ids: list[uuid.UUID]) -> set[uuid.UUID]:
    if not ids:
        return set()
    return set(
        (await session.execute(select(Feedback.subject_id).where(Feedback.subject_id.in_(ids))))
        .scalars()
        .all()
    )


async def submit(
    session: AsyncSession, principal: Principal, payload: FeedbackCreate
) -> FeedbackRead:
    if not principal.is_customer or principal.customer_id is None:
        raise PermissionDeniedError("Feedback comes from customers.", code="CUSTOMERS_ONLY")
    async with session.begin():
        jobs = await _finished(session, principal, payload.subject_type, payload.subject_id)
        job = jobs[0] if jobs else None
        if job is None:
            raise BusinessRuleError(
                "You can rate a job once it is finished (an installation completed or a "
                "ticket resolved), and only your own.",
                code="FEEDBACK_NOT_AVAILABLE",
            )
        if await _rated(session, [job.id]):
            raise ConflictError("You have already rated this.", code="FEEDBACK_EXISTS")
        row = Feedback(
            organization_id=principal.organization_id,
            customer_id=principal.customer_id,
            submitted_by=principal.user_id,
            subject_type=payload.subject_type,
            subject_id=job.id,
            reference=job.reference,
            technician_id=job.technician_id,
            rating=payload.rating,
            comment=payload.comment,
            follow_up_required=payload.rating <= LOW_RATING,
        )
        session.add(row)
        try:
            await session.flush()
        except IntegrityError as exc:  # a second submit racing the first
            raise ConflictError("You have already rated this.", code="FEEDBACK_EXISTS") from exc
        audit.record(
            session,
            organization_id=principal.organization_id,
            action="feedback.submitted",
            entity_type=payload.subject_type,
            entity_id=job.id,
            actor=principal,
            after={"rating": payload.rating},
        )
        if row.follow_up_required:
            await engagement.notify_role(
                session,
                principal.organization_id,
                RoleName.ADMIN,
                NotificationContent(
                    kind="feedback_low",
                    title=f"Low rating ({payload.rating}/5) for {job.reference}",
                    body=(payload.comment or "No comment.")[:300],
                    link=job.link,
                    entity_type=payload.subject_type,
                    entity_id=job.id,
                ),
            )
        return FeedbackRead.model_validate(row)


async def pending(session: AsyncSession, principal: Principal) -> list[PendingFeedback]:
    """The customer's finished jobs that are not rated yet, newest first."""
    async with session.begin():
        jobs = [("ticket", j) for j in await _finished(session, principal, "ticket", None)] + [
            ("installation", j) for j in await _finished(session, principal, "installation", None)
        ]
        rated = await _rated(session, [j.id for _, j in jobs])
    out = [
        PendingFeedback(
            subject_type=kind,
            subject_id=j.id,
            reference=j.reference,
            title=j.title,
            finished_at=j.finished_at,
            link=j.link,
        )
        for kind, j in jobs
        if j.id not in rated
    ]
    return sorted(out, key=lambda p: p.finished_at, reverse=True)[:10]


async def for_subject(
    session: AsyncSession, principal: Principal, subject_type: str, subject_id: uuid.UUID
) -> FeedbackRead:
    """The rating of one job: the customer's own, or any in the organisation for staff who
    may read feedback. Anything else answers 404."""
    async with session.begin():
        query = select(Feedback).where(
            Feedback.organization_id == principal.organization_id,
            Feedback.subject_type == subject_type,
            Feedback.subject_id == subject_id,
        )
        if principal.is_customer:
            query = query.where(Feedback.customer_id == principal.customer_id)
        elif not principal.can("feedback:read"):
            raise NotFoundError("No feedback for this job.", code="FEEDBACK_NOT_FOUND")
        row = (await session.execute(query)).scalar_one_or_none()
        if row is None:
            raise NotFoundError("No feedback for this job.", code="FEEDBACK_NOT_FOUND")
        return FeedbackRead.model_validate(row)
