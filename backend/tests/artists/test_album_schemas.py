"""Album request and response schema tests."""

from __future__ import annotations

from datetime import date

import pytest
from pydantic import ValidationError

from app.db.enums import AlbumType
from app.modules.artists.schemas import AlbumCreate, AlbumUpdate


def test_album_create_strips_title_and_defaults_type() -> None:
    album = AlbumCreate.model_validate({"title": "  Blue Hour  "})
    assert album.title == "Blue Hour"
    assert album.album_type is AlbumType.ALBUM
    assert album.release_date is None


def test_album_create_accepts_metadata_and_null_date() -> None:
    album = AlbumCreate.model_validate(
        {
            "title": "Blue Hour",
            "album_type": "ep",
            "release_date": "2025-04-12",
            "cover_key": "covers/blue-hour.jpg",
        }
    )
    assert album.album_type is AlbumType.EP
    assert album.release_date == date(2025, 4, 12)


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"title": "  "},
        {"title": "x" * 301},
        {"title": "Valid", "album_type": "mixtape"},
        {"title": "Valid", "release_date": "not-a-date"},
        {"title": "Valid", "cover_key": "../private.jpg"},
        {"title": "Valid", "artist_id": "00000000-0000-0000-0000-000000000000"},
    ],
)
def test_album_create_rejects_invalid_or_untrusted_fields(payload: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        AlbumCreate.model_validate(payload)


def test_album_update_allows_clearable_fields_but_not_null_title_or_type() -> None:
    update = AlbumUpdate.model_validate({"release_date": None, "cover_key": None})
    assert update.model_fields_set == {"release_date", "cover_key"}
    for payload in ({"title": None}, {"album_type": None}, {"artist_id": "forbidden"}):
        with pytest.raises(ValidationError):
            AlbumUpdate.model_validate(payload)
