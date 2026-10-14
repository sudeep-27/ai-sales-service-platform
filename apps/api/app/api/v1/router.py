"""Aggregates all v1 routers. Each feature module contributes its own `router`."""

from __future__ import annotations

from fastapi import APIRouter

from app.core.errors import Problem
from app.health.router import router as health_router

API_V1_PREFIX = "/api/v1"

api_router = APIRouter(
    prefix=API_V1_PREFIX,
    responses={
        422: {"model": Problem, "description": "Validation error"},
        500: {"model": Problem, "description": "Internal server error"},
    },
)
api_router.include_router(health_router)
