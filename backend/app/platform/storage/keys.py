"""Pure, path-traversal-safe object storage key builders (see context/07)."""

from __future__ import annotations

import re
from typing import Literal
from uuid import UUID

KEY_MAX_LENGTH = 1024
_EXT_RE = re.compile(r"^[a-z0-9]{1,10}$")
_CODEC_RE = re.compile(r"^[a-z0-9_-]{1,20}$")
_FILENAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_HEX_HASH_RE = re.compile(r"^[a-f0-9]{16,64}$")


def validate_bucket_name(bucket: str) -> str:
    cleaned = bucket.strip()
    if not cleaned or len(cleaned) > 63 or "/" in cleaned or "\\" in cleaned:
        raise ValueError("Invalid bucket name.")
    if any(ch.isspace() or ord(ch) < 32 for ch in cleaned):
        raise ValueError("Bucket name cannot contain whitespace or control characters.")
    return cleaned


def validate_content_type(content_type: str) -> str:
    cleaned = content_type.strip()
    if not cleaned or any(ord(ch) < 32 for ch in cleaned):
        raise ValueError("content_type cannot be blank or contain control characters.")
    return cleaned


def validate_storage_key(key: str) -> str:
    """Validate that an object key is relative, normalized, and free of path traversal."""
    if not key or len(key) > KEY_MAX_LENGTH:
        raise ValueError("Storage key must be between 1 and 1024 characters.")
    if key.startswith("/") or key.endswith("/") or "\\" in key:
        raise ValueError("Storage key must be a relative forward-slash path.")
    if any(ch.isspace() or ord(ch) < 32 for ch in key):
        raise ValueError("Storage key cannot contain whitespace or control characters.")
    segments = key.split("/")
    if any(seg in {"", ".", ".."} for seg in segments):
        raise ValueError("Storage key contains invalid or traversal path segments.")
    return key


def validate_extension(ext: str) -> str:
    """Normalize and validate a file extension (e.g. 'flac' or '.flac' -> 'flac')."""
    cleaned = ext[1:] if ext.startswith(".") else ext
    cleaned = cleaned.lower()
    if not _EXT_RE.fullmatch(cleaned):
        raise ValueError("Invalid file extension.")
    return cleaned


def validate_codec(codec: str) -> str:
    cleaned = codec.lower()
    if not _CODEC_RE.fullmatch(cleaned):
        raise ValueError("Invalid codec identifier.")
    return cleaned


def validate_segment_filename(filename: str) -> str:
    if filename in {".", ".."} or ".." in filename or not _FILENAME_RE.fullmatch(filename):
        raise ValueError("Invalid media segment filename.")
    return filename


def original_upload_key(song_id: UUID, version: int, ext: str) -> str:
    """Return `originals/{song_id}/v{version}/source.{ext}`."""
    if version < 1:
        raise ValueError("Version must be >= 1.")
    clean_ext = validate_extension(ext)
    return validate_storage_key(f"originals/{song_id}/v{version}/source.{clean_ext}")


def media_prefix(song_id: UUID, version: int, codec: str = "aac") -> str:
    """Return `media/{song_id}/v{version}/{codec}`."""
    if version < 1:
        raise ValueError("Version must be >= 1.")
    clean_codec = validate_codec(codec)
    return validate_storage_key(f"media/{song_id}/v{version}/{clean_codec}")


def media_master_manifest_key(song_id: UUID, version: int, codec: str = "aac") -> str:
    """Return `media/{song_id}/v{version}/{codec}/master.m3u8`."""
    return validate_storage_key(f"{media_prefix(song_id, version, codec)}/master.m3u8")


def media_variant_prefix(song_id: UUID, version: int, bitrate_kbps: int, codec: str = "aac") -> str:
    """Return `media/{song_id}/v{version}/{codec}/{bitrate_kbps}k`."""
    if bitrate_kbps < 1:
        raise ValueError("Bitrate must be positive.")
    return validate_storage_key(f"{media_prefix(song_id, version, codec)}/{bitrate_kbps}k")


def media_variant_playlist_key(
    song_id: UUID, version: int, bitrate_kbps: int, codec: str = "aac"
) -> str:
    """Return `media/{song_id}/v{version}/{codec}/{bitrate_kbps}k/index.m3u8`."""
    return validate_storage_key(
        f"{media_variant_prefix(song_id, version, bitrate_kbps, codec)}/index.m3u8"
    )


def media_variant_object_key(
    song_id: UUID, version: int, bitrate_kbps: int, filename: str, codec: str = "aac"
) -> str:
    """Return `media/{song_id}/v{version}/{codec}/{bitrate_kbps}k/{filename}`."""
    safe_name = validate_segment_filename(filename)
    return validate_storage_key(
        f"{media_variant_prefix(song_id, version, bitrate_kbps, codec)}/{safe_name}"
    )


def image_key(
    kind: Literal["artists", "albums"],
    entity_id: UUID,
    content_hash: str,
    ext: str = "jpg",
) -> str:
    """Return `images/{kind}/{entity_id}/{content_hash}.{ext}`."""
    if kind not in {"artists", "albums"}:
        raise ValueError("Image kind must be 'artists' or 'albums'.")
    clean_hash = content_hash.lower()
    if not _HEX_HASH_RE.fullmatch(clean_hash):
        raise ValueError("Image content hash must be lowercase hex (16-64 chars).")
    clean_ext = validate_extension(ext)
    return validate_storage_key(f"images/{kind}/{entity_id}/{clean_hash}.{clean_ext}")
