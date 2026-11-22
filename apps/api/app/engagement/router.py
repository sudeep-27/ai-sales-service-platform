from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import SessionDep
from app.engagement import service
from app.engagement.schemas import MarkAllReadResult, NotificationList, NotificationRead
from app.identity.dependencies import PrincipalDep

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("", response_model=NotificationList)
async def list_notifications(
    principal: PrincipalDep,
    session: SessionDep,
    unread_only: bool = False,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
) -> NotificationList:
    """The signed-in user's own notifications, newest first, a page at a time."""
    page = await service.list_for_user(
        session, principal, unread_only=unread_only, limit=limit, offset=offset
    )
    return NotificationList(
        items=[NotificationRead.model_validate(n) for n in page.items],
        unread_count=page.unread,
        total=page.total,
    )


@router.post("/{notification_id}/read", response_model=NotificationRead)
async def mark_read(
    notification_id: uuid.UUID, principal: PrincipalDep, session: SessionDep
) -> NotificationRead:
    return NotificationRead.model_validate(
        await service.mark_read(session, principal, notification_id)
    )


@router.post("/read-all", response_model=MarkAllReadResult)
async def mark_all_read(principal: PrincipalDep, session: SessionDep) -> MarkAllReadResult:
    return MarkAllReadResult(updated=await service.mark_all_read(session, principal))
