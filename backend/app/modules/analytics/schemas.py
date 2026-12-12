from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.db.enums import PlaybackEventType

MAX_PLAYBACK_EVENTS_PER_BATCH = 50


class PlaybackEventIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    client_event_id: uuid.UUID
    song_id: uuid.UUID
    version: int = Field(ge=1)
    event_type: PlaybackEventType
    position_ms: int = Field(ge=0)
    played_ms: int = Field(ge=0)
    bitrate_kbps: int = Field(ge=1)
    session_id: uuid.UUID
    occurred_at: datetime


class PlaybackEventsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    events: list[Any] = Field(max_length=MAX_PLAYBACK_EVENTS_PER_BATCH)


class RejectedEventOut(BaseModel):
    index: int
    reason: str


class PlaybackEventsResponse(BaseModel):
    accepted: int
    duplicates: int
    rejected: list[RejectedEventOut] = Field(default_factory=list)
