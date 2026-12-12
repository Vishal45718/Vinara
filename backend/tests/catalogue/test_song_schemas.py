"""Unit tests for song metadata schemas."""

from __future__ import annotations

from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.db.enums import SongArtistRole
from app.modules.catalogue.schemas import SongCreate, SongUpdate

_DUPLICATE_ARTIST_ID = "00000000-0000-0000-0000-000000000007"


def test_song_create_normalizes_fields_and_requires_one_primary_credit() -> None:
    primary_id = uuid4()
    featured_id = uuid4()
    song = SongCreate.model_validate(
        {
            "title": "  Aurora  ",
            "track_number": 1,
            "artists": [
                {"artist_id": str(primary_id), "role": "primary"},
                {"artist_id": str(featured_id), "role": "featured", "position": 1},
            ],
        }
    )
    assert song.title == "Aurora"
    assert song.disc_number == 1
    assert song.artists[0].role is SongArtistRole.PRIMARY
    assert song.artists[1].position == 1


def test_song_create_allows_service_default_primary_credit() -> None:
    song = SongCreate.model_validate({"title": "Upload draft"})
    assert song.artists == []


@pytest.mark.parametrize(
    "payload",
    [
        {
            "title": "No primary",
            "artists": [{"artist_id": str(uuid4()), "role": "featured"}],
        },
        {
            "title": "Two primaries",
            "artists": [
                {"artist_id": str(uuid4()), "role": "primary"},
                {"artist_id": str(uuid4()), "role": "primary"},
            ],
        },
        {
            "title": "Duplicate artist",
            "artists": [
                {"artist_id": _DUPLICATE_ARTIST_ID, "role": "primary"},
                {"artist_id": _DUPLICATE_ARTIST_ID, "role": "featured"},
            ],
        },
        {
            "title": "Bad track",
            "track_number": 0,
            "artists": [{"artist_id": str(uuid4()), "role": "primary"}],
        },
        {
            "title": "Bad disc",
            "disc_number": 0,
            "artists": [{"artist_id": str(uuid4()), "role": "primary"}],
        },
        {
            "title": "Large track",
            "track_number": 32768,
            "artists": [{"artist_id": str(uuid4()), "role": "primary"}],
        },
        {"title": "Bad role", "artists": [{"artist_id": str(uuid4()), "role": "guest"}]},
        {
            "title": "Unknown input",
            "artists": [{"artist_id": str(uuid4()), "role": "primary"}],
            "status": "READY",
        },
    ],
)
def test_song_create_rejects_invalid_credits_or_track_metadata(
    payload: dict[str, object],
) -> None:
    with pytest.raises(ValidationError):
        SongCreate.model_validate(payload)


def test_song_update_rejects_null_required_fields_and_bad_credit_replacement() -> None:
    for payload in (
        {"title": None},
        {"disc_number": None},
        {"explicit": None},
        {"artists": None},
        {"artists": []},
    ):
        with pytest.raises(ValidationError):
            SongUpdate.model_validate(payload)

    update = SongUpdate.model_validate(
        {"album_id": None, "track_number": None, "release_date": None}
    )
    assert update.model_fields_set == {"album_id", "track_number", "release_date"}
