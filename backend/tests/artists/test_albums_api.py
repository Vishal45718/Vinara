"""Album API behavior against PostgreSQL."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.users.models import User
from tests.support.factories import make_song

REGISTER = "/api/v1/auth/register"
ARTISTS_ME = "/api/v1/artists/me"
ALBUMS = "/api/v1/albums"
PASSWORD = "tangerine-orbit-47"


def register_and_create_artist(
    client: TestClient, email: str, name: str
) -> tuple[dict[str, str], dict[str, Any]]:
    response = client.post(
        REGISTER,
        json={"email": email, "password": PASSWORD, "display_name": name},
    )
    assert response.status_code == 201
    headers = {"Authorization": f"Bearer {response.json()['access_token']}"}
    artist = client.post(ARTISTS_ME, headers=headers, json={"name": name})
    assert artist.status_code == 201
    return headers, artist.json()


def assert_error(response: Any, code: str) -> None:
    assert response.status_code >= 400
    assert response.json()["error"]["code"] == code


def test_album_create_get_update_and_delete(db_client: TestClient) -> None:
    headers, artist = register_and_create_artist(db_client, "album-owner@example.test", "Nova")
    created = db_client.post(
        ALBUMS,
        headers=headers,
        json={"title": "Blue Hour", "album_type": "ep", "cover_key": "covers/blue.jpg"},
    )
    assert created.status_code == 201
    album = created.json()
    assert album["artist_id"] == artist["id"]
    assert album["title"] == "Blue Hour"
    assert album["album_type"] == "ep"
    assert album["release_date"] is None

    public = db_client.get(f"{ALBUMS}/{album['id']}")
    assert public.status_code == 200
    assert public.json()["id"] == album["id"]
    assert public.json()["cover_url"] is None
    assert public.json()["songs"] == []
    assert "cover_key" not in public.json()

    updated = db_client.patch(
        f"{ALBUMS}/{album['id']}",
        headers=headers,
        json={"title": "Blue Hour Deluxe", "release_date": "2025-04-12", "cover_key": None},
    )
    assert updated.status_code == 200
    assert updated.json()["title"] == "Blue Hour Deluxe"
    assert updated.json()["release_date"] == "2025-04-12"
    assert updated.json()["cover_key"] is None

    deleted = db_client.delete(f"{ALBUMS}/{album['id']}", headers=headers)
    assert deleted.status_code == 204
    assert db_client.get(f"{ALBUMS}/{album['id']}").status_code == 404


def test_duplicate_album_title_and_release_date_returns_conflict(db_client: TestClient) -> None:
    headers, _ = register_and_create_artist(db_client, "duplicate@example.test", "Duplicate")
    payloads = [
        {"title": "Same Name", "release_date": "2024-01-01"},
        {"title": "Same Name", "release_date": "2024-01-01"},
        {"title": "Undated"},
        {"title": "Undated", "release_date": None},
    ]
    assert db_client.post(ALBUMS, headers=headers, json=payloads[0]).status_code == 201
    assert_error(db_client.post(ALBUMS, headers=headers, json=payloads[1]), "album_conflict")
    assert db_client.post(ALBUMS, headers=headers, json=payloads[2]).status_code == 201
    assert_error(db_client.post(ALBUMS, headers=headers, json=payloads[3]), "album_conflict")
    different_date = db_client.post(
        ALBUMS,
        headers=headers,
        json={"title": "Same Name", "release_date": "2024-02-01"},
    )
    assert different_date.status_code == 201


def test_duplicate_album_update_returns_conflict_and_keeps_session_usable(
    db_client: TestClient,
) -> None:
    headers, _ = register_and_create_artist(db_client, "update-duplicate@example.test", "Update")
    first = db_client.post(ALBUMS, headers=headers, json={"title": "First"}).json()
    second = db_client.post(ALBUMS, headers=headers, json={"title": "Second"}).json()
    conflict = db_client.patch(f"{ALBUMS}/{second['id']}", headers=headers, json={"title": "First"})
    assert_error(conflict, "album_conflict")
    still_there = db_client.get(f"{ALBUMS}/{second['id']}")
    assert still_there.status_code == 200
    assert still_there.json()["title"] == "Second"
    assert db_client.get(f"{ALBUMS}/{first['id']}").status_code == 200


def test_album_mutations_require_authentication_and_artist_role(db_client: TestClient) -> None:
    unauthenticated = db_client.post(ALBUMS, json={"title": "Private"})
    assert_error(unauthenticated, "invalid_token")
    listener = db_client.post(
        REGISTER,
        json={"email": "listener-album@example.test", "password": PASSWORD, "display_name": "L"},
    )
    headers = {"Authorization": f"Bearer {listener.json()['access_token']}"}
    assert_error(db_client.post(ALBUMS, headers=headers, json={"title": "Private"}), "forbidden")


def test_only_album_owner_can_update_or_delete(db_client: TestClient) -> None:
    owner, _ = register_and_create_artist(db_client, "album-a@example.test", "Artist A")
    other, _ = register_and_create_artist(db_client, "album-b@example.test", "Artist B")
    album = db_client.post(ALBUMS, headers=owner, json={"title": "Owned"}).json()
    assert_error(
        db_client.patch(f"{ALBUMS}/{album['id']}", headers=other, json={"title": "Stolen"}),
        "forbidden",
    )
    assert_error(db_client.delete(f"{ALBUMS}/{album['id']}", headers=other), "forbidden")
    assert db_client.get(f"{ALBUMS}/{album['id']}").json()["title"] == "Owned"


def test_album_with_songs_cannot_be_deleted(db_client: TestClient, db_session: Session) -> None:
    headers, _ = register_and_create_artist(db_client, "nonempty@example.test", "Nonempty")
    album_body = db_client.post(ALBUMS, headers=headers, json={"title": "Has Track"}).json()
    album_id = UUID(album_body["id"])
    owner = db_session.scalars(select(User).where(User.email == "nonempty@example.test")).one()
    make_song(db_session, owner, album_id=album_id, title="Track")

    response = db_client.delete(f"{ALBUMS}/{album_id}", headers=headers)
    assert_error(response, "album_not_empty")
    assert db_client.get(f"{ALBUMS}/{album_id}").status_code == 200


def test_missing_album_returns_json_error_envelope(db_client: TestClient) -> None:
    response = db_client.get(f"{ALBUMS}/00000000-0000-0000-0000-000000000000")
    assert_error(response, "album_not_found")
    error = response.json()["error"]
    assert set(error) == {"code", "message", "request_id", "details"}


def test_invalid_album_payload_is_rejected(db_client: TestClient) -> None:
    headers, _ = register_and_create_artist(db_client, "invalid-album@example.test", "Invalid")
    for payload in ({}, {"title": "  "}, {"title": "x" * 301}, {"title": "No", "slug": "x"}):
        assert db_client.post(ALBUMS, headers=headers, json=payload).status_code == 422
