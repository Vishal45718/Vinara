"""Unit tests for upload-init request schemas and audio content-type mapping."""

from __future__ import annotations

from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.core.errors import DomainError
from app.modules.uploads.schemas import UploadInitRequest
from app.modules.uploads.service import resolve_audio_extension


def test_upload_init_request_accepts_new_song_and_reupload_shapes() -> None:
    new_song = UploadInitRequest(
        title="  Aurora  ",
        file_name="aurora.flac",
        content_type="audio/flac",
        size_bytes=1024,
    )
    assert new_song.title == "Aurora"
    assert new_song.song_id is None

    reupload = UploadInitRequest(
        song_id=uuid4(),
        file_name="aurora-v2.mp3",
        content_type="audio/mpeg",
        size_bytes=2048,
    )
    assert reupload.title is None
    assert reupload.song_id is not None


@pytest.mark.parametrize(
    "payload",
    [
        {"file_name": "a.mp3", "content_type": "audio/mpeg", "size_bytes": 10},  # missing title
        {"title": "   ", "file_name": "a.mp3", "content_type": "audio/mpeg", "size_bytes": 10},
        {"title": "Song", "file_name": "   ", "content_type": "audio/mpeg", "size_bytes": 10},
        {"title": "Song", "file_name": "a\x00.mp3", "content_type": "audio/mpeg", "size_bytes": 10},
        {"title": "Song", "file_name": "a.mp3", "content_type": "   ", "size_bytes": 10},
        {"title": "Song", "file_name": "a.mp3", "content_type": "audio/mpeg", "size_bytes": 0},
        {"title": "Song", "file_name": "a.mp3", "content_type": "audio/mpeg", "size_bytes": -5},
        {
            "title": "Song",
            "file_name": "a.mp3",
            "content_type": "audio/mpeg",
            "size_bytes": 10,
            "status": "READY",
        },
    ],
)
def test_upload_init_request_rejects_invalid_inputs(payload: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        UploadInitRequest.model_validate(payload)


@pytest.mark.parametrize(
    ("raw_type", "expected_mime", "expected_ext"),
    [
        ("audio/mpeg", "audio/mpeg", "mp3"),
        ("audio/mp3", "audio/mp3", "mp3"),
        ("audio/mp4", "audio/mp4", "m4a"),
        ("audio/aac", "audio/aac", "aac"),
        ("audio/x-m4a", "audio/x-m4a", "m4a"),
        ("audio/flac", "audio/flac", "flac"),
        ("audio/x-flac", "audio/x-flac", "flac"),
        ("audio/wav", "audio/wav", "wav"),
        ("audio/x-wav", "audio/x-wav", "wav"),
        ("  AUDIO/OGG; codecs=opus ", "audio/ogg", "ogg"),
        ("application/ogg", "application/ogg", "ogg"),
        ("audio/opus", "audio/opus", "opus"),
    ],
)
def test_resolve_audio_extension_maps_supported_types(
    raw_type: str, expected_mime: str, expected_ext: str
) -> None:
    assert resolve_audio_extension(raw_type) == (expected_mime, expected_ext)


@pytest.mark.parametrize(
    "bad_type",
    ["video/mp4", "text/plain", "application/octet-stream", "audio/midi", "image/png"],
)
def test_resolve_audio_extension_rejects_unsupported_types(bad_type: str) -> None:
    with pytest.raises(DomainError) as exc_info:
        resolve_audio_extension(bad_type)
    assert exc_info.value.status_code == 400
    assert exc_info.value.code == "unsupported_type"
