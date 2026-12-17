"""PostgreSQL-backed playlist CRUD, pagination, ownership, and visibility tests."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.auth.tokens import create_access_token
from app.modules.playlists.models import Playlist, PlaylistSong
from app.modules.users.models import User
from tests.support.factories import make_song, make_user

PLAYLISTS = "/api/v1/playlists"


def auth_headers(client: TestClient, user: User) -> dict[str, str]:
    token = create_access_token(user, client.app.state.settings.jwt_secret_key)
    return {"Authorization": f"Bearer {token}"}


def assert_error(response: Any, status_code: int, code: str) -> None:
    assert response.status_code == status_code
    body = response.json()
    assert set(body) == {"error"}
    assert set(body["error"]) == {"code", "message", "request_id", "details"}
    assert body["error"]["code"] == code


def create_playlist(client: TestClient, headers: dict[str, str], **data: Any) -> dict[str, Any]:
    response = client.post(PLAYLISTS, headers=headers, json={"name": "Mix", **data})
    assert response.status_code == 201
    return response.json()


def test_playlist_crud_and_delete_cascades_playlist_songs(
    db_client: TestClient, db_session: Session
) -> None:
    owner = make_user(db_session)
    headers = auth_headers(db_client, owner)
    created = create_playlist(db_client, headers, description="Original", visibility="public")
    playlist_id = UUID(created["id"])
    assert created["name"] == "Mix"
    assert created["visibility"] == "public"

    song = make_song(db_session, owner)
    db_session.add(
        PlaylistSong(playlist_id=playlist_id, song_id=song.id, position=0, added_by=owner.id)
    )
    db_session.flush()
    detail = db_client.get(f"{PLAYLISTS}/{playlist_id}")
    assert detail.status_code == 200
    assert [item["song_id"] for item in detail.json()["songs"]] == [str(song.id)]
    assert detail.json()["songs"][0]["position"] == 0

    replaced = db_client.put(
        f"{PLAYLISTS}/{playlist_id}",
        headers=headers,
        json={"name": "New title", "description": None, "visibility": "private"},
    )
    assert replaced.status_code == 200
    assert replaced.json()["name"] == "New title"
    assert replaced.json()["description"] is None
    assert replaced.json()["visibility"] == "private"

    response = db_client.delete(f"{PLAYLISTS}/{playlist_id}", headers=headers)
    assert response.status_code == 204
    assert db_session.scalars(select(Playlist).where(Playlist.id == playlist_id)).first() is None
    assert (
        db_session.scalars(
            select(PlaylistSong).where(PlaylistSong.playlist_id == playlist_id)
        ).first()
        is None
    )


def test_owner_listing_is_private_and_cursor_paginated(
    db_client: TestClient, db_session: Session
) -> None:
    owner = make_user(db_session)
    another = make_user(db_session)
    owner_headers = auth_headers(db_client, owner)
    another_headers = auth_headers(db_client, another)
    first = create_playlist(db_client, owner_headers, name="One")
    second = create_playlist(db_client, owner_headers, name="Two")
    create_playlist(db_client, another_headers, name="Other")

    page = db_client.get(f"{PLAYLISTS}?limit=1", headers=owner_headers)
    assert page.status_code == 200
    assert len(page.json()["items"]) == 1
    assert page.json()["next_cursor"]
    next_page = db_client.get(
        f"{PLAYLISTS}?limit=1&cursor={page.json()['next_cursor']}", headers=owner_headers
    )
    assert next_page.status_code == 200
    ids = {page.json()["items"][0]["id"], next_page.json()["items"][0]["id"]}
    assert ids == {first["id"], second["id"]}
    assert db_client.get(PLAYLISTS).status_code == 401


def test_private_playlists_are_hidden_and_visible_ones_are_read_only_to_others(
    db_client: TestClient, db_session: Session
) -> None:
    owner = make_user(db_session)
    stranger = make_user(db_session)
    owner_headers = auth_headers(db_client, owner)
    stranger_headers = auth_headers(db_client, stranger)
    private_playlist = create_playlist(db_client, owner_headers)
    private_id = private_playlist["id"]

    assert db_client.get(f"{PLAYLISTS}/{private_id}", headers=owner_headers).status_code == 200
    assert_error(db_client.get(f"{PLAYLISTS}/{private_id}"), 404, "playlist_not_found")
    assert_error(
        db_client.put(
            f"{PLAYLISTS}/{private_id}",
            headers=stranger_headers,
            json={"name": "Stolen", "description": None, "visibility": "public"},
        ),
        404,
        "playlist_not_found",
    )

    public = create_playlist(db_client, owner_headers, visibility="public")
    public_id = public["id"]
    assert db_client.get(f"{PLAYLISTS}/{public_id}").status_code == 200
    assert db_client.get(f"{PLAYLISTS}/{public_id}", headers=stranger_headers).status_code == 200
    assert_error(
        db_client.put(
            f"{PLAYLISTS}/{public_id}",
            headers=stranger_headers,
            json={"name": "Stolen", "description": None, "visibility": "private"},
        ),
        403,
        "forbidden",
    )
    assert_error(
        db_client.delete(f"{PLAYLISTS}/{public_id}", headers=stranger_headers),
        403,
        "forbidden",
    )

    unlisted = create_playlist(db_client, owner_headers, visibility="unlisted")
    assert db_client.get(f"{PLAYLISTS}/{unlisted['id']}").status_code == 200


def test_playlist_auth_not_found_and_validation_errors_use_envelope(
    db_client: TestClient, db_session: Session
) -> None:
    owner = make_user(db_session)
    headers = auth_headers(db_client, owner)
    assert_error(db_client.post(PLAYLISTS, json={"name": "Missing auth"}), 401, "invalid_token")
    assert_error(
        db_client.get(f"{PLAYLISTS}/00000000-0000-0000-0000-000000000000"),
        404,
        "playlist_not_found",
    )

    invalid = db_client.post(PLAYLISTS, headers=headers, json={"name": "  "})
    assert_error(invalid, 422, "validation_error")
    error = invalid.json()["error"]
    assert error["details"]
    assert all("input" not in item for item in error["details"])

    invalid_cursor = db_client.get(f"{PLAYLISTS}?cursor=not-a-cursor", headers=headers)
    assert_error(invalid_cursor, 400, "invalid_cursor")
    invalid_limit = db_client.get(f"{PLAYLISTS}?limit=101", headers=headers)
    assert_error(invalid_limit, 422, "validation_error")
