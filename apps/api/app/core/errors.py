"""Error contract: every error response is RFC 9457 Problem Details.

Services raise subclasses of `AppError` with a stable machine-readable `code`.
Handlers registered by `register_exception_handlers` convert them (and FastAPI
validation / HTTP errors, and unexpected exceptions) into one response shape:

    {
      "type": "about:blank",
      "title": "Not found",
      "status": 404,
      "code": "NOT_FOUND",
      "detail": "Quotation not found",
      "errors": [],
      "request_id": "..."
    }
"""

from __future__ import annotations

from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.request_context import get_request_id

PROBLEM_JSON = "application/problem+json"


class FieldError(BaseModel):
    field: str
    message: str
    code: str | None = None


class Problem(BaseModel):
    """Schema of every error body (also documented in OpenAPI)."""

    type: str = "about:blank"
    title: str
    status: int
    code: str
    detail: str | None = None
    errors: list[FieldError] = Field(default_factory=list)
    request_id: str | None = None


class AppError(Exception):
    """Base class for expected, domain-level errors."""

    status_code: int = HTTPStatus.BAD_REQUEST
    code: str = "BAD_REQUEST"
    title: str = "Bad request"

    def __init__(
        self,
        detail: str | None = None,
        *,
        code: str | None = None,
        errors: list[FieldError] | None = None,
    ) -> None:
        super().__init__(detail or self.title)
        self.detail = detail
        if code is not None:
            self.code = code
        self.errors = errors or []
        self.headers: dict[str, str] | None = None


class NotFoundError(AppError):
    status_code = HTTPStatus.NOT_FOUND
    code = "NOT_FOUND"
    title = "Not found"


class PermissionDeniedError(AppError):
    status_code = HTTPStatus.FORBIDDEN
    code = "PERMISSION_DENIED"
    title = "Permission denied"


class AuthenticationError(AppError):
    status_code = HTTPStatus.UNAUTHORIZED
    code = "NOT_AUTHENTICATED"
    title = "Not authenticated"


class ConflictError(AppError):
    status_code = HTTPStatus.CONFLICT
    code = "CONFLICT"
    title = "Conflict"


class BusinessRuleError(AppError):
    status_code = HTTPStatus.UNPROCESSABLE_ENTITY
    code = "BUSINESS_RULE_VIOLATION"
    title = "Business rule violation"


class ServiceUnavailableError(AppError):
    status_code = HTTPStatus.SERVICE_UNAVAILABLE
    code = "SERVICE_UNAVAILABLE"
    title = "Service unavailable"


def problem_response(
    *,
    status: int,
    code: str,
    title: str,
    detail: str | None = None,
    errors: list[FieldError] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    body = Problem(
        title=title,
        status=status,
        code=code,
        detail=detail,
        errors=errors or [],
        request_id=get_request_id(),
    )
    return JSONResponse(
        status_code=status,
        content=body.model_dump(),
        media_type=PROBLEM_JSON,
        headers=headers,
    )


def _field_path(loc: tuple[Any, ...] | list[Any]) -> str:
    # Drop the leading "body"/"query"/"path" marker and render e.g. items[0].quantity
    sources = {"body", "query", "path", "header", "cookie"}
    parts = list(loc[1:]) if loc and loc[0] in sources else list(loc)
    path = ""
    for part in parts:
        if isinstance(part, int):
            path += f"[{part}]"
        else:
            path += f".{part}" if path else str(part)
    return path or str(loc[0] if loc else "")


async def _app_error_handler(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, AppError)  # noqa: S101 - narrowing for the type checker
    return problem_response(
        status=int(exc.status_code),
        code=exc.code,
        title=exc.title,
        detail=exc.detail,
        errors=exc.errors,
        headers=exc.headers,
    )


async def _integrity_error_handler(_: Request, exc: Exception) -> JSONResponse:
    # A database constraint caught something the service layer did not. Never echo the
    # driver message (it can contain data); services map expected cases to specific codes.
    return problem_response(
        status=HTTPStatus.CONFLICT,
        code="CONSTRAINT_VIOLATION",
        title="Conflict",
        detail="The request conflicts with existing data or a business rule.",
    )


async def _validation_error_handler(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)  # noqa: S101
    errors = [
        FieldError(
            field=_field_path(err.get("loc", ())),
            message=err.get("msg", ""),
            code=err.get("type"),
        )
        for err in exc.errors()
    ]
    return problem_response(
        status=HTTPStatus.UNPROCESSABLE_ENTITY,
        code="VALIDATION_ERROR",
        title="Validation error",
        detail="The request contains invalid fields.",
        errors=errors,
    )


async def _http_error_handler(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)  # noqa: S101
    status = HTTPStatus(exc.status_code)
    detail = exc.detail if isinstance(exc.detail, str) else None
    return problem_response(
        status=status.value,
        code=status.name,
        title=status.phrase,
        detail=detail,
        headers=dict(exc.headers) if exc.headers else None,
    )


def internal_error_response() -> JSONResponse:
    """Generic 500 body. Used by `RequestContextMiddleware` for unexpected exceptions,
    which are logged with a traceback there; internals are never sent to the client."""
    return problem_response(
        status=HTTPStatus.INTERNAL_SERVER_ERROR,
        code="INTERNAL_ERROR",
        title="Internal server error",
        detail="An unexpected error occurred. Quote the request_id when reporting it.",
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Register handlers for expected errors.

    Unexpected exceptions are deliberately *not* registered here: Starlette routes
    `Exception` handlers to its outermost middleware, outside our request-context
    middleware, which would lose the request id. They are handled in
    `app.core.middleware.RequestContextMiddleware` instead.
    """
    app.add_exception_handler(AppError, _app_error_handler)
    app.add_exception_handler(IntegrityError, _integrity_error_handler)
    app.add_exception_handler(RequestValidationError, _validation_error_handler)
    app.add_exception_handler(StarletteHTTPException, _http_error_handler)
