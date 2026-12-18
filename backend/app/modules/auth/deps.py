"""Authentication and role dependencies for API routes."""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.api.deps import DbSession
from app.core.errors import AuthenticationError, PermissionDeniedError
from app.core.logging import set_log_user_id
from app.db.enums import UserRole
from app.modules.auth.tokens import decode_access_token
from app.modules.users.models import User
from app.modules.users.service import UserService

_bearer = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    db: DbSession,
    request: Request,
) -> User:
    if credentials is None:
        raise AuthenticationError("A valid access token is required.", code="invalid_token")
    user_id, _token_role = decode_access_token(
        credentials.credentials, request.app.state.settings.jwt_verification_keys
    )
    user = UserService(db).get_by_id(user_id)
    if user is None or not user.is_active:
        raise AuthenticationError("A valid access token is required.", code="invalid_token")
    uid = str(user.id)
    request.state.user_id = uid
    set_log_user_id(uid)
    return user


def get_optional_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    db: DbSession,
    request: Request,
) -> User | None:
    """Return the authenticated active user, or None when no credentials are supplied."""
    if credentials is None:
        return None
    user_id, _token_role = decode_access_token(
        credentials.credentials, request.app.state.settings.jwt_verification_keys
    )
    user = UserService(db).get_by_id(user_id)
    if user is None or not user.is_active:
        raise AuthenticationError("A valid access token is required.", code="invalid_token")
    uid = str(user.id)
    request.state.user_id = uid
    set_log_user_id(uid)
    return user


def require_role(*roles: UserRole) -> Callable[..., User]:
    def dependency(user: Annotated[User, Depends(get_current_user)]) -> User:
        if user.role not in roles:
            raise PermissionDeniedError("You do not have permission to perform this action.")
        return user

    return dependency
