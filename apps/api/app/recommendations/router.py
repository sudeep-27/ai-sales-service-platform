from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import SessionDep
from app.core.schemas import OffsetPage
from app.identity.dependencies import require
from app.identity.principal import Principal
from app.recommendations import service
from app.recommendations.schemas import (
    CategorySlug,
    QuestionnaireOut,
    QuoteRequest,
    RecommenderSettings,
    RecommenderSettingsUpdate,
    RunCreate,
    RunDetail,
    RunListItem,
)

router = APIRouter(prefix="/recommendations", tags=["recommendations"])

Recommender = Annotated[Principal, Depends(require("recommendation:run"))]
#: Scoring weights are part of how the catalogue is sold: catalogue managers (admins).
ScoringManager = Annotated[Principal, Depends(require("catalog:manage"))]


@router.get("/questionnaires", response_model=list[QuestionnaireOut])
async def list_questionnaires(
    principal: Recommender, session: SessionDep
) -> list[QuestionnaireOut]:
    """The questions per category (solar, CCTV, water purifiers) for the categories this
    business sells, with labels, units, limits and options to render the form."""
    return await service.questionnaires(session, principal)


@router.post("/{category}/runs", response_model=RunDetail, status_code=status.HTTP_201_CREATED)
async def create_run(
    category: CategorySlug, payload: RunCreate, principal: Recommender, session: SessionDep
) -> RunDetail:
    """Rank the category's products for these answers and store the run. The engine is
    rule-based (filters + weighted scores, docs/AI_DESIGN.md §A); every ranked product
    comes with its score breakdown, and every excluded one with the reasons. Customers run
    for themselves; staff may attach the run to a lead or a customer."""
    return await service.create_run(session, principal, category, payload)


@router.get("/runs", response_model=OffsetPage[RunListItem])
async def list_runs(
    principal: Recommender,
    session: SessionDep,
    lead_id: uuid.UUID | None = None,
    customer_id: uuid.UUID | None = None,
    category: CategorySlug | None = None,
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> OffsetPage[RunListItem]:
    """Newest first. Admins see every run, sales executives theirs and those on leads they
    can see, customers their own."""
    items, total = await service.list_runs(
        session,
        principal,
        service.RunFilters(
            lead_id=lead_id,
            customer_id=customer_id,
            category=category,
            page=page,
            page_size=page_size,
        ),
    )
    return OffsetPage[RunListItem](items=items, total=total, page=page, page_size=page_size)


@router.get("/runs/{run_id}", response_model=RunDetail)
async def get_run(run_id: uuid.UUID, principal: Recommender, session: SessionDep) -> RunDetail:
    return await service.get_run(session, principal, run_id)


@router.post("/runs/{run_id}/request-quote", response_model=RunDetail)
async def request_quote(
    run_id: uuid.UUID, payload: QuoteRequest, principal: Recommender, session: SessionDep
) -> RunDetail:
    """Customers: ask for a quotation from this recommendation. Creates a lead for the
    sales team (or adds to the customer's open lead in this category). Repeating it changes
    nothing."""
    return await service.request_quote(session, principal, run_id, payload)


@router.get("/settings", response_model=RecommenderSettings)
async def get_settings(principal: ScoringManager, session: SessionDep) -> RecommenderSettings:
    """The factor weights per category (current and default) and the out-of-stock rule."""
    return await service.get_settings(session, principal)


@router.put("/settings", response_model=RecommenderSettings)
async def update_settings(
    payload: RecommenderSettingsUpdate, principal: ScoringManager, session: SessionDep
) -> RecommenderSettings:
    """Change the weights (each factor 0-1, adding up to 1 per category; 422
    `VALIDATION_ERROR` with `weights.<category>` errors otherwise) and whether out-of-stock
    products are left out. New runs use them; earlier runs keep the weights they used."""
    return await service.update_settings(session, principal, payload)
