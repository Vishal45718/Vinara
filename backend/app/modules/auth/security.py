"""Password hashing with argon2id (context/08, ADR-013).

Parameters are argon2-cffi's defaults, i.e. the RFC 9106 "low memory" profile:
time_cost=3, memory_cost=64 MiB, parallelism=4, 32-byte hash, 16-byte salt.
Verification costs ~50-100 ms and 64 MiB per attempt, which is why /auth/* gets strict rate
limits in T41. If parameters are raised later, `needs_rehash` upgrades hashes on next login.
"""

from __future__ import annotations

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

_hasher = PasswordHasher()

# Verified against when the email is unknown, so "no such user" costs the same as "wrong password".
_DUMMY_HASH = _hasher.hash("not-a-real-account-password")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


def verify_against_dummy(password: str) -> None:
    """Burn the same CPU as a real verification; the result is intentionally ignored."""
    verify_password(_DUMMY_HASH, password)
