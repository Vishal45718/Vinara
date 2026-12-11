"""Column helpers shared by all modules."""

from __future__ import annotations

from enum import StrEnum

from sqlalchemy import CheckConstraint, Enum


def enum_column(enum_cls: type[StrEnum], length: int) -> Enum:
    """Non-native enum stored as VARCHAR(length); values (not names) are persisted."""
    return Enum(
        enum_cls,
        native_enum=False,
        create_constraint=False,  # the explicit CheckConstraint from enum_check() is used
        length=length,
        values_callable=lambda e: [member.value for member in e],
        validate_strings=True,
    )


def enum_check(column: str, enum_cls: type[StrEnum], name: str) -> CheckConstraint:
    values = ", ".join(f"'{member.value}'" for member in enum_cls)
    return CheckConstraint(f"{column} IN ({values})", name=name)
