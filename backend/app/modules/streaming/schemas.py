"""Schemas for authorised HLS streaming responses and query options."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import BaseModel


class StreamQualityOption(StrEnum):
    AUTO = "auto"
    KBPS_64 = "64"
    KBPS_128 = "128"
    KBPS_320 = "320"


class StreamQualityRead(BaseModel):
    bitrate_kbps: int


class StreamAuthorizationRead(BaseModel):
    song_id: UUID
    version: int
    protocol: Literal["hls"] = "hls"
    manifest_url: str
    expires_at: datetime
    qualities: list[StreamQualityRead]
    max_quality_kbps: int
