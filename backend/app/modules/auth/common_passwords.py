"""A short deny-list of the most common passwords (NIST 800-63B: block known-bad secrets).

Deliberately small and dependency-free. Replace with a breached-password check (k-anonymity API
or an offline list) when the deployment allows it; record that in an ADR.
"""

from __future__ import annotations

COMMON_PASSWORDS: frozenset[str] = frozenset(
    {
        "password", "password1", "password12", "password123", "password1234", "passw0rd123",
        "1234567890", "12345678910", "0123456789", "0987654321", "1234512345", "1111111111",
        "0000000000", "1q2w3e4r5t", "qwertyuiop", "qwerty1234", "qwerty12345", "qwertyuiop1",
        "asdfghjkl1", "asdfghjklz", "zxcvbnm123", "iloveyou12", "iloveyou123", "letmein1234",
        "welcome123", "welcome1234", "admin12345", "administrator", "changeme123", "changeme12",
        "abcdefghij", "abcd123456", "abc1234567", "trustno1234", "monkey12345", "dragon12345",
        "football123", "baseball123", "superman123", "sunshine123", "princess123", "starwars123",
        "samsung1234", "whatever123", "internet123", "computer123", "mustang1234", "michael1234",
        "shadow12345", "master12345", "login12345", "passpass12", "password!!", "p@ssw0rd123",
        "p@ssword123", "pa$$word123", "correcthorsebatterystaple",
    }
)  # fmt: skip


def is_common_password(password: str) -> bool:
    return password.strip().lower() in COMMON_PASSWORDS
