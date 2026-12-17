"""POST /api/v1/auth/register and /login against real PostgreSQL (rolled back per test)."""

from __future__ import annotations

import logging
from typing import Any

import pytest
from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.enums import UserRole
from app.modules.auth import security
from app.modules.users.models import User
from app.modules.users.repository import UserRepository

REGISTER = "/api/v1/auth/register"
LOGIN = "/api/v1/auth/login"
PASSWORD = "tangerine-orbit-47"


def payload(**overrides: Any) -> dict[str, Any]:
    return {
        "email": "ada@example.test",
        "password": PASSWORD,
        "display_name": "Ada",
        **overrides,
    }


def user_count(session: Session) -> int:
    return session.scalar(select(func.count()).select_from(User)) or 0


def assert_envelope(body: dict[str, Any], code: str) -> None:
    assert set(body) == {"error"}
    assert set(body["error"]) == {"code", "message", "request_id", "details"}
    assert body["error"]["code"] == code


# ---------------------------------------------------------------- register
def test_register_creates_a_listener(db_client: TestClient, db_session: Session) -> None:
    response = db_client.post(REGISTER, json=payload(email="Ada@Example.TEST"))
    assert response.status_code == 201
    user = response.json()["user"]
    assert user["email"] == "ada@example.test"
    assert user["display_name"] == "Ada"
    assert user["role"] == "listener"
    assert set(user) == {"id", "email", "display_name", "role"}
    assert response.json()["token_type"] == "bearer"
    assert response.json()["expires_in"] == 900
    assert len(response.json()["access_token"].split(".")) == 3
    assert len(response.json()["refresh_token"]) >= 40
    stored = db_session.scalars(select(User)).one()
    assert stored.role is UserRole.LISTENER
    assert stored.is_active is True


def test_password_is_stored_as_argon2id_and_never_returned(
    db_client: TestClient, db_session: Session
) -> None:
    response = db_client.post(REGISTER, json=payload())
    assert PASSWORD not in response.text
    assert "password" not in response.text.lower()
    stored = db_session.scalars(select(User)).one()
    assert stored.password_hash.startswith("$argon2id$")
    assert PASSWORD not in stored.password_hash


def test_duplicate_email_returns_409(db_client: TestClient, db_session: Session) -> None:
    assert db_client.post(REGISTER, json=payload()).status_code == 201
    response = db_client.post(REGISTER, json=payload(display_name="Other"))
    assert response.status_code == 409
    assert_envelope(response.json(), "email_taken")
    assert user_count(db_session) == 1


def test_duplicate_email_differing_only_by_case_returns_409(db_client: TestClient) -> None:
    assert db_client.post(REGISTER, json=payload()).status_code == 201
    response = db_client.post(REGISTER, json=payload(email="ADA@EXAMPLE.TEST"))
    assert response.status_code == 409


def test_unique_violation_race_is_mapped_to_409_and_session_stays_usable(
    db_client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Simulates two concurrent registrations: the pre-check misses, the unique index catches."""
    assert db_client.post(REGISTER, json=payload()).status_code == 201
    monkeypatch.setattr(UserRepository, "get_by_email", lambda _self, _email: None)
    response = db_client.post(REGISTER, json=payload())
    assert response.status_code == 409
    assert_envelope(response.json(), "email_taken")
    monkeypatch.undo()
    assert (
        db_client.post(LOGIN, json={"email": "ada@example.test", "password": PASSWORD}).status_code
        == 200
    )


@pytest.mark.parametrize(
    "bad",
    [
        {"password": "short"},
        {"password": "password123"},
        {"password": "x" * 129},
        {"email": "not-an-email"},
        {"display_name": "   "},
        {"role": "admin"},
        {"is_active": False},
    ],
)
def test_invalid_registration_returns_422_and_creates_nothing(
    db_client: TestClient, db_session: Session, bad: dict[str, Any]
) -> None:
    response = db_client.post(REGISTER, json=payload(**bad))
    assert response.status_code == 422
    assert user_count(db_session) == 0


def test_missing_fields_return_422(db_client: TestClient) -> None:
    assert db_client.post(REGISTER, json={"email": "a@b.co"}).status_code == 422


# ---------------------------------------------------------------- login
def register(client: TestClient, **overrides: Any) -> None:
    assert client.post(REGISTER, json=payload(**overrides)).status_code == 201


def test_login_succeeds_and_records_last_login(db_client: TestClient, db_session: Session) -> None:
    register(db_client)
    assert db_session.scalars(select(User)).one().last_login_at is None
    response = db_client.post(LOGIN, json={"email": "ada@example.test", "password": PASSWORD})
    assert response.status_code == 200
    assert response.json()["user"]["email"] == "ada@example.test"
    assert response.json()["expires_in"] == 900
    assert db_session.scalars(select(User)).one().last_login_at is not None


def test_login_email_is_case_insensitive(db_client: TestClient) -> None:
    register(db_client)
    response = db_client.post(LOGIN, json={"email": " ADA@Example.Test ", "password": PASSWORD})
    assert response.status_code == 200


def test_wrong_password_and_unknown_email_are_indistinguishable(db_client: TestClient) -> None:
    register(db_client)
    wrong_pw = db_client.post(LOGIN, json={"email": "ada@example.test", "password": "nope-nope-1"})
    no_user = db_client.post(LOGIN, json={"email": "ghost@example.test", "password": "nope-nope-1"})
    assert wrong_pw.status_code == no_user.status_code == 401
    wrong_err = wrong_pw.json()["error"]
    no_user_err = no_user.json()["error"]
    assert wrong_err["request_id"]
    assert no_user_err["request_id"]
    assert {k: v for k, v in wrong_err.items() if k != "request_id"} == {
        k: v for k, v in no_user_err.items() if k != "request_id"
    }
    assert_envelope(wrong_pw.json(), "invalid_credentials")


def test_disabled_account_cannot_log_in_and_looks_like_bad_credentials(
    db_client: TestClient, db_session: Session
) -> None:
    register(db_client)
    reference = db_client.post(LOGIN, json={"email": "ada@example.test", "password": "nope-nope-1"})
    db_session.scalars(select(User)).one().is_active = False
    db_session.flush()
    response = db_client.post(LOGIN, json={"email": "ada@example.test", "password": PASSWORD})
    assert response.status_code == 401
    resp_err = response.json()["error"]
    ref_err = reference.json()["error"]
    assert resp_err["request_id"]
    assert ref_err["request_id"]
    assert {k: v for k, v in resp_err.items() if k != "request_id"} == {
        k: v for k, v in ref_err.items() if k != "request_id"
    }


def test_unknown_email_still_spends_hashing_time(
    db_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []
    monkeypatch.setattr(security, "verify_against_dummy", lambda pw: calls.append(pw))
    db_client.post(LOGIN, json={"email": "ghost@example.test", "password": "nope-nope-1"})
    assert calls == ["nope-nope-1"]


def test_login_upgrades_a_weaker_hash(db_client: TestClient, db_session: Session) -> None:
    register(db_client)
    user = db_session.scalars(select(User)).one()
    user.password_hash = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1).hash(PASSWORD)
    db_session.flush()
    old_hash = user.password_hash
    assert (
        db_client.post(LOGIN, json={"email": "ada@example.test", "password": PASSWORD}).status_code
        == 200
    )
    db_session.refresh(user)
    assert user.password_hash != old_hash
    assert security.needs_rehash(user.password_hash) is False
    assert security.verify_password(user.password_hash, PASSWORD)


def test_login_rejects_unknown_fields_and_empty_password(db_client: TestClient) -> None:
    assert (
        db_client.post(LOGIN, json={"email": "a@b.co", "password": "x", "x": 1}).status_code == 422
    )
    assert db_client.post(LOGIN, json={"email": "a@b.co", "password": ""}).status_code == 422


# ---------------------------------------------------------------- cross-cutting
def test_no_password_or_hash_appears_in_logs(
    db_client: TestClient, db_session: Session, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    register(db_client)
    db_client.post(LOGIN, json={"email": "ada@example.test", "password": PASSWORD})
    db_client.post(LOGIN, json={"email": "ada@example.test", "password": "wrong-wrong-1"})
    stored_hash = db_session.scalars(select(User)).one().password_hash
    assert PASSWORD not in caplog.text
    assert "wrong-wrong-1" not in caplog.text
    assert stored_hash not in caplog.text


def test_error_envelope_echoes_incoming_request_id(db_client: TestClient) -> None:
    response = db_client.post(
        LOGIN,
        json={"email": "ghost@example.test", "password": "nope-nope-1"},
        headers={"X-Request-ID": "req-123"},
    )
    assert response.json()["error"]["request_id"] == "req-123"
