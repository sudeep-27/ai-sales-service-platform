"""Record-level rules for leads (route permissions say *what*, these say *which*).

* Admins see and act on every lead.
* A sales executive sees leads assigned to them plus unassigned leads (so they can claim
  one); acting on a lead requires it to be theirs. Anything else answers 404.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import Select, false, or_

from app.core.errors import PermissionDeniedError
from app.crm.models import Lead
from app.identity.permissions import RoleName
from app.identity.principal import Principal


def scope_leads(query: Select[Any], principal: Principal) -> Select[Any]:
    query = query.where(Lead.organization_id == principal.organization_id)
    if principal.role is RoleName.ADMIN:
        return query
    if principal.role is RoleName.SALES_EXECUTIVE:
        return query.where(or_(Lead.assigned_to == principal.user_id, Lead.assigned_to.is_(None)))
    return query.where(false())


def ensure_can_work_on(principal: Principal, lead: Lead) -> None:
    """Status changes, edits and activities: admins, or the assigned salesperson."""
    if principal.is_admin or lead.assigned_to == principal.user_id:
        return
    if lead.assigned_to is None:
        raise PermissionDeniedError(
            "Claim this lead before working on it.", code="LEAD_NOT_ASSIGNED_TO_YOU"
        )
    raise PermissionDeniedError("This lead belongs to someone else.")
