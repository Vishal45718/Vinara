"""PostgreSQL-backed playlist CRUD, pagination, ownership, and visibility tests."""

from __future__ import annotations

from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.enums import SongStatus
from app.modules.artists.models import Artist
from app.modules.auth.tokens import create_access_token
from app.modules.catalogue.models import Song
from app.modules.playlists.models import Playlist, PlaylistSong
from app.modules.playlists.repository import PlaylistRepository
from app.modules.users.models import User
from tests.support.factories import credit, make_artist, make_song, make_user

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


def ready_song(session: Session, owner: User, title: str, artist: Artist | None = None) -> Song:
    artist = artist or make_artist(session, owner=owner)
    song = make_song(session, owner, title=title, status=SongStatus.READY)
    credit(session, song, artist)
    return song


def playlist_song_ids(client: TestClient, playlist_id: UUID) -> list[str]:
    response = client.get(f"{PLAYLISTS}/{playlist_id}")
    assert response.status_code == 200
    songs = response.json()["songs"]
    assert [song["position"] for song in songs] == list(range(len(songs)))
    return [song["song_id"] for song in songs]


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


def test_playlist_song_add_remove_and_move_keep_dense_positions(
    db_client: TestClient, db_session: Session
) -> None:
    owner = make_user(db_session)
    headers = auth_headers(db_client, owner)
    playlist_id = UUID(create_playlist(db_client, headers, visibility="public")["id"])
    artist = make_artist(db_session, owner=owner)
    songs = [ready_song(db_session, owner, f"Track {number}", artist) for number in range(4)]

    # Inserts at the end and in the middle shift later songs without gaps.
    for song, position, expected, response_position in [
        (songs[0], None, [0], 0),
        (songs[2], 0, [0, 1], 0),
        (songs[1], 1, [0, 1, 2], 1),
        (songs[3], 3, [0, 1, 2, 3], 3),
    ]:
        response = db_client.post(
            f"{PLAYLISTS}/{playlist_id}/songs",
            headers=headers,
            json={"song_id": str(song.id), "position": position},
        )
        assert response.status_code == 201
        assert response.json()["position"] == response_position
        detail = db_client.get(f"{PLAYLISTS}/{playlist_id}").json()["songs"]
        assert [item["position"] for item in detail] == expected

    # Move both directions, including a no-op; then remove first, middle, and last entries.
    move = db_client.patch(
        f"{PLAYLISTS}/{playlist_id}/songs/{songs[0].id}",
        headers=headers,
        json={"position": 0},
    )
    assert move.status_code == 200
    assert playlist_song_ids(db_client, playlist_id) == [
        str(songs[0].id),
        str(songs[2].id),
        str(songs[1].id),
        str(songs[3].id),
    ]
    assert (
        db_client.patch(
            f"{PLAYLISTS}/{playlist_id}/songs/{songs[0].id}",
            headers=headers,
            json={"position": 3},
        ).status_code
        == 200
    )
    assert playlist_song_ids(db_client, playlist_id) == [
        str(songs[2].id),
        str(songs[1].id),
        str(songs[3].id),
        str(songs[0].id),
    ]
    move = db_client.patch(
        f"{PLAYLISTS}/{playlist_id}/songs/{songs[0].id}",
        headers=headers,
        json={"position": 3},
    )
    assert move.status_code == 200
    assert playlist_song_ids(db_client, playlist_id) == [
        str(songs[2].id),
        str(songs[1].id),
        str(songs[3].id),
        str(songs[0].id),
    ]
    move = db_client.patch(
        f"{PLAYLISTS}/{playlist_id}/songs/{songs[0].id}",
        headers=headers,
        json={"position": 1},
    )
    assert move.status_code == 200
    assert playlist_song_ids(db_client, playlist_id) == [
        str(songs[2].id),
        str(songs[0].id),
        str(songs[1].id),
        str(songs[3].id),
    ]

    for song_id in (songs[2].id, songs[1].id, songs[3].id, songs[0].id):
        response = db_client.delete(f"{PLAYLISTS}/{playlist_id}/songs/{song_id}", headers=headers)
        assert response.status_code == 204
        playlist_song_ids(db_client, playlist_id)

    assert playlist_song_ids(db_client, playlist_id) == []


def test_playlist_song_duplicate_invalid_position_and_missing_or_unready_song_errors(
    db_client: TestClient, db_session: Session
) -> None:
    owner = make_user(db_session)
    headers = auth_headers(db_client, owner)
    playlist_id = UUID(create_playlist(db_client, headers)["id"])
    artist = make_artist(db_session, owner=owner)
    ready = ready_song(db_session, owner, "Ready", artist)
    another_ready = ready_song(db_session, owner, "Another ready", artist)
    pending = make_song(db_session, owner, title="Still processing", status=SongStatus.PROCESSING)

    add = db_client.post(
        f"{PLAYLISTS}/{playlist_id}/songs",
        headers=headers,
        json={"song_id": str(ready.id)},
    )
    assert add.status_code == 201
    assert_error(
        db_client.post(
            f"{PLAYLISTS}/{playlist_id}/songs",
            headers=headers,
            json={"song_id": str(ready.id)},
        ),
        409,
        "already_in_playlist",
    )
    assert_error(
        db_client.post(
            f"{PLAYLISTS}/{playlist_id}/songs",
            headers=headers,
            json={"song_id": str(pending.id)},
        ),
        404,
        "song_not_found",
    )
    assert_error(
        db_client.post(
            f"{PLAYLISTS}/{playlist_id}/songs",
            headers=headers,
            json={"song_id": str(UUID(int=0))},
        ),
        404,
        "song_not_found",
    )
    assert_error(
        db_client.post(
            f"{PLAYLISTS}/{playlist_id}/songs",
            headers=headers,
            json={"song_id": str(another_ready.id), "position": 2},
        ),
        409,
        "invalid_position",
    )
    assert_error(
        db_client.post(
            f"{PLAYLISTS}/{playlist_id}/songs",
            headers=headers,
            json={"song_id": str(pending.id), "position": -1},
        ),
        422,
        "validation_error",
    )
    assert_error(
        db_client.patch(
            f"{PLAYLISTS}/{playlist_id}/songs/{ready.id}",
            headers=headers,
            json={"position": 1},
        ),
        409,
        "invalid_position",
    )
    assert_error(
        db_client.patch(
            f"{PLAYLISTS}/{playlist_id}/songs/{ready.id}",
            headers=headers,
            json={"position": -1},
        ),
        422,
        "validation_error",
    )
    assert_error(
        db_client.delete(f"{PLAYLISTS}/{playlist_id}/songs/{pending.id}", headers=headers),
        404,
        "playlist_song_not_found",
    )
    assert_error(
        db_client.patch(
            f"{PLAYLISTS}/{playlist_id}/songs/{pending.id}",
            headers=headers,
            json={"position": 0},
        ),
        404,
        "playlist_song_not_found",
    )


def test_playlist_song_mutations_require_owner_and_authentication(
    db_client: TestClient, db_session: Session
) -> None:
    owner = make_user(db_session)
    stranger = make_user(db_session)
    owner_headers = auth_headers(db_client, owner)
    stranger_headers = auth_headers(db_client, stranger)
    private_id = UUID(create_playlist(db_client, owner_headers)["id"])
    public_id = UUID(create_playlist(db_client, owner_headers, visibility="public")["id"])
    song = ready_song(db_session, owner, "Ready")
    add_url = f"{PLAYLISTS}/{private_id}/songs"

    assert_error(db_client.post(add_url, json={"song_id": str(song.id)}), 401, "invalid_token")
    assert_error(
        db_client.post(
            add_url,
            headers=stranger_headers,
            json={"song_id": str(song.id)},
        ),
        404,
        "playlist_not_found",
    )
    assert_error(
        db_client.post(
            f"{PLAYLISTS}/{public_id}/songs",
            headers=stranger_headers,
            json={"song_id": str(song.id)},
        ),
        403,
        "forbidden",
    )

    assert (
        db_client.post(
            f"{PLAYLISTS}/{public_id}/songs",
            headers=owner_headers,
            json={"song_id": str(song.id)},
        ).status_code
        == 201
    )
    assert_error(
        db_client.patch(
            f"{PLAYLISTS}/{public_id}/songs/{song.id}",
            headers=stranger_headers,
            json={"position": 0},
        ),
        403,
        "forbidden",
    )
    assert_error(
        db_client.delete(f"{PLAYLISTS}/{public_id}/songs/{song.id}", headers=stranger_headers),
        403,
        "forbidden",
    )


def test_playlist_song_count_is_capped_at_ten_thousand(
    db_client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = make_user(db_session)
    headers = auth_headers(db_client, owner)
    playlist_id = UUID(create_playlist(db_client, headers)["id"])
    monkeypatch.setattr(PlaylistRepository, "count_songs", lambda _self, _playlist_id: 10_000)

    assert_error(
        db_client.post(
            f"{PLAYLISTS}/{playlist_id}/songs",
            headers=headers,
            json={"song_id": str(UUID(int=10))},
        ),
        409,
        "playlist_full",
    )
