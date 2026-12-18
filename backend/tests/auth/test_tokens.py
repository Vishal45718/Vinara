from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import jwt
import pytest
from fastapi import Depends
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.enums import UserRole
from app.modules.auth.deps import require_role
from app.modules.auth.models import RefreshToken

REGISTER = "/api/v1/auth/register"
REFRESH = "/api/v1/auth/refresh"
LOGOUT = "/api/v1/auth/logout"
ME = "/api/v1/users/me"
PASSWORD = "tangerine-orbit-47"
_ARTIST_ROLE_DEP = Depends(require_role(UserRole.ARTIST))


def registration() -> dict[str, str]:
    return {"email": "tokens@example.test", "password": PASSWORD, "display_name": "Tokens"}


def register(client: TestClient) -> dict[str, Any]:
    response = client.post(REGISTER, json=registration())
    assert response.status_code == 201
    return response.json()


def test_refresh_rotates_and_stores_only_hash(db_client: TestClient, db_session: Session) -> None:
    first = register(db_client)
    old_raw = first["refresh_token"]
    rows = list(db_session.scalars(select(RefreshToken)).all())
    assert len(rows) == 1
    assert rows[0].token_hash == hashlib.sha256(old_raw.encode()).hexdigest()
    assert old_raw not in rows[0].token_hash

    response = db_client.post(REFRESH, json={"refresh_token": old_raw})
    assert response.status_code == 200
    rotated = response.json()
    assert rotated["refresh_token"] != old_raw
    assert rotated["access_token"] != first["access_token"]
    db_session.refresh(rows[0])
    assert rows[0].revoked_at is not None
    assert rows[0].replaced_by is not None


def test_reuse_revokes_entire_refresh_family(db_client: TestClient, db_session: Session) -> None:
    first = register(db_client)
    second = db_client.post(REFRESH, json={"refresh_token": first["refresh_token"]}).json()
    rejected = db_client.post(REFRESH, json={"refresh_token": first["refresh_token"]})
    assert rejected.status_code == 401
    family_rows = list(db_session.scalars(select(RefreshToken)).all())
    assert len(family_rows) == 2
    assert all(row.revoked_at is not None for row in family_rows)
    final_refresh = db_client.post(REFRESH, json={"refresh_token": second["refresh_token"]})
    assert final_refresh.status_code == 401


def test_logout_revokes_family_and_is_idempotent(db_client: TestClient) -> None:
    first = register(db_client)
    second = db_client.post(REFRESH, json={"refresh_token": first["refresh_token"]}).json()
    first_logout = db_client.post(LOGOUT, json={"refresh_token": second["refresh_token"]})
    second_logout = db_client.post(LOGOUT, json={"refresh_token": second["refresh_token"]})
    revoked_refresh = db_client.post(REFRESH, json={"refresh_token": first["refresh_token"]})
    assert first_logout.status_code == second_logout.status_code == 204
    assert revoked_refresh.status_code == 401


def test_users_me_requires_and_returns_current_user(db_client: TestClient) -> None:
    tokens = register(db_client)
    assert db_client.get(ME).status_code == 401
    response = db_client.get(ME, headers={"Authorization": f"Bearer {tokens['access_token']}"})
    assert response.status_code == 200
    assert response.json()["email"] == "tokens@example.test"
    assert response.json()["preferences"] == {
        "audio_quality": "auto",
        "explicit": True,
        "autoplay": True,
    }


def test_invalid_access_token_is_401(db_client: TestClient) -> None:
    assert db_client.get(ME, headers={"Authorization": "Bearer invalid"}).status_code == 401


def test_expired_access_token_is_401(db_client: TestClient) -> None:
    now = datetime.now(UTC)
    secret = db_client.app.state.settings.jwt_secret_key
    token = jwt.encode(
        {
            "sub": str(uuid4()),
            "role": "listener",
            "iat": now - timedelta(minutes=20),
            "exp": now - timedelta(minutes=5),
            "jti": str(uuid4()),
        },
        secret,
        algorithm="HS256",
    )
    response = db_client.get(ME, headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401


def test_require_role_rejects_wrong_role(db_client: TestClient) -> None:
    def artist_only(user: Any = _ARTIST_ROLE_DEP) -> dict[str, bool]:
        del user
        return {"ok": True}

    db_client.app.add_api_route(
        "/test/artist-only",
        artist_only,
        methods=["GET"],
    )
    tokens = register(db_client)
    response = db_client.get(
        "/test/artist-only", headers={"Authorization": f"Bearer {tokens['access_token']}"}
    )
    assert response.status_code == 403


def test_production_rejects_placeholder_secret() -> None:
    from app.main import create_app

    with pytest.raises(ValueError, match="JWT_SECRET_KEY"):
        create_app(Settings(app_env="production"))

    with pytest.raises(ValueError, match="STREAM_SIGNING_SECRET"):
        create_app(
            Settings(
                app_env="production",
                jwt_secret_key="non-placeholder-jwt-secret-32-bytes!",
            )
        )
