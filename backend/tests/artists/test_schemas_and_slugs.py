"""Unit tests for artist schemas and deterministic slug generation."""

from __future__ import annotations

import re

import pytest
from pydantic import ValidationError

from app.modules.artists.schemas import ArtistCreate, ArtistUpdate
from app.modules.artists.service import (
    SLUG_MAX_LENGTH,
    next_available_slug,
    slugify_artist_name,
)

SLUG_PATTERN = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Nova", "nova"),
        ("  The   Weeknd!!  ", "the-weeknd"),
        ("AC/DC", "ac-dc"),
        ("Björk", "bjork"),
        ("Café Tacvba", "cafe-tacvba"),
        ("Deadmau5", "deadmau5"),
        ("東京", "artist"),
        ("---", "artist"),
    ],
)
def test_slugify_artist_name(name: str, expected: str) -> None:
    slug = slugify_artist_name(name)
    assert slug == expected
    assert SLUG_PATTERN.match(slug)


def test_slugify_respects_max_length_without_trailing_hyphen() -> None:
    name = " ".join(["alpha"] * 30)
    slug = slugify_artist_name(name)
    assert len(slug) <= SLUG_MAX_LENGTH
    assert SLUG_PATTERN.match(slug)


def test_next_available_slug_resolves_collisions_deterministically() -> None:
    assert next_available_slug("aurora", set()) == "aurora"
    assert next_available_slug("aurora", {"aurora"}) == "aurora-2"
    assert next_available_slug("aurora", {"aurora", "aurora-2"}) == "aurora-3"
    assert next_available_slug("aurora", {"aurora", "aurora-3"}) == "aurora-2"


def test_next_available_slug_keeps_long_base_within_limit() -> None:
    long_base = "a-" * 50
    long_base = long_base.strip("-")  # 99 chars
    candidate = next_available_slug(long_base, {long_base})
    assert len(candidate) <= SLUG_MAX_LENGTH
    assert candidate.endswith("-2")
    assert SLUG_PATTERN.match(candidate)


def test_artist_create_strips_and_validates() -> None:
    data = ArtistCreate(
        name="  Aurora Lane  ",
        bio="  Dream pop  ",
        avatar_key="  images/artists/123/avatar.jpg  ",
    )
    assert data.name == "Aurora Lane"
    assert data.bio == "Dream pop"
    assert data.avatar_key == "images/artists/123/avatar.jpg"


@pytest.mark.parametrize(
    "payload",
    [
        {"name": "   "},
        {"name": "x" * 201},
        {"name": "Valid", "bio": "x" * 2001},
        {"name": "Valid", "is_verified": True},
        {"name": "Valid", "slug": "custom-slug"},
        {"name": "Valid", "owner_user_id": "00000000-0000-0000-0000-000000000000"},
        {"name": "Valid", "avatar_key": ""},
        {"name": "Valid", "avatar_key": "/etc/passwd"},
        {"name": "Valid", "avatar_key": "images/../secret.jpg"},
        {"name": "Valid", "avatar_key": "images\\avatar.jpg"},
        {"name": "Valid", "avatar_key": "images/my avatar.jpg"},
    ],
)
def test_artist_create_rejects_invalid_inputs(payload: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        ArtistCreate.model_validate(payload)


def test_artist_update_rejects_null_name_and_unknown_fields() -> None:
    with pytest.raises(ValidationError):
        ArtistUpdate.model_validate({"name": None})
    with pytest.raises(ValidationError):
        ArtistUpdate.model_validate({"is_verified": True})

    clearing = ArtistUpdate.model_validate({"bio": None, "avatar_key": None})
    assert clearing.model_fields_set == {"bio", "avatar_key"}
    assert clearing.bio is None
    assert clearing.avatar_key is None
