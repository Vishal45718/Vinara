from __future__ import annotations

from argon2 import PasswordHasher

from app.modules.auth import security
from app.modules.auth.common_passwords import is_common_password


def test_hash_is_argon2id_and_not_the_password() -> None:
    hashed = security.hash_password("a-long-enough-passphrase")
    assert hashed.startswith("$argon2id$")
    assert "a-long-enough-passphrase" not in hashed


def test_same_password_hashes_differently_each_time() -> None:
    assert security.hash_password("same-password-1") != security.hash_password("same-password-1")


def test_verify_accepts_right_and_rejects_wrong_password() -> None:
    hashed = security.hash_password("right-password-1")
    assert security.verify_password(hashed, "right-password-1") is True
    assert security.verify_password(hashed, "wrong-password-1") is False


def test_verify_never_raises_on_garbage_hash() -> None:
    assert security.verify_password("not-a-hash", "whatever") is False
    assert security.verify_password("", "whatever") is False


def test_current_hashes_do_not_need_rehash_but_weaker_ones_do() -> None:
    assert security.needs_rehash(security.hash_password("pw-for-rehash-1")) is False
    weak = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1).hash("pw-for-rehash-1")
    assert security.needs_rehash(weak) is True


def test_dummy_verification_does_not_raise() -> None:
    security.verify_against_dummy("anything")


def test_common_password_check_is_case_and_space_insensitive() -> None:
    assert is_common_password("Password123")
    assert is_common_password("  QWERTYUIOP  ")
    assert not is_common_password("tangerine-orbit-47")
