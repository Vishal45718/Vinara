"""Song metadata mutation API tests against PostgreSQL."""

from __future__ import annotations

from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.db.enums import SongArtistRole, UserRole
from app.modules.catalogue.models import Song
from app.modules.catalogue.schemas import SongCreate, SongCreditInput
from app.modules.catalogue.service import CatalogueService
from app.modules.users.models import User
from tests.support.factories import make_artist

REGISTER = "/api/v1/auth/register"
ARTISTS_ME = "/api/v1/artists/me"
SONGS = "/api/v1/songs"
PASSWORD = "tangerine-orbit-47"


def register_user(client: TestClient, email: str, name: str) -> dict[str, str]:
    response = client.post(
        REGISTER,
        json={"email": email, "password": PASSWORD, "display_name": name},
    )
    assert response.status_code == 201
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def create_artist(client: TestClient, email: str, name: str) -> tuple[dict[str, str], UUID]:
    headers = register_user(client, email, name)
    response = client.post(ARTISTS_ME, headers=headers, json={"name": name})
    assert response.status_code == 201
    return headers, UUID(response.json()["id"])


def create_draft(
    db_session: Session,
    uploader: User,
    artist_id: UUID,
    *,
    title: str = "Draft",
    album_id: UUID | None = None,
    track_number: int | None = 1,
    disc_number: int = 1,
) -> Song:
    data = SongCreate(
        title=title,
        album_id=album_id,
        track_number=track_number,
        disc_number=disc_number,
        artists=[SongCreditInput(artist_id=artist_id, role=SongArtistRole.PRIMARY)],
    )
    return CatalogueService(db_session).create_draft(uploader.id, data)


def assert_error(response: Any, code: str) -> None:
    assert response.status_code >= 400
    body = response.json()
    assert set(body) == {"error"}
    assert body["error"]["code"] == code
    assert set(body["error"]) == {"code", "message", "request_id", "details"}


def test_artist_can_patch_song_metadata_and_credits(
    db_client: TestClient, db_session: Session
) -> None:
    headers, artist_id = create_artist(db_client, "song-owner@example.test", "Song Owner")
    owner = db_session.scalars(select(User).where(User.email == "song-owner@example.test")).one()
    featured = make_artist(db_session)
    song = create_draft(db_session, owner, artist_id, title="Initial", track_number=None)

    response = db_client.patch(
        f"{SONGS}/{song.id}",
        headers=headers,
        json={
            "title": "Updated",
            "track_number": 3,
            "disc_number": 2,
            "explicit": True,
            "genre": "  electronic  ",
            "artists": [
                {"artist_id": str(artist_id), "role": "primary"},
                {"artist_id": str(featured.id), "role": "featured", "position": 1},
            ],
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["title"] == "Updated"
    assert body["track_number"] == 3
    assert body["disc_number"] == 2
    assert body["explicit"] is True
    assert body["genre"] == "electronic"
    assert [(entry["artist_id"], entry["role"]) for entry in body["artists"]] == [
        (str(artist_id), "primary"),
        (str(featured.id), "featured"),
    ]


def test_non_owner_cannot_patch_or_soft_delete_song(
    db_client: TestClient, db_session: Session
) -> None:
    owner_headers, owner_artist_id = create_artist(
        db_client, "song-a@example.test", "Song Artist A"
    )
    other_headers, _ = create_artist(db_client, "song-b@example.test", "Song Artist B")
    owner = db_session.scalars(select(User).where(User.email == "song-a@example.test")).one()
    song = create_draft(db_session, owner, owner_artist_id)

    patch = db_client.patch(f"{SONGS}/{song.id}", headers=other_headers, json={"title": "Hijacked"})
    assert_error(patch, "forbidden")
    delete = db_client.delete(f"{SONGS}/{song.id}", headers=other_headers)
    assert_error(delete, "forbidden")
    assert (
        db_client.patch(
            f"{SONGS}/{song.id}", headers=owner_headers, json={"title": "Still owned"}
        ).status_code
        == 200
    )


def test_track_slot_conflict_is_409_and_song_is_unchanged(
    db_client: TestClient, db_session: Session
) -> None:
    headers, artist_id = create_artist(db_client, "track-owner@example.test", "Track Owner")
    owner = db_session.scalars(select(User).where(User.email == "track-owner@example.test")).one()
    album_response = db_client.post(
        "/api/v1/albums", headers=headers, json={"title": "Track Album"}
    )
    assert album_response.status_code == 201
    album_id = UUID(album_response.json()["id"])
    create_draft(db_session, owner, artist_id, album_id=album_id, track_number=1, title="One")
    second = create_draft(
        db_session, owner, artist_id, album_id=album_id, track_number=2, title="Two"
    )

    conflict = db_client.patch(f"{SONGS}/{second.id}", headers=headers, json={"track_number": 1})
    assert_error(conflict, "track_conflict")
    refreshed = db_session.get(Song, second.id)
    assert refreshed is not None
    assert refreshed.track_number == 2


def test_soft_delete_preserves_row_but_hides_it_from_service_reads(
    db_client: TestClient, db_session: Session
) -> None:
    headers, artist_id = create_artist(db_client, "delete-owner@example.test", "Delete Owner")
    owner = db_session.scalars(select(User).where(User.email == "delete-owner@example.test")).one()
    song = create_draft(db_session, owner, artist_id)

    response = db_client.delete(f"{SONGS}/{song.id}", headers=headers)
    assert response.status_code == 204
    stored = db_session.get(Song, song.id)
    assert stored is not None
    assert stored.deleted_at is not None
    with pytest.raises(NotFoundError) as missing:
        CatalogueService(db_session).get_song(song.id, owner.id, UserRole.ARTIST)
    assert missing.value.code == "song_not_found"


def test_auth_and_role_errors_use_domain_envelope(db_client: TestClient) -> None:
    song_id = "00000000-0000-0000-0000-000000000000"
    assert_error(db_client.patch(f"{SONGS}/{song_id}", json={"title": "No auth"}), "invalid_token")
    listener = register_user(db_client, "song-listener@example.test", "Listener")
    assert_error(
        db_client.patch(f"{SONGS}/{song_id}", headers=listener, json={"title": "No role"}),
        "forbidden",
    )
    assert_error(db_client.delete(f"{SONGS}/{song_id}", headers=listener), "forbidden")


def test_admin_can_soft_delete_as_takedown(db_client: TestClient, db_session: Session) -> None:
    headers, artist_id = create_artist(db_client, "admin-target@example.test", "Target")
    owner = db_session.scalars(select(User).where(User.email == "admin-target@example.test")).one()
    song = create_draft(db_session, owner, artist_id)
    admin_headers = register_user(db_client, "song-admin@example.test", "Admin")
    admin = db_session.scalars(select(User).where(User.email == "song-admin@example.test")).one()
    admin.role = UserRole.ADMIN
    db_session.flush()

    response = db_client.delete(f"{SONGS}/{song.id}", headers=admin_headers)
    assert response.status_code == 204
    stored = db_session.get(Song, song.id)
    assert stored is not None
    assert stored.deleted_at is not None
