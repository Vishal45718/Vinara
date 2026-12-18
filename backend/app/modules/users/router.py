"""Authenticated user profile endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import DbSession
from app.api.rate_limits import user_rate_limit
from app.modules.auth.deps import get_current_user
from app.modules.users.models import User
from app.modules.users.schemas import UserMePatch, UserMeRead
from app.modules.users.service import UserService

router = APIRouter(prefix="/users", tags=["users"])
_CURRENT_USER = Depends(get_current_user)


@router.get("/me", response_model=UserMeRead)
def get_me(user: User = _CURRENT_USER) -> UserMeRead:
    """Authenticated. Returns the current active user's own profile."""
    return UserMeRead.model_validate(user)


@router.patch("/me", response_model=UserMeRead, dependencies=[Depends(user_rate_limit("write"))])
def patch_me(
    payload: UserMePatch,
    db: DbSession,
    user: User = _CURRENT_USER,
) -> UserMeRead:
    """Authenticated. Updates the current user's display name and/or preferences."""
    updated = UserService(db).update_profile(
        user,
        display_name=payload.display_name,
        preferences=payload.preferences,
    )
    return UserMeRead.model_validate(updated)
