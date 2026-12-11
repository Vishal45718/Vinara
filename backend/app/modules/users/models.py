from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, CheckConstraint, DateTime, Index, String, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.enums import UserRole
from app.db.mixins import TimestampMixin, UUIDPrimaryKeyMixin
from app.db.types import enum_check, enum_column


class User(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "users"

    email: Mapped[str] = mapped_column(String(320), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    display_name: Mapped[str] = mapped_column(String(100), nullable=False)
    role: Mapped[UserRole] = mapped_column(
        enum_column(UserRole, 20),
        nullable=False,
        default=UserRole.LISTENER,
        server_default="listener",
    )
    preferences: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint("email = lower(email)", name="email_lowercase"),
        CheckConstraint("length(btrim(display_name)) > 0", name="display_name_not_blank"),
        enum_check("role", UserRole, "role_valid"),
    )


# Case-insensitive uniqueness. Emails are also stored lowercase (CHECK above); the index is the
# authority if a code path ever forgets to normalise.
Index("uq_users_email_lower", func.lower(User.email), unique=True)
