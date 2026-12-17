"""Pydantic schemas for user profile and preferences."""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.db.enums import UserRole

AudioQuality = Literal["auto", "low", "medium", "high"]


class UserPreferences(BaseModel):
    model_config = ConfigDict(extra="forbid")

    audio_quality: AudioQuality = "auto"
    explicit: bool = True
    autoplay: bool = True


class UserPreferencesPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    audio_quality: AudioQuality | None = None
    explicit: bool | None = None
    autoplay: bool | None = None


class UserMeRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
    display_name: str
    role: UserRole
    preferences: UserPreferences
    artist_id: UUID | None = None


class UserMePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str | None = Field(default=None, min_length=1, max_length=100)
    preferences: UserPreferencesPatch | None = None

    @field_validator("display_name")
    @classmethod
    def _strip_display_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            raise ValueError("display_name must not be blank.")
        return stripped
