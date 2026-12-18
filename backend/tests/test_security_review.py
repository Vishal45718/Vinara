"""Security review tests: key rotation, production hardening, and API security headers."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.enums import UserRole
from app.db.session import get_db
from app.main import create_app
from app.modules.auth.tokens import create_access_token, decode_access_token
from app.modules.streaming.signer import (
    HmacEdgeStreamSigner,
    StreamTokenError,
    verify_signed_stream_path,
)
from app.modules.users.models import User


def _load_edge_proxy_module() -> ModuleType:
    edge_path = Path(__file__).resolve().parents[2] / "infra" / "edge" / "edge_proxy.py"
    spec = importlib.util.spec_from_file_location("sonara_edge_proxy_security_test", edge_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_jwt_key_rotation_accepts_previous_key_and_rejects_unknown() -> None:
    user = User(
        id=uuid4(),
        email="rotate@example.com",
        password_hash="not-used",
        display_name="Rotate",
        role=UserRole.LISTENER,
        is_active=True,
    )
    old_key = "old-jwt-secret-key-at-least-32-bytes-long"
    new_key = "new-jwt-secret-key-at-least-32-bytes-long"
    unknown_key = "unknown-jwt-secret-key-at-least-32-bytes"

    old_token = create_access_token(user, old_key)
    new_token = create_access_token(user, new_key)
    unknown_token = create_access_token(user, unknown_key)

    assert decode_access_token(old_token, (new_key, old_key)) == (user.id, UserRole.LISTENER)
    assert decode_access_token(new_token, (new_key, old_key)) == (user.id, UserRole.LISTENER)
    with pytest.raises(Exception) as exc_info:
        decode_access_token(unknown_token, (new_key, old_key))
    assert getattr(exc_info.value, "code", None) == "invalid_token"


def test_stream_key_rotation_in_backend_and_edge_proxy() -> None:
    old_secret = "old-stream-secret-at-least-32-bytes-long"
    new_secret = "new-stream-secret-at-least-32-bytes-long"
    song_id = uuid4()

    old_signer = HmacEdgeStreamSigner(base_url="http://localhost:9080", secret=old_secret)
    signed = old_signer.sign_hls_manifest(song_id=song_id, version=1, max_quality_kbps=128)
    raw_path = "/" + signed.manifest_url.split("://", 1)[1].split("/", 1)[1]

    rotating_signer = HmacEdgeStreamSigner(
        base_url="http://localhost:9080",
        secret=new_secret,
        previous_secrets=(old_secret,),
    )
    verified = rotating_signer.verify_path(raw_path)
    assert verified.song_id == str(song_id)

    edge_proxy = _load_edge_proxy_module()
    edge_verified = edge_proxy.verify_stream_path(raw_path, secret=(new_secret, old_secret))
    assert edge_verified.song_id == str(song_id)

    with pytest.raises(StreamTokenError):
        verify_signed_stream_path(raw_path, secret="wrong-secret-at-least-32-bytes-long")


def test_security_settings_validate_rotated_keys_outside_local_and_test() -> None:
    base_kwargs = {
        "app_env": "production",
        "jwt_secret_key": "prod-jwt-secret-key-at-least-32-bytes-long",
        "stream_signing_secret": "prod-stream-secret-at-least-32-bytes-long",
    }
    valid = Settings(
        **base_kwargs,
        jwt_previous_secret_keys=["prev-jwt-secret-key-at-least-32-bytes-long"],
        stream_previous_signing_secrets=["prev-stream-secret-at-least-32-bytes-long"],
    )
    valid.validate_security_settings()

    with pytest.raises(ValueError, match="JWT_PREVIOUS_SECRET_KEYS"):
        Settings(**base_kwargs, jwt_previous_secret_keys=["short"]).validate_security_settings()

    with pytest.raises(ValueError, match="STREAM_PREVIOUS_SIGNING_SECRETS"):
        Settings(
            **base_kwargs, stream_previous_signing_secrets=["short"]
        ).validate_security_settings()


def test_production_disables_docs_and_sets_api_security_headers() -> None:
    prod_settings = Settings(
        app_env="production",
        jwt_secret_key="prod-jwt-secret-key-at-least-32-bytes-long",
        stream_signing_secret="prod-stream-secret-at-least-32-bytes-long",
        cors_origins=["https://sonara.example.com"],
    )
    app = create_app(prod_settings)
    with TestClient(app) as client:
        assert client.get("/docs").status_code == 404
        assert client.get("/openapi.json").status_code == 404
        assert client.get("/redoc").status_code == 404
        health = client.get("/health")
        assert health.status_code == 200
        assert health.headers.get("x-content-type-options") == "nosniff"
        assert health.headers.get("referrer-policy") == "no-referrer"
        assert "*" not in prod_settings.cors_origins


@pytest.mark.db
def test_api_accepts_jwt_signed_with_rotated_previous_key(db_session: Session) -> None:
    old_key = "old-jwt-secret-key-at-least-32-bytes-long"
    new_key = "new-jwt-secret-key-at-least-32-bytes-long"
    user = User(
        email="rotated-api@example.com",
        password_hash="not-used",
        display_name="Rotated API User",
        role=UserRole.LISTENER,
        is_active=True,
    )
    db_session.add(user)
    db_session.flush()

    app = create_app(
        Settings(
            app_env="test",
            jwt_secret_key=new_key,
            jwt_previous_secret_keys=[old_key],
        )
    )
    app.dependency_overrides[get_db] = lambda: db_session
    old_token = create_access_token(user, old_key)
    with TestClient(app) as client:
        res = client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {old_token}"})
        assert res.status_code == 200
        assert res.json()["email"] == "rotated-api@example.com"
        assert res.headers.get("x-content-type-options") == "nosniff"
