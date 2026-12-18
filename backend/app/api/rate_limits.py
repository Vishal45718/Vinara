"""FastAPI dependencies that connect routes to the core rate-limit service."""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from typing import Annotated, Literal

from fastapi import Depends, Request

from app.core.ratelimit import enforce_limit
from app.modules.auth.deps import get_current_user, get_optional_current_user
from app.modules.users.models import User


def enforce_auth_rate_limit(request: Request) -> None:
    host = request.client.host if request.client is not None else "unknown"
    subject = hashlib.sha256(host.encode("utf-8")).hexdigest()
    enforce_limit(request, category="auth", subject=subject, fail_closed=True)


def user_rate_limit(category: Literal["write", "search", "events"]) -> Callable[..., None]:
    if category == "search":

        def search_dependency(
            request: Request,
            user: Annotated[User | None, Depends(get_optional_current_user)],
        ) -> None:
            host = request.client.host if request.client is not None else "unknown"
            subject = (
                str(user.id) if user is not None else hashlib.sha256(host.encode()).hexdigest()
            )
            enforce_limit(request, category="search", subject=subject, fail_closed=False)

        return search_dependency

    def dependency(request: Request, user: Annotated[User, Depends(get_current_user)]) -> None:
        enforce_limit(
            request,
            category=category,
            subject=str(user.id),
            fail_closed=False,
        )

    return dependency
