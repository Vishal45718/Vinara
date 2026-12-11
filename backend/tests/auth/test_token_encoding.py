from __future__ import annotations

from uuid import uuid4

import jwt
import pytest

from app.core.errors import AuthenticationError
from app.db.enums import UserRole
from app.modules.auth.tokens import (
    ACCESS_TOKEN_TTL_SECONDS,
    create_access_token,
    decode_access_token,
)
from app.modules.users.models import User

SECRET = "a-unit-test-secret-with-at-least-32-bytes"


def test_access_token_contains_identity_role_and_15_minute_lifetime() -> None:
    user_id = uuid4()
    user = User(id=user_id, role=UserRole.ARTIST)
    token = create_access_token(user, SECRET)
    claims = jwt.decode(token, SECRET, algorithms=["HS256"])

    assert claims["sub"] == str(user_id)
    assert claims["role"] == UserRole.ARTIST.value
    assert claims["exp"] - claims["iat"] == ACCESS_TOKEN_TTL_SECONDS == 900
    assert claims["jti"]
    assert decode_access_token(token, SECRET) == (user_id, UserRole.ARTIST)


def test_invalid_signature_is_rejected() -> None:
    user = User(id=uuid4(), role=UserRole.LISTENER)
    token = create_access_token(user, SECRET)
    with pytest.raises(AuthenticationError, match="valid access token"):
        decode_access_token(token, "a-different-test-secret-with-32-bytes")
