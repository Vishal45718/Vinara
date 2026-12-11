from __future__ import annotations

import uuid
from typing import Annotated

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    StringConstraints,
)

from app.db.enums import UserRole
from app.modules.auth.common_passwords import is_common_password

PASSWORD_MIN_LENGTH = 10
PASSWORD_MAX_LENGTH = 128  # bounds hashing cost for oversized inputs


def _normalise_email(value: object) -> object:
    return value.strip().lower() if isinstance(value, str) else value


# Pragmatic syntax check only; deliverability is not verified (no email sending in scope).
Email = Annotated[
    str,
    BeforeValidator(_normalise_email),
    StringConstraints(max_length=320, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$"),
]
DisplayName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


def _reject_common(value: str) -> str:
    if is_common_password(value):
        msg = "This password is too common. Choose a less guessable one."
        raise ValueError(msg)
    return value


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")  # unknown fields (e.g. "role") are an error

    email: Email
    password: Annotated[
        str,
        StringConstraints(min_length=PASSWORD_MIN_LENGTH, max_length=PASSWORD_MAX_LENGTH),
        AfterValidator(_reject_common),
    ]
    display_name: DisplayName


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: Email
    # No policy checks on login: never reveal rules or reject legacy passwords here.
    password: Annotated[str, StringConstraints(min_length=1, max_length=PASSWORD_MAX_LENGTH)]


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    display_name: str
    role: UserRole


class AuthResponse(BaseModel):
    """User identity and credentials returned after registration or login."""

    user: UserRead
    access_token: str
    refresh_token: str
    token_type: str = "bearer"  # noqa: S105
    expires_in: int = 900


class RefreshRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    refresh_token: str
