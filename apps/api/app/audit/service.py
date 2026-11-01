"""Audit trail writer. Call inside the same transaction as the change being audited."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.models import AuditLog
from app.core.request_context import get_request_id
from app.identity.principal import Principal

# Never copy these into audit snapshots.
_SECRET_FIELDS = frozenset({"password", "password_hash", "token", "token_hash"})


def _clean(data: dict[str, Any] | None) -> dict[str, Any] | None:
    if data is None:
        return None
    return {
        k: (str(v) if not isinstance(v, (str, int, float, bool, type(None))) else v)
        for k, v in data.items()
        if k not in _SECRET_FIELDS
    }


def record(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    action: str,
    entity_type: str,
    entity_id: uuid.UUID | None,
    actor: Principal | None = None,
    actor_id: uuid.UUID | None = None,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
    ip: str | None = None,
) -> None:
    resolved_actor = actor.user_id if actor else actor_id
    session.add(
        AuditLog(
            organization_id=organization_id,
            actor_id=resolved_actor,
            actor_type="user" if resolved_actor else "anonymous",
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            before=_clean(before),
            after=_clean(after),
            ip=ip,
            request_id=get_request_id(),
        )
    )
