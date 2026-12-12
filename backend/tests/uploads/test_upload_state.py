"""Unit tests for the table-driven upload state machine and UploadCompleteRequest schema."""

from __future__ import annotations

from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.core.errors import ConflictError
from app.db.enums import SongAssetStatus, SongStatus
from app.modules.uploads.schemas import UploadCompleteRequest
from app.modules.uploads.state import (
    ALLOWED_ASSET_TRANSITIONS,
    ALLOWED_SONG_TRANSITIONS,
    AssetTransition,
    SongTransition,
    next_asset_status,
    next_song_status,
)


def test_every_allowed_song_transition_matches_table() -> None:
    assert (
        next_song_status(SongStatus.UPLOADING, SongTransition.UPLOAD_COMPLETE)
        is SongStatus.PROCESSING
    )
    assert next_song_status(SongStatus.READY, SongTransition.UPLOAD_COMPLETE) is SongStatus.READY
    assert (
        next_song_status(SongStatus.PROCESSING, SongTransition.PROCESSING_SUCCEEDED)
        is SongStatus.READY
    )
    assert (
        next_song_status(SongStatus.READY, SongTransition.PROCESSING_SUCCEEDED) is SongStatus.READY
    )
    assert (
        next_song_status(SongStatus.PROCESSING, SongTransition.PROCESSING_FAILED)
        is SongStatus.FAILED
    )
    assert next_song_status(SongStatus.READY, SongTransition.PROCESSING_FAILED) is SongStatus.READY
    assert next_song_status(SongStatus.FAILED, SongTransition.RETRY) is SongStatus.PROCESSING


def test_every_disallowed_song_transition_raises_409_conflict() -> None:
    for status in SongStatus:
        for trigger in SongTransition:
            if (status, trigger) in ALLOWED_SONG_TRANSITIONS:
                continue
            with pytest.raises(ConflictError) as exc_info:
                next_song_status(status, trigger)
            assert exc_info.value.status_code == 409
            assert exc_info.value.code == "invalid_state_transition"


def test_every_allowed_and_disallowed_asset_transition() -> None:
    assert (
        next_asset_status(SongAssetStatus.PENDING_UPLOAD, AssetTransition.UPLOAD_COMPLETE)
        is SongAssetStatus.UPLOADED
    )
    assert (
        next_asset_status(SongAssetStatus.UPLOADED, AssetTransition.VALIDATE)
        is SongAssetStatus.VALIDATED
    )
    assert (
        next_asset_status(SongAssetStatus.UPLOADED, AssetTransition.REJECT)
        is SongAssetStatus.REJECTED
    )
    assert (
        next_asset_status(SongAssetStatus.UPLOADED, AssetTransition.RETRY)
        is SongAssetStatus.UPLOADED
    )
    assert (
        next_asset_status(SongAssetStatus.REJECTED, AssetTransition.RETRY)
        is SongAssetStatus.UPLOADED
    )

    for status in SongAssetStatus:
        for trigger in AssetTransition:
            if (status, trigger) in ALLOWED_ASSET_TRANSITIONS:
                continue
            with pytest.raises(ConflictError) as exc_info:
                next_asset_status(status, trigger)
            assert exc_info.value.status_code == 409
            assert exc_info.value.code == "invalid_state_transition"


def test_upload_complete_request_validates_and_normalizes_sha256() -> None:
    asset_id = uuid4()
    valid = UploadCompleteRequest(asset_id=asset_id, sha256="A" * 64)
    assert valid.sha256 == "a" * 64

    no_hash = UploadCompleteRequest(asset_id=asset_id)
    assert no_hash.sha256 is None

    for bad_payload in (
        {"asset_id": str(asset_id), "sha256": "abc"},
        {"asset_id": str(asset_id), "sha256": "g" * 64},
        {"asset_id": str(asset_id), "extra": 1},
        {},
    ):
        with pytest.raises(ValidationError):
            UploadCompleteRequest.model_validate(bad_payload)
