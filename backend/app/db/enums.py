"""Database enums. Stored as text with CHECK constraints (cheap to evolve; see context/05)."""

from __future__ import annotations

from enum import StrEnum


class UserRole(StrEnum):
    LISTENER = "listener"
    ARTIST = "artist"
    ADMIN = "admin"


class AlbumType(StrEnum):
    ALBUM = "album"
    SINGLE = "single"
    EP = "ep"
    COMPILATION = "compilation"


class SongStatus(StrEnum):
    UPLOADING = "UPLOADING"
    PROCESSING = "PROCESSING"
    READY = "READY"
    FAILED = "FAILED"


class SongArtistRole(StrEnum):
    PRIMARY = "primary"
    FEATURED = "featured"
    PRODUCER = "producer"
    COMPOSER = "composer"


class PlaylistVisibility(StrEnum):
    PRIVATE = "private"
    UNLISTED = "unlisted"
    PUBLIC = "public"


class SongAssetStatus(StrEnum):
    PENDING_UPLOAD = "PENDING_UPLOAD"
    UPLOADED = "UPLOADED"
    VALIDATED = "VALIDATED"
    REJECTED = "REJECTED"


class SongVariantCodec(StrEnum):
    AAC = "aac"
    OPUS = "opus"


class SongVariantContainer(StrEnum):
    HLS_FMP4 = "hls_fmp4"
    OGG = "ogg"
    WEBM = "webm"


class SongVariantStatus(StrEnum):
    PENDING = "PENDING"
    READY = "READY"
    FAILED = "FAILED"


class PlaybackEventType(StrEnum):
    START = "start"
    COMPLETE = "complete"
    SKIP = "skip"
    STOP = "stop"
