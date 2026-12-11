"""UserService is the users module's public interface; it must not rely on callers normalising."""

from __future__ import annotations

import pytest
from sqlalchemy.orm import Session

from app.core.errors import ConflictError
from app.db.enums import UserRole
from app.modules.users.service import UserService
from tests.support.factories import make_user


def test_get_by_email_ignores_case(db_session: Session) -> None:
    user = make_user(db_session, email="ada@example.test")
    assert UserService(db_session).get_by_email("ADA@Example.Test") == user


def test_get_by_email_returns_none_for_unknown(db_session: Session) -> None:
    assert UserService(db_session).get_by_email("nobody@example.test") is None


def test_create_user_lowercases_email_itself(db_session: Session) -> None:
    user = UserService(db_session).create_user(
        email="Grace@Example.TEST", password_hash="h" * 20, display_name="Grace"
    )
    assert user.email == "grace@example.test"


def test_create_user_always_creates_a_listener(db_session: Session) -> None:
    user = UserService(db_session).create_user(
        email="new@example.test", password_hash="h" * 20, display_name="New"
    )
    assert user.role is UserRole.LISTENER


def test_create_user_rejects_case_variant_duplicate(db_session: Session) -> None:
    make_user(db_session, email="dup@example.test")
    with pytest.raises(ConflictError) as info:
        UserService(db_session).create_user(
            email="DUP@example.test", password_hash="h" * 20, display_name="Dup"
        )
    assert info.value.code == "email_taken"
