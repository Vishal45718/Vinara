"""Unit tests for pure object storage key builders and path-traversal guards."""

from __future__ import annotations

from uuid import UUID

import pytest

from app.platform.storage import (
    image_key,
    media_master_manifest_key,
    media_prefix,
    media_variant_object_key,
    media_variant_playlist_key,
    media_variant_prefix,
    original_upload_key,
    validate_bucket_name,
    validate_content_type,
    validate_storage_key,
)

SONG_ID = UUID("11111111-2222-3333-4444-555555555555")
ENTITY_ID = UUID("aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee")


def test_key_builders_generate_expected_immutable_paths() -> None:
    assert original_upload_key(SONG_ID, 1, ".FLAC") == f"originals/{SONG_ID}/v1/source.flac"
    assert media_prefix(SONG_ID, 2) == f"media/{SONG_ID}/v2/aac"
    assert media_master_manifest_key(SONG_ID, 2) == f"media/{SONG_ID}/v2/aac/master.m3u8"
    assert media_variant_prefix(SONG_ID, 2, 128) == f"media/{SONG_ID}/v2/aac/128k"
    assert media_variant_playlist_key(SONG_ID, 2, 128) == f"media/{SONG_ID}/v2/aac/128k/index.m3u8"
    assert (
        media_variant_object_key(SONG_ID, 2, 320, "seg_00000.m4s")
        == f"media/{SONG_ID}/v2/aac/320k/seg_00000.m4s"
    )
    assert (
        image_key("artists", ENTITY_ID, "0123456789ABCDEF", "JPG")
        == f"images/artists/{ENTITY_ID}/0123456789abcdef.jpg"
    )


@pytest.mark.parametrize(
    "bad_key",
    [
        "",
        "   ",
        "/originals/1/source.mp3",
        "originals/1/source.mp3/",
        "originals//source.mp3",
        "../secret.mp3",
        "originals/../secret.mp3",
        "originals/./source.mp3",
        "originals\\source.mp3",
        "originals/has space.mp3",
        "originals/bad\nline.mp3",
        "a" * 1025,
    ],
)
def test_validate_storage_key_rejects_traversal_and_malformed_paths(bad_key: str) -> None:
    with pytest.raises(ValueError):
        validate_storage_key(bad_key)


@pytest.mark.parametrize("bad_ext", ["", ".", "../mp3", "mp3/evil", "flac!", "toolongextension"])
def test_original_upload_key_rejects_invalid_extension(bad_ext: str) -> None:
    with pytest.raises(ValueError):
        original_upload_key(SONG_ID, 1, bad_ext)


def test_key_builders_reject_invalid_versions_bitrates_filenames_and_hashes() -> None:
    with pytest.raises(ValueError):
        original_upload_key(SONG_ID, 0, "mp3")
    with pytest.raises(ValueError):
        media_prefix(SONG_ID, -1)
    with pytest.raises(ValueError):
        media_variant_prefix(SONG_ID, 1, 0)
    for bad_name in ("../init.mp4", "sub/init.mp4", "..", ".", "a\\b", "seg 1.m4s"):
        with pytest.raises(ValueError):
            media_variant_object_key(SONG_ID, 1, 128, bad_name)
    with pytest.raises(ValueError):
        image_key("albums", ENTITY_ID, "not-hex-hash")


@pytest.mark.parametrize("bad_bucket", ["", "   ", "a/b", "a\\b", "has space", "x" * 64])
def test_validate_bucket_name_rejects_invalid(bad_bucket: str) -> None:
    with pytest.raises(ValueError):
        validate_bucket_name(bad_bucket)


@pytest.mark.parametrize("bad_type", ["", "   ", "audio/mpeg\r\nX-Injected: 1"])
def test_validate_content_type_rejects_blank_or_control_chars(bad_type: str) -> None:
    with pytest.raises(ValueError):
        validate_content_type(bad_type)
