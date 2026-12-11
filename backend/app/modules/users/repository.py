from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.users.models import User


class UserRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get_by_email(self, email: str) -> User | None:
        """Case-insensitive lookup that matches the `lower(email)` unique index."""
        stmt = select(User).where(func.lower(User.email) == email.lower())
        return self._session.scalars(stmt).first()

    def get_by_id(self, user_id: UUID) -> User | None:
        return self._session.get(User, user_id)

    def add(self, user: User) -> User:
        self._session.add(user)
        self._session.flush()
        return user

    def touch_login(self, user: User, when: datetime) -> None:
        user.last_login_at = when
        self._session.flush()
