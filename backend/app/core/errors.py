"""Domain exceptions. Services raise these; `app.api.error_handlers` maps them to HTTP.

Every error has a stable machine-readable `code` (snake_case) that clients may depend on.
"""

from __future__ import annotations

from typing import Any


class DomainError(Exception):
    status_code: int = 400
    default_code: str = "bad_request"
    default_message: str = "The request could not be processed."

    def __init__(
        self,
        message: str | None = None,
        *,
        code: str | None = None,
        details: Any = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.message = message or self.default_message
        self.code = code or self.default_code
        self.details = details
        self.headers = headers
        super().__init__(self.message)


class AuthenticationError(DomainError):
    status_code = 401
    default_code = "unauthenticated"
    default_message = "Authentication is required."


class PermissionDeniedError(DomainError):
    status_code = 403
    default_code = "forbidden"
    default_message = "You do not have permission to do this."


class NotFoundError(DomainError):
    status_code = 404
    default_code = "not_found"
    default_message = "Resource not found."


class ConflictError(DomainError):
    status_code = 409
    default_code = "conflict"
    default_message = "The request conflicts with the current state."


class ValidationError(DomainError):
    status_code = 422
    default_code = "validation_error"
    default_message = "The request contains invalid fields."


class RateLimitError(DomainError):
    status_code = 429
    default_code = "rate_limited"
    default_message = "Too many requests. Please try again later."


class ServiceUnavailableError(DomainError):
    status_code = 503
    default_code = "service_unavailable"
    default_message = "Service is currently unavailable."


class StorageError(DomainError):
    status_code = 503
    default_code = "storage_unavailable"
    default_message = "Object storage is currently unavailable."


class QueueError(DomainError):
    status_code = 503
    default_code = "queue_unavailable"
    default_message = "Background task queue is currently unavailable."
