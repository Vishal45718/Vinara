"""Unit tests for playlist request validation."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.db.enums import PlaylistVisibility
from app.modules.playlists.schemas import PlaylistCreate, PlaylistReplace


def test_playlist_create_trims_name_and_defaults_to_private() -> None:
    playlist = PlaylistCreate(name="  Road trip  ")

    assert playlist.name == "Road trip"
    assert playlist.description is None
    assert playlist.visibility is PlaylistVisibility.PRIVATE


@pytest.mark.parametrize("name", ["", "   ", "x" * 101])
def test_playlist_name_must_be_nonblank_and_at_most_100_chars(name: str) -> None:
    with pytest.raises(ValidationError):
        PlaylistCreate(name=name)


def test_playlist_create_rejects_unknown_fields_and_invalid_visibility() -> None:
    with pytest.raises(ValidationError):
        PlaylistCreate(name="Mix", owner_user_id="attacker")
    with pytest.raises(ValidationError):
        PlaylistCreate(name="Mix", visibility="friends")  # type: ignore[arg-type]


def test_playlist_put_requires_full_replacement_fields() -> None:
    with pytest.raises(ValidationError):
        PlaylistReplace(name="Mix", visibility=PlaylistVisibility.PUBLIC)  # type: ignore[call-arg]
