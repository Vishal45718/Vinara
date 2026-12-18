"""Unit and DB-backed API tests for liked songs (T28)."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.enums import SongStatus, UserRole
from app.modules.playlists.library_schemas import LikedSongsPage
from app.modules.playlists.library_service import LibraryService
from tests.support.factories import credit, make_artist, make_song, make_user


def _register_and_login(
    client: TestClient,
    *,
    email: str,
    password: str = "Str0ngPass!123",  # noqa: S107
) -> dict[str, str]:
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "display_name": "Listener"},
    )
    assert reg.status_code == 201, reg.text
    token = reg.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_library_service_get_liked_song_ids_empty_short_circuits() -> None:
    svc = LibraryService(db=None)  # type: ignore[arg-type]
    assert svc.get_liked_song_ids(None, [uuid.uuid4()]) == set()
    assert svc.get_liked_song_ids(uuid.uuid4(), []) == set()
    page = LikedSongsPage(items=[], next_cursor=None)
    assert page.items == []


@pytest.mark.db
def test_like_unlike_and_list_liked_songs(db_client: TestClient, db_session: Session) -> None:
    client = db_client
    db = db_session
    artist_user = make_user(db, email="artist-likes@example.com", role=UserRole.ARTIST)
    artist = make_artist(db, owner=artist_user, name="Like Artist")
    song_a = make_song(db, uploader=artist_user, title="Song A", status=SongStatus.READY)
    song_b = make_song(db, uploader=artist_user, title="Song B", status=SongStatus.READY)
    draft_song = make_song(
        db, uploader=artist_user, title="Draft Song", status=SongStatus.UPLOADING
    )
    credit(db, song_a, artist)
    credit(db, song_b, artist)
    credit(db, draft_song, artist)
    db.commit()

    # Unauthenticated requests return 401.
    assert client.post(f"/api/v1/songs/{song_a.id}/like").status_code == 401
    assert client.delete(f"/api/v1/songs/{song_a.id}/like").status_code == 401
    assert client.get("/api/v1/users/me/liked-songs").status_code == 401

    headers = _register_and_login(client, email="fan-likes@example.com")

    # Non-READY or missing song returns 404.
    r_draft = client.post(f"/api/v1/songs/{draft_song.id}/like", headers=headers)
    assert r_draft.status_code == 404
    r_missing = client.post(f"/api/v1/songs/{uuid.uuid4()}/like", headers=headers)
    assert r_missing.status_code == 404

    # Like song_a twice (idempotent 204), then like song_b.
    assert client.post(f"/api/v1/songs/{song_a.id}/like", headers=headers).status_code == 204
    assert client.post(f"/api/v1/songs/{song_a.id}/like", headers=headers).status_code == 204
    assert client.post(f"/api/v1/songs/{song_b.id}/like", headers=headers).status_code == 204

    # List with limit=1 and cursor pagination.
    page1 = client.get("/api/v1/users/me/liked-songs?limit=1", headers=headers)
    assert page1.status_code == 200
    body1: dict[str, Any] = page1.json()
    assert len(body1["items"]) == 1
    assert body1["next_cursor"] is not None

    page2 = client.get(
        f"/api/v1/users/me/liked-songs?limit=1&cursor={body1['next_cursor']}",
        headers=headers,
    )
    assert page2.status_code == 200
    body2: dict[str, Any] = page2.json()
    assert len(body2["items"]) == 1
    assert body2["next_cursor"] is None
    returned_ids = {body1["items"][0]["song_id"], body2["items"][0]["song_id"]}
    assert returned_ids == {str(song_a.id), str(song_b.id)}

    # Unlike song_a twice (idempotent 204).
    assert client.delete(f"/api/v1/songs/{song_a.id}/like", headers=headers).status_code == 204
    assert client.delete(f"/api/v1/songs/{song_a.id}/like", headers=headers).status_code == 204

    after = client.get("/api/v1/users/me/liked-songs", headers=headers)
    assert after.status_code == 200
    assert [item["song_id"] for item in after.json()["items"]] == [str(song_b.id)]
