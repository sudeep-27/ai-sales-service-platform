"""Who sees which recommendation runs, and what they may do with them.

* Admins see every run.
* A sales executive sees the runs they made and the runs on leads they can see.
* A customer sees only their own runs.
Runs outside that scope answer 404.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import Select, false, or_, select

from app.crm.lead_policies import scope_leads
from app.crm.models import Lead
from app.identity.permissions import RoleName
from app.identity.principal import Principal
from app.recommendations.models import RecommendationRun
from app.recommendations.schemas import RunAction


def scope_runs[S: Select[Any]](query: S, principal: Principal) -> S:
    query = query.where(RecommendationRun.organization_id == principal.organization_id)
    if principal.role is RoleName.ADMIN:
        return query
    if principal.role is RoleName.SALES_EXECUTIVE:
        # not correlated with any `leads` join in the outer query
        visible_leads = scope_leads(select(Lead.id), principal).correlate(None)
        return query.where(
            or_(
                RecommendationRun.created_by == principal.user_id,
                RecommendationRun.lead_id.in_(visible_leads),
            )
        )
    if principal.role is RoleName.CUSTOMER and principal.customer_id is not None:
        return query.where(RecommendationRun.customer_id == principal.customer_id)
    return query.where(false())


def run_actions(principal: Principal, run: RecommendationRun) -> list[RunAction]:
    actions: list[RunAction] = []
    if principal.is_customer:
        if run.lead_id is None:
            actions.append("request_quote")
        return actions
    if run.customer_id is not None and principal.can("quotation:write"):
        actions.append("start_quotation")
    if run.lead_id is not None and principal.can("lead:read"):
        actions.append("view_lead")
    return actions
