"""Pydantic schemas for liked songs."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel


class LikedSongItemRead(BaseModel):
    song_id: uuid.UUID
    liked_at: datetime
    liked: bool = True


class LikedSongsPage(BaseModel):
    items: list[LikedSongItemRead]
    next_cursor: str | None = None


class FollowedArtistItemRead(BaseModel):
    artist_id: uuid.UUID
    followed_at: datetime
    is_followed: bool = True


class FollowedArtistsPage(BaseModel):
    items: list[FollowedArtistItemRead]
    next_cursor: str | None = None
