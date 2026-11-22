"""Application factory. Wiring only — no business logic lives here.

Run with: uvicorn app.main:create_app --factory
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import API_V1_PREFIX, api_router
from app.assistant.service import build_assistant
from app.core.config import Settings, get_settings
from app.core.db import Database
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import REQUEST_ID_HEADER, RequestContextMiddleware
from app.core.rate_limit import RateLimiter
from app.identity.passwords import PasswordService
from app.support.triage import build_triager

logger = structlog.get_logger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        logger.info("startup", environment=settings.app_env.value, version=settings.app_version)
        yield
        await app.state.db.dispose()
        logger.info("shutdown")

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        lifespan=lifespan,
        openapi_url=f"{API_V1_PREFIX}/openapi.json",
        docs_url=None if settings.is_production else f"{API_V1_PREFIX}/docs",
        redoc_url=None,
    )
    app.state.settings = settings
    # Engine creation is lazy (no connection is opened until first use).
    app.state.db = Database(settings)
    app.state.passwords = PasswordService(settings)
    app.state.rate_limiter = RateLimiter()
    # Ticket triage: the AI provider if configured, otherwise rule-based only.
    app.state.triager = build_triager(settings)
    # Sales assistant: AI answers with tools if configured, otherwise search mode.
    app.state.assistant = build_assistant(settings)

    # Middleware order: the last added runs first (outermost).
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Content-Type",
            "Authorization",
            "If-Match",
            "Idempotency-Key",
            "X-Request-ID",
            "X-Requested-With",
        ],
        expose_headers=[REQUEST_ID_HEADER],
    )
    app.add_middleware(RequestContextMiddleware)

    register_exception_handlers(app)
    app.include_router(api_router)
    return app
