"""Authenticated user profile endpoints."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict

from app.db.enums import UserRole
from app.modules.auth.deps import get_current_user
from app.modules.users.models import User

router = APIRouter(prefix="/users", tags=["users"])
_CURRENT_USER = Depends(get_current_user)


class UserMeRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
    display_name: str
    role: UserRole
    preferences: dict[str, Any]
    artist_id: UUID | None = None


@router.get("/me", response_model=UserMeRead)
def get_me(user: User = _CURRENT_USER) -> UserMeRead:
    """Authenticated. Returns the current active user's own profile."""
    return UserMeRead.model_validate(user)
