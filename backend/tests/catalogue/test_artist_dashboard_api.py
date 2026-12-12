"""Tests for artist catalogue dashboard APIs (T10)."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.orm import Session

from app.db.enums import SongArtistRole, SongStatus, UserRole
from app.main import create_app
from app.modules.artists.models import Artist
from app.modules.users.models import User
from tests.support.factories import credit, make_album, make_artist, make_song

REGISTER = "/api/v1/auth/register"
ARTISTS_ME = "/api/v1/artists/me"
MY_SONGS = "/api/v1/artists/me/songs"
MY_ALBUMS = "/api/v1/artists/me/albums"
ALBUMS = "/api/v1/albums"
PASSWORD = "tangerine-orbit-47"


def register_user(client: TestClient, email: str, name: str) -> tuple[dict[str, str], UUID]:
    response = client.post(
        REGISTER,
        json={"email": email, "password": PASSWORD, "display_name": name},
    )
    assert response.status_code == 201
    data = response.json()
    return {"Authorization": f"Bearer {data['access_token']}"}, UUID(data["user"]["id"])


def register_artist(client: TestClient, email: str, name: str) -> tuple[dict[str, str], UUID, UUID]:
    headers, user_id = register_user(client, email, name)
    response = client.post(ARTISTS_ME, headers=headers, json={"name": name})
    assert response.status_code == 201
    return headers, user_id, UUID(response.json()["id"])


def assert_error(response: Any, status_code: int, code: str) -> None:
    assert response.status_code == status_code
    body = response.json()
    assert set(body) == {"error"}
    assert set(body["error"]) == {"code", "message", "request_id", "details"}
    assert body["error"]["code"] == code


@contextmanager
def count_queries(db_session: Session) -> Iterator[list[str]]:
    statements: list[str] = []
    engine = db_session.get_bind()

    def _listener(
        _conn: Any,
        _cursor: Any,
        statement: str,
        _parameters: Any,
        _context: Any,
        _executemany: bool,
    ) -> None:
        statements.append(statement)

    event.listen(engine, "before_cursor_execute", _listener)
    try:
        yield statements
    finally:
        event.remove(engine, "before_cursor_execute", _listener)


# ---------------------------------------------------------------- route ordering
def test_artist_me_routes_precede_dynamic_artist_id_routes() -> None:
    app = create_app()
    paths = [route.path for route in app.routes if isinstance(route, APIRoute)]
    assert paths.index("/api/v1/artists/me/albums") < paths.index("/api/v1/artists/{artist_id}")
    assert paths.index("/api/v1/artists/me/songs") < paths.index(
        "/api/v1/artists/{artist_id}/songs"
    )


# ---------------------------------------------------------------- auth & RBAC
def test_dashboard_endpoints_require_artist_or_admin_role(
    db_client: TestClient, db_session: Session
) -> None:
    assert_error(db_client.get(MY_SONGS), 401, "invalid_token")
    assert_error(db_client.get(MY_ALBUMS), 401, "invalid_token")

    listener_headers, _ = register_user(db_client, "dash-listener@example.test", "Listener")
    assert_error(db_client.get(MY_SONGS, headers=listener_headers), 403, "forbidden")
    assert_error(db_client.get(MY_ALBUMS, headers=listener_headers), 403, "forbidden")

    admin_headers, admin_id = register_user(db_client, "dash-admin@example.test", "Admin")
    admin = db_session.get(User, admin_id)
    assert admin is not None
    admin.role = UserRole.ADMIN
    db_session.flush()

    assert_error(db_client.get(MY_SONGS, headers=admin_headers), 404, "artist_not_found")
    assert_error(db_client.get(MY_ALBUMS, headers=admin_headers), 404, "artist_not_found")


# ---------------------------------------------------------------- GET /artists/me/songs
def test_my_songs_returns_all_own_statuses_excludes_deleted_and_other_artists(
    db_client: TestClient, db_session: Session
) -> None:
    headers_a, user_a_id, artist_a_id = register_artist(
        db_client, "dash-a@example.test", "Artist A"
    )
    _, user_b_id, artist_b_id = register_artist(db_client, "dash-b@example.test", "Artist B")
    user_a = db_session.get(User, user_a_id)
    artist_a = db_session.get(Artist, artist_a_id)
    user_b = db_session.get(User, user_b_id)
    artist_b = db_session.get(Artist, artist_b_id)
    assert user_a and artist_a and user_b and artist_b

    album_a = make_album(db_session, artist_a, title="A Album")
    album_b = make_album(db_session, artist_b, title="B Album")
    base_ts = datetime(2026, 2, 1, 10, 0, tzinfo=UTC)

    uploading = make_song(
        db_session,
        user_a,
        title="Upload 1",
        status=SongStatus.UPLOADING,
        created_at=base_ts + timedelta(minutes=1),
    )
    processing = make_song(
        db_session,
        user_a,
        album_id=album_a.id,
        track_number=1,
        disc_number=1,
        title="Processing 2",
        status=SongStatus.PROCESSING,
        created_at=base_ts + timedelta(minutes=2),
    )
    failed = make_song(
        db_session,
        user_a,
        album_id=album_a.id,
        track_number=2,
        disc_number=2,
        title="Failed 3",
        status=SongStatus.FAILED,
        status_reason="Unsupported codec",
        created_at=base_ts + timedelta(minutes=3),
    )
    ready = make_song(
        db_session,
        user_a,
        album_id=album_a.id,
        track_number=3,
        disc_number=1,
        title="Ready 4",
        status=SongStatus.READY,
        duration_ms=195000,
        created_at=base_ts + timedelta(minutes=4),
    )
    deleted = make_song(
        db_session,
        user_a,
        title="Deleted Song",
        status=SongStatus.READY,
        deleted_at=datetime.now(UTC),
        created_at=base_ts + timedelta(minutes=5),
    )
    for song in (uploading, processing, failed, ready, deleted):
        credit(db_session, song, artist_a, SongArtistRole.PRIMARY, 0)
    credit(db_session, ready, artist_b, SongArtistRole.FEATURED, 1)

    # Song owned by Artist B where Artist A is only featured must NOT leak to Artist A.
    b_song = make_song(
        db_session,
        user_b,
        album_id=album_b.id,
        title="B Song ft A",
        status=SongStatus.FAILED,
        status_reason="Private B failure",
        created_at=base_ts + timedelta(minutes=6),
    )
    credit(db_session, b_song, artist_b, SongArtistRole.PRIMARY, 0)
    credit(db_session, b_song, artist_a, SongArtistRole.FEATURED, 1)

    response = db_client.get(MY_SONGS, headers=headers_a)
    assert response.status_code == 200
    body = response.json()
    assert body["next_cursor"] is None
    assert [item["title"] for item in body["items"]] == [
        "Ready 4",
        "Failed 3",
        "Processing 2",
        "Upload 1",
    ]

    failed_item = body["items"][1]
    assert failed_item["status"] == "FAILED"
    assert failed_item["status_reason"] == "Unsupported codec"
    assert failed_item["track_number"] == 2
    assert failed_item["disc_number"] == 2
    assert failed_item["album"]["id"] == str(album_a.id)
    assert "created_at" in failed_item and "updated_at" in failed_item

    # Status and album_id filters.
    only_failed = db_client.get(f"{MY_SONGS}?status=FAILED", headers=headers_a)
    assert only_failed.status_code == 200
    assert [item["title"] for item in only_failed.json()["items"]] == ["Failed 3"]

    only_album_a = db_client.get(f"{MY_SONGS}?album_id={album_a.id}", headers=headers_a)
    assert [item["title"] for item in only_album_a.json()["items"]] == [
        "Ready 4",
        "Failed 3",
        "Processing 2",
    ]

    combined = db_client.get(f"{MY_SONGS}?status=READY&album_id={album_a.id}", headers=headers_a)
    assert [item["title"] for item in combined.json()["items"]] == ["Ready 4"]

    # Foreign album filter leaks nothing.
    foreign_album = db_client.get(f"{MY_SONGS}?album_id={album_b.id}", headers=headers_a)
    assert foreign_album.status_code == 200
    assert foreign_album.json() == {"items": [], "next_cursor": None}


def test_my_songs_pagination_stability_validation_and_query_count(
    db_client: TestClient, db_session: Session
) -> None:
    headers, user_id, artist_id = register_artist(db_client, "dash-page@example.test", "Pager")
    user = db_session.get(User, user_id)
    artist = db_session.get(Artist, artist_id)
    assert user and artist
    album = make_album(db_session, artist, title="LP")
    tied_ts = datetime(2026, 5, 1, 12, 0, tzinfo=UTC)

    created_ids: list[UUID] = []
    for idx in range(7):
        guest = make_artist(db_session, name=f"Guest {idx}")
        song = make_song(
            db_session,
            user,
            album_id=album.id,
            track_number=idx + 1,
            title=f"Track {idx}",
            status=SongStatus.UPLOADING if idx % 2 == 0 else SongStatus.READY,
            created_at=tied_ts,
        )
        credit(db_session, song, artist, SongArtistRole.PRIMARY, 0)
        credit(db_session, song, guest, SongArtistRole.FEATURED, 1)
        created_ids.append(song.id)

    with count_queries(db_session) as queries:
        page1 = db_client.get(f"{MY_SONGS}?limit=3", headers=headers)
    assert page1.status_code == 200
    p1 = page1.json()
    assert len(p1["items"]) == 3
    assert p1["next_cursor"] is not None
    assert len(queries) <= 5

    # Insert a newer song after page 1; remaining pages must not skip or duplicate.
    newer = make_song(
        db_session,
        user,
        title="Inserted Later",
        status=SongStatus.PROCESSING,
        created_at=tied_ts + timedelta(minutes=1),
    )
    credit(db_session, newer, artist, SongArtistRole.PRIMARY)

    page2 = db_client.get(f"{MY_SONGS}?limit=3&cursor={p1['next_cursor']}", headers=headers)
    assert page2.status_code == 200
    p2 = page2.json()
    assert len(p2["items"]) == 3
    assert p2["next_cursor"] is not None

    page3 = db_client.get(f"{MY_SONGS}?limit=3&cursor={p2['next_cursor']}", headers=headers)
    assert page3.status_code == 200
    p3 = page3.json()
    assert len(p3["items"]) == 1
    assert p3["next_cursor"] is None

    collected = [UUID(item["id"]) for page in (p1, p2, p3) for item in page["items"]]
    assert len(collected) == 7
    assert set(collected) == set(created_ids)
    assert newer.id not in collected

    assert_error(db_client.get(f"{MY_SONGS}?cursor=bad", headers=headers), 400, "invalid_cursor")
    assert db_client.get(f"{MY_SONGS}?status=INVALID", headers=headers).status_code == 422
    assert db_client.get(f"{MY_SONGS}?limit=0", headers=headers).status_code == 422
    assert db_client.get(f"{MY_SONGS}?limit=101", headers=headers).status_code == 422


# ---------------------------------------------------------------- GET /artists/me/albums
def test_my_albums_lists_only_own_albums_and_paginates(
    db_client: TestClient, db_session: Session
) -> None:
    headers_a, _, artist_a_id = register_artist(db_client, "alb-a@example.test", "Album Owner A")
    headers_b, _, _ = register_artist(db_client, "alb-b@example.test", "Album Owner B")

    assert (
        db_client.post(ALBUMS, headers=headers_b, json={"title": "Other Album"}).status_code == 201
    )
    created_ids: list[str] = []
    for idx in range(3):
        resp = db_client.post(
            ALBUMS,
            headers=headers_a,
            json={"title": f"Album {idx}", "cover_key": f"covers/a-{idx}.jpg"},
        )
        assert resp.status_code == 201
        created_ids.append(resp.json()["id"])

    page1 = db_client.get(f"{MY_ALBUMS}?limit=2", headers=headers_a)
    assert page1.status_code == 200
    p1 = page1.json()
    assert len(p1["items"]) == 2
    assert p1["next_cursor"] is not None
    assert all(item["artist_id"] == str(artist_a_id) for item in p1["items"])
    assert all("cover_key" in item for item in p1["items"])

    page2 = db_client.get(f"{MY_ALBUMS}?limit=2&cursor={p1['next_cursor']}", headers=headers_a)
    assert page2.status_code == 200
    p2 = page2.json()
    assert len(p2["items"]) == 1
    assert p2["next_cursor"] is None

    returned_ids = [item["id"] for page in (p1, p2) for item in page["items"]]
    assert set(returned_ids) == set(created_ids)
    assert_error(db_client.get(f"{MY_ALBUMS}?cursor=bad", headers=headers_a), 400, "invalid_cursor")
    assert db_client.get(f"{MY_ALBUMS}?limit=101", headers=headers_a).status_code == 422
