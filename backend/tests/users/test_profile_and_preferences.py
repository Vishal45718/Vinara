"""Unit and DB-backed API tests for user profile and preferences (T30)."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.modules.streaming.service import preference_quality_cap_kbps
from app.modules.users.models import User
from app.modules.users.schemas import UserMePatch, UserPreferences


def _register_and_login(
    client: TestClient,
    *,
    email: str,
    password: str = "Str0ngPass!123",  # noqa: S107
) -> dict[str, str]:
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "display_name": "Listener"},
    )
    assert reg.status_code == 201, reg.text
    token = reg.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_user_preferences_validation_rejects_unknown_keys_and_invalid_values() -> None:
    with pytest.raises(ValidationError):
        UserPreferences.model_validate({"unknown_key": True})

    with pytest.raises(ValidationError):
        UserPreferences.model_validate({"audio_quality": "lossless"})

    with pytest.raises(ValidationError):
        UserMePatch.model_validate({"display_name": "   "})

    patch = UserMePatch.model_validate(
        {"display_name": "  New Name  ", "preferences": {"audio_quality": "medium"}}
    )
    assert patch.display_name == "New Name"
    assert patch.preferences is not None
    assert patch.preferences.audio_quality == "medium"


def test_streaming_quality_selection_consumes_user_preferences() -> None:
    user = User(
        id=uuid.uuid4(),
        email="pref-stream@example.com",
        password_hash="hash",
        display_name="Listener",
        preferences=UserPreferences(audio_quality="auto", explicit=False).model_dump(),
    )
    assert preference_quality_cap_kbps(user) is None

    user.preferences = {"audio_quality": "128"}
    assert preference_quality_cap_kbps(user) == 128

    user.preferences = {"audio_quality": "data_saver"}
    assert preference_quality_cap_kbps(user) == 64


@pytest.mark.db
def test_get_and_patch_users_me_profile_and_preferences(
    db_client: tuple[TestClient, Session],
) -> None:
    client, _db = db_client

    assert client.get("/api/v1/users/me").status_code == 401
    assert client.patch("/api/v1/users/me", json={"display_name": "X"}).status_code == 401

    headers = _register_and_login(client, email="profile-t30@example.com")

    me = client.get("/api/v1/users/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["preferences"] == {
        "audio_quality": "auto",
        "explicit": True,
        "autoplay": True,
    }

    # Unknown preference key -> 422.
    bad_key = client.patch(
        "/api/v1/users/me",
        headers=headers,
        json={"preferences": {"unknown": 1}},
    )
    assert bad_key.status_code == 422
    assert bad_key.json()["error"]["code"] == "validation_error"

    # Invalid audio_quality -> 422.
    bad_quality = client.patch(
        "/api/v1/users/me",
        headers=headers,
        json={"preferences": {"audio_quality": "ultra"}},
    )
    assert bad_quality.status_code == 422

    # Valid partial update merges preferences and trims display_name.
    updated = client.patch(
        "/api/v1/users/me",
        headers=headers,
        json={
            "display_name": "  Updated Listener  ",
            "preferences": {"audio_quality": "medium", "explicit": False},
        },
    )
    assert updated.status_code == 200
    body: dict[str, Any] = updated.json()
    assert body["display_name"] == "Updated Listener"
    assert body["preferences"] == {
        "audio_quality": "medium",
        "explicit": False,
        "autoplay": True,
    }
