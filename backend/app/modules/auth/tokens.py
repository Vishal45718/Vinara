"""JWT access-token issuance and validation."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import jwt

from app.core.errors import AuthenticationError
from app.db.enums import UserRole
from app.modules.users.models import User

ACCESS_TOKEN_TTL_SECONDS = 900
JWT_ALGORITHM = "HS256"


def create_access_token(user: User, secret_key: str) -> str:
    now = datetime.now(UTC)
    return jwt.encode(
        {
            "sub": str(user.id),
            "role": user.role.value,
            "iat": now,
            "exp": now + timedelta(seconds=ACCESS_TOKEN_TTL_SECONDS),
            "jti": str(uuid4()),
        },
        secret_key,
        algorithm=JWT_ALGORITHM,
    )


def decode_access_token(token: str, secret_key: str | Sequence[str]) -> tuple[UUID, UserRole]:
    """Decode and validate an access token against the primary or rotated secret keys."""
    keys = (secret_key,) if isinstance(secret_key, str) else tuple(secret_key)
    if not keys:
        raise AuthenticationError("A valid access token is required.", code="invalid_token")
    last_exc: Exception | None = None
    for key in keys:
        try:
            claims = jwt.decode(
                token,
                key,
                algorithms=[JWT_ALGORITHM],
                options={"require": ["sub", "role", "exp", "iat", "jti"]},
            )
            return UUID(claims["sub"]), UserRole(claims["role"])
        except jwt.InvalidSignatureError as exc:
            last_exc = exc
            continue
        except (jwt.InvalidTokenError, KeyError, TypeError, ValueError) as exc:
            raise AuthenticationError(
                "A valid access token is required.", code="invalid_token"
            ) from exc
    raise AuthenticationError(
        "A valid access token is required.", code="invalid_token"
    ) from last_exc
