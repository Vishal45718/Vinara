"""Maps domain errors to the JSON error envelope defined in context/06.

Unhandled exceptions and generated request IDs are added in T38. For now, `request_id` is taken
from an incoming `X-Request-ID` header and is otherwise null.
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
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


async def handle_validation_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    errors = [
        {"location": list(error["loc"]), "message": error["msg"], "type": error["type"]}
        for error in exc.errors()
    ]
    body = error_body(
        "validation_error",
        "The request contains invalid fields.",
        request.headers.get("x-request-id"),
        errors,
    )
    return JSONResponse(status_code=422, content=body)


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(DomainError, handle_domain_error)
    app.add_exception_handler(RequestValidationError, handle_validation_error)
