from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.modules.auth.schemas import LoginRequest, RegisterRequest

GOOD = {"email": "ada@example.test", "password": "tangerine-orbit-47", "display_name": "Ada"}


def test_email_is_trimmed_and_lowercased() -> None:
    req = RegisterRequest(**{**GOOD, "email": "  Ada@Example.TEST "})
    assert req.email == "ada@example.test"


def test_display_name_is_trimmed() -> None:
    assert RegisterRequest(**{**GOOD, "display_name": "  Ada L.  "}).display_name == "Ada L."


@pytest.mark.parametrize(
    "email", ["", "plain", "a@b", "a b@c.d", "@x.com", "x@@y.com", "a@b." + "c" * 330]
)
def test_invalid_emails_are_rejected(email: str) -> None:
    with pytest.raises(ValidationError):
        RegisterRequest(**{**GOOD, "email": email})


@pytest.mark.parametrize(
    "password", ["", "short", "123456789", "x" * 129, "password123", "QWERTYUIOP"]
)
def test_unacceptable_passwords_are_rejected(password: str) -> None:
    with pytest.raises(ValidationError):
        RegisterRequest(**{**GOOD, "password": password})


def test_password_is_not_trimmed_or_altered() -> None:
    assert (
        RegisterRequest(**{**GOOD, "password": " spaced passphrase "}).password
        == " spaced passphrase "
    )


def test_blank_display_name_is_rejected() -> None:
    with pytest.raises(ValidationError):
        RegisterRequest(**{**GOOD, "display_name": "   "})


def test_unknown_fields_are_rejected() -> None:
    with pytest.raises(ValidationError):
        RegisterRequest(**GOOD, role="admin")  # type: ignore[call-arg]


def test_login_does_not_apply_password_policy() -> None:
    assert LoginRequest(email="a@b.co", password="x").password == "x"
