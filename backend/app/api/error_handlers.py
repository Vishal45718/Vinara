"""Maps domain, validation, HTTP, and unhandled exceptions to the JSON error envelope."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.errors import DomainError
from app.core.errors_tracking import capture_error
from app.core.logging import get_request_id, log_context, redact_sensitive_text, sanitize_request_id

logger = logging.getLogger(__name__)

_HTTP_STATUS_CODES: dict[int, tuple[str, str]] = {
    400: ("bad_request", "The request could not be processed."),
    401: ("unauthenticated", "Authentication is required."),
    403: ("forbidden", "You do not have permission to do this."),
    404: ("not_found", "Resource not found."),
    405: ("method_not_allowed", "Method not allowed."),
    406: ("not_acceptable", "Requested media type is not acceptable."),
    409: ("conflict", "The request conflicts with the current state."),
    415: ("unsupported_media_type", "Unsupported media type."),
    422: ("validation_error", "The request contains invalid fields."),
    429: ("rate_limited", "Too many requests. Please try again later."),
    500: ("internal_error", "An unexpected error occurred."),
    502: ("bad_gateway", "Upstream service returned an invalid response."),
    503: ("service_unavailable", "Service is currently unavailable."),
    504: ("gateway_timeout", "Upstream service timed out."),
}


def error_body(
    code: str, message: str, request_id: str | None, details: object = None
) -> dict[str, Any]:
    return {
        "error": {"code": code, "message": message, "request_id": request_id, "details": details}
    }


def _resolve_request_id(request: Request) -> str | None:
    state_request_id = getattr(request.state, "request_id", None)
    if isinstance(state_request_id, str):
        return state_request_id
    ctx_request_id = get_request_id()
    if ctx_request_id is not None:
        return ctx_request_id
    return sanitize_request_id(request.headers.get("x-request-id"))


def _build_headers(
    request_id: str | None, extra: Mapping[str, str] | None = None
) -> dict[str, str] | None:
    merged: dict[str, str] = dict(extra) if extra else {}
    if request_id is not None:
        merged["X-Request-ID"] = request_id
    return merged or None


async def handle_domain_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, DomainError)  # registered for DomainError only
    request_id = _resolve_request_id(request)
    if exc.status_code >= 500:
        logger.warning(
            "request.domain_error code=%s status=%s message=%s",
            exc.code,
            exc.status_code,
            exc.message,
        )
    body = error_body(exc.code, exc.message, request_id, exc.details)
    return JSONResponse(
        status_code=exc.status_code,
        content=body,
        headers=_build_headers(request_id, exc.headers),
    )


async def handle_validation_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    request_id = _resolve_request_id(request)
    errors = [
        {
            "location": list(error["loc"]),
            "message": redact_sensitive_text(str(error["msg"])),
            "type": error["type"],
        }
        for error in exc.errors()
    ]
    body = error_body(
        "validation_error",
        "The request contains invalid fields.",
        request_id,
        errors,
    )
    return JSONResponse(
        status_code=422,
        content=body,
        headers=_build_headers(request_id),
    )


async def handle_http_exception(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)
    request_id = _resolve_request_id(request)
    code, default_message = _HTTP_STATUS_CODES.get(
        exc.status_code, (f"http_{exc.status_code}", "The request could not be processed.")
    )
    if exc.status_code < 500 and isinstance(exc.detail, str) and exc.detail.strip():
        message = redact_sensitive_text(exc.detail)
    else:
        message = default_message
    body = error_body(code, message, request_id, None)
    return JSONResponse(
        status_code=exc.status_code,
        content=body,
        headers=_build_headers(request_id, exc.headers),
    )


async def handle_unhandled_error(request: Request, exc: Exception) -> JSONResponse:
    request_id = _resolve_request_id(request)
    raw_user_id = getattr(request.state, "user_id", None)
    user_id = str(raw_user_id) if raw_user_id is not None else None
    with log_context(
        request_id=request_id,
        user_id=user_id,
        method=request.method,
        path=request.url.path,
    ):
        capture_error(
            exc,
            settings=request.app.state.settings,
            request_id=request_id,
            user_id=user_id,
            tags={"component": "api", "method": request.method},
        )
        logger.exception(
            "request.unhandled_error method=%s path=%s",
            request.method,
            request.url.path,
        )
    body = error_body(
        "internal_error",
        "An unexpected error occurred.",
        request_id,
        None,
    )
    return JSONResponse(
        status_code=500,
        content=body,
        headers=_build_headers(request_id),
    )


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(DomainError, handle_domain_error)
    app.add_exception_handler(RequestValidationError, handle_validation_error)
    app.add_exception_handler(StarletteHTTPException, handle_http_exception)
    app.add_exception_handler(Exception, handle_unhandled_error)
