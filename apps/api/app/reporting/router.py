"""Business reports for admins (ADR-034). Read-only; GET requests have no side effects."""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.deps import SessionDep
from app.identity.dependencies import require
from app.identity.principal import Principal
from app.reporting import service
from app.reporting.schemas import ReportOverview

router = APIRouter(prefix="/reports", tags=["reports"])

Reader = Annotated[Principal, Depends(require("report:read"))]


@router.get("/overview", response_model=ReportOverview)
async def overview(
    principal: Reader,
    session: SessionDep,
    start: Annotated[
        date | None,
        Query(alias="from", description="First day, IST (default: start of 5 months ago)"),
    ] = None,
    end: Annotated[
        date | None, Query(alias="to", description="Last day, IST (default: today)")
    ] = None,
) -> ReportOverview:
    """Sales, lead conversion, service levels, technician workload and recommendation use
    for a period of up to 24 calendar months. Figures marked as snapshots (outstanding
    balance, open pipeline, tickets past due, open tickets per technician) describe today,
    whatever the period. Definitions: docs/API.md, Reports."""
    return await service.overview(session, principal, start, end)
