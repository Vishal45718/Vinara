"""Public interface of the users module (other modules import this, never models/repository)."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError
from app.db.enums import UserRole
from app.modules.users.models import User
from app.modules.users.repository import UserRepository
from app.modules.users.schemas import UserPreferences, UserPreferencesPatch


class UserService:
    def __init__(self, session: Session) -> None:
        self._session = session
        self._repo = UserRepository(session)

    def get_by_email(self, email: str) -> User | None:
        return self._repo.get_by_email(email)

    def get_by_id(self, user_id: UUID) -> User | None:
        return self._repo.get_by_id(user_id)

    def create_user(self, *, email: str, password_hash: str, display_name: str) -> User:
        """Create a listener. The role is never caller-supplied (no privilege escalation)."""
        if self._repo.get_by_email(email) is not None:
            raise _email_taken()
        user = User(
            email=email.lower(),
            password_hash=password_hash,
            display_name=display_name,
            role=UserRole.LISTENER,
        )
        try:
            # SAVEPOINT: a lost race on the unique index must not poison the caller's transaction.
            with self._session.begin_nested():
                self._repo.add(user)
        except IntegrityError as exc:
            raise _email_taken() from exc
        self._session.commit()
        return user

    def record_login(self, user: User, *, new_password_hash: str | None = None) -> None:
        if new_password_hash is not None:
            user.password_hash = new_password_hash
        self._repo.touch_login(user, datetime.now(UTC))
        self._session.commit()

    def promote_to_artist(self, user_id: UUID, *, commit: bool = True) -> User:
        """Promote a listener account to artist; existing artist/admin roles are preserved."""
        user = self._repo.get_by_id(user_id)
        if user is None:
            raise NotFoundError("User not found.", code="user_not_found")
        if user.role is UserRole.LISTENER:
            user.role = UserRole.ARTIST
            self._session.flush()
        if commit:
            self._session.commit()
        return user

    def update_profile(
        self,
        user: User,
        *,
        display_name: str | None = None,
        preferences: UserPreferencesPatch | None = None,
    ) -> User:
        """Update the authenticated user's display name and/or validated preferences."""
        if display_name is not None:
            user.display_name = display_name
        if preferences is not None:
            current = dict(user.preferences) if isinstance(user.preferences, dict) else {}
            updates = preferences.model_dump(exclude_none=True)
            merged = UserPreferences.model_validate({**current, **updates})
            user.preferences = merged.model_dump()
        self._session.commit()
        self._session.refresh(user)
        return user


def _email_taken() -> ConflictError:
    return ConflictError("An account with this email already exists.", code="email_taken")
