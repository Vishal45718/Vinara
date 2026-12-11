from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import AuthenticationError
from app.modules.auth import security
from app.modules.auth.models import RefreshToken
from app.modules.auth.schemas import LoginRequest, RegisterRequest
from app.modules.auth.tokens import ACCESS_TOKEN_TTL_SECONDS, create_access_token
from app.modules.users.models import User
from app.modules.users.service import UserService

REFRESH_TOKEN_TTL = timedelta(days=30)


def _invalid_credentials() -> AuthenticationError:
    # One message and code for unknown email, wrong password and disabled account.
    return AuthenticationError("Incorrect email or password.", code="invalid_credentials")


class AuthService:
    def __init__(self, session: Session, settings: Settings | None = None) -> None:
        self._session = session
        self._users = UserService(session)
        self._settings = settings or get_settings()

    def register(self, data: RegisterRequest) -> dict[str, object]:
        user = self._users.create_user(
            email=data.email,
            password_hash=security.hash_password(data.password),
            display_name=data.display_name,
        )
        return self._issue_session(user)

    def login(self, data: LoginRequest) -> dict[str, object]:
        user = self._users.get_by_email(data.email)
        if user is None:
            security.verify_against_dummy(data.password)
            raise _invalid_credentials()
        if not security.verify_password(user.password_hash, data.password) or not user.is_active:
            raise _invalid_credentials()
        upgraded = (
            security.hash_password(data.password)
            if security.needs_rehash(user.password_hash)
            else None
        )
        self._users.record_login(user, new_password_hash=upgraded)
        return self._issue_session(user)

    def refresh(self, raw_token: str) -> dict[str, object]:
        token_hash = _hash_refresh_token(raw_token)
        stored = self._session.scalars(
            select(RefreshToken).where(RefreshToken.token_hash == token_hash).with_for_update()
        ).one_or_none()
        if stored is None:
            raise _invalid_refresh_token()
        now = datetime.now(UTC)
        if stored.revoked_at is not None:
            self._session.execute(
                update(RefreshToken)
                .where(RefreshToken.family_id == stored.family_id)
                .values(revoked_at=now)
            )
            self._session.commit()
            raise _invalid_refresh_token()
        if stored.expires_at <= now:
            raise _invalid_refresh_token()
        user = self._users.get_by_id(stored.user_id)
        if user is None or not user.is_active:
            raise _invalid_refresh_token()
        replacement, raw_replacement = self._new_refresh_token(user.id, stored.family_id)
        self._session.add(replacement)
        self._session.flush()
        stored.revoked_at = now
        stored.replaced_by = replacement.id
        self._session.commit()
        return _token_response(user, raw_replacement, self._settings.jwt_secret_key)

    def logout(self, raw_token: str) -> None:
        stored = self._session.scalars(
            select(RefreshToken).where(RefreshToken.token_hash == _hash_refresh_token(raw_token))
        ).one_or_none()
        if stored is not None:
            now = datetime.now(UTC)
            self._session.execute(
                update(RefreshToken)
                .where(RefreshToken.family_id == stored.family_id)
                .values(revoked_at=now)
            )
            self._session.commit()

    def _issue_session(self, user: User) -> dict[str, object]:
        refresh, raw_token = self._new_refresh_token(user.id, uuid.uuid4())
        self._session.add(refresh)
        self._session.commit()
        return _token_response(user, raw_token, self._settings.jwt_secret_key)

    @staticmethod
    def _new_refresh_token(user_id: uuid.UUID, family_id: uuid.UUID) -> tuple[RefreshToken, str]:
        raw = secrets.token_urlsafe(32)
        token = RefreshToken(
            user_id=user_id,
            family_id=family_id,
            token_hash=_hash_refresh_token(raw),
            expires_at=datetime.now(UTC) + REFRESH_TOKEN_TTL,
        )
        return token, raw


def _hash_refresh_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _invalid_refresh_token() -> AuthenticationError:
    return AuthenticationError("A valid refresh token is required.", code="invalid_refresh_token")


def _token_response(user: User, refresh_token: str, secret_key: str) -> dict[str, object]:
    return {
        "user": user,
        "access_token": create_access_token(user, secret_key),
        "refresh_token": refresh_token,
        "token_type": "bearer",
        "expires_in": ACCESS_TOKEN_TTL_SECONDS,
    }
