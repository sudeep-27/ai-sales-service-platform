"""Aggregates all v1 routers. Each feature module contributes its own `router`."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.csrf import csrf_protect
from app.assistant.router import router as assistant_router
from app.catalog.router import router as catalog_router
from app.core.errors import Problem
from app.crm.lead_router import router as lead_router
from app.crm.router import router as crm_router
from app.engagement.router import router as engagement_router
from app.feedback.router import router as feedback_router
from app.fieldservice.router import router as fieldservice_router
from app.health.router import router as health_router
from app.identity.router import router as identity_router
from app.inventory.router import router as inventory_router
from app.knowledge.router import router as knowledge_router
from app.recommendations.router import router as recommendations_router
from app.reporting.router import router as reporting_router
from app.sales.router import router as sales_router
from app.support.router import router as support_router

API_V1_PREFIX = "/api/v1"

api_router = APIRouter(
    prefix=API_V1_PREFIX,
    dependencies=[Depends(csrf_protect)],
    responses={
        401: {"model": Problem, "description": "Not authenticated"},
        403: {"model": Problem, "description": "Permission denied"},
        422: {"model": Problem, "description": "Validation error"},
        500: {"model": Problem, "description": "Internal server error"},
    },
)
for module_router in (
    health_router,
    identity_router,
    catalog_router,
    inventory_router,
    crm_router,
    lead_router,
    sales_router,
    fieldservice_router,
    support_router,
    recommendations_router,
    reporting_router,
    engagement_router,
    knowledge_router,
    assistant_router,
    feedback_router,
):
    api_router.include_router(module_router)

#: Routes reachable without signing in (enforced by tests/integration/test_authorization.py).
PUBLIC_ROUTES: frozenset[tuple[str, str]] = frozenset(
    {
        ("GET", f"{API_V1_PREFIX}/health/live"),
        ("GET", f"{API_V1_PREFIX}/health/ready"),
        ("POST", f"{API_V1_PREFIX}/auth/register"),
        ("POST", f"{API_V1_PREFIX}/auth/login"),
        ("POST", f"{API_V1_PREFIX}/auth/password/forgot"),
        ("POST", f"{API_V1_PREFIX}/auth/password/reset"),
        ("GET", f"{API_V1_PREFIX}/catalog/categories"),
        ("GET", f"{API_V1_PREFIX}/catalog/products"),
        ("GET", f"{API_V1_PREFIX}/catalog/products/{{product_ref}}"),
    }
)
