"""Maps domain errors to the JSON error envelope defined in context/06.

Validation errors and unhandled exceptions are mapped in T38; request IDs arrive with it too,
so `request_id` is taken from an incoming `X-Request-ID` header for now and is otherwise null.
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.core.errors import DomainError


def error_body(
    code: str, message: str, request_id: str | None, details: object = None
) -> dict[str, Any]:
    return {
        "error": {"code": code, "message": message, "request_id": request_id, "details": details}
    }


async def handle_domain_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, DomainError)  # registered for DomainError only
    body = error_body(exc.code, exc.message, request.headers.get("x-request-id"), exc.details)
    return JSONResponse(status_code=exc.status_code, content=body)


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(DomainError, handle_domain_error)
