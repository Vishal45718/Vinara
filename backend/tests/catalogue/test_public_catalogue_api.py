"""PostgreSQL-backed tests for public catalogue read APIs (T09)."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.orm import Session

from app.db.enums import SongArtistRole, SongStatus, UserRole
from app.modules.artists.models import Artist
from app.modules.users.models import User
from tests.support.factories import credit, make_album, make_artist, make_song, make_user

REGISTER = "/api/v1/auth/register"
ARTISTS_ME = "/api/v1/artists/me"
SONGS = "/api/v1/songs"
ARTISTS = "/api/v1/artists"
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


# ---------------------------------------------------------------- GET /songs/{song_id}
def test_public_get_ready_song_returns_credits_and_album_and_hides_status(
    db_client: TestClient, db_session: Session
) -> None:
    _, owner_user_id, primary_artist_id = register_artist(
        db_client, "read-owner@example.test", "Nova"
    )
    owner = db_session.get(User, owner_user_id)
    primary = db_session.get(Artist, primary_artist_id)
    assert owner is not None and primary is not None
    featured = make_artist(db_session, name="Echo")
    album = make_album(db_session, primary, title="Skyline")
    song = make_song(
        db_session,
        owner,
        album_id=album.id,
        title="Aurora",
        track_number=3,
        duration_ms=201000,
        explicit=True,
        genre="electronic",
        language="en",
        release_date=date(2026, 1, 15),
        status=SongStatus.READY,
        play_count=12840,
    )
    credit(db_session, song, primary, SongArtistRole.PRIMARY, 0)
    credit(db_session, song, featured, SongArtistRole.FEATURED, 1)

    response = db_client.get(f"{SONGS}/{song.id}")
    assert response.status_code == 200
    body = response.json()
    assert body == {
        "id": str(song.id),
        "title": "Aurora",
        "duration_ms": 201000,
        "explicit": True,
        "genre": "electronic",
        "language": "en",
        "release_date": "2026-01-15",
        "artists": [
            {"id": str(primary.id), "name": "Nova", "role": "primary"},
            {"id": str(featured.id), "name": "Echo", "role": "featured"},
        ],
        "album": {
            "id": str(album.id),
            "title": "Skyline",
            "cover_url": None,
            "track_number": 3,
        },
        "liked": False,
        "play_count": 12840,
    }
    assert "status" not in body
    assert "status_reason" not in body
    assert "uploader_user_id" not in body


def test_public_get_single_song_returns_null_album(
    db_client: TestClient, db_session: Session
) -> None:
    owner = make_user(db_session)
    primary = make_artist(db_session, owner, name="Solo")
    song = make_song(db_session, owner, title="Single", status=SongStatus.READY)
    credit(db_session, song, primary, SongArtistRole.PRIMARY)

    response = db_client.get(f"{SONGS}/{song.id}")
    assert response.status_code == 200
    assert response.json()["album"] is None


@pytest.mark.parametrize(
    "non_ready_status",
    [SongStatus.UPLOADING, SongStatus.PROCESSING, SongStatus.FAILED],
)
def test_non_ready_song_is_404_for_public_and_non_owners_but_visible_to_owner_and_admin(
    db_client: TestClient, db_session: Session, non_ready_status: SongStatus
) -> None:
    owner_headers, owner_user_id, owner_artist_id = register_artist(
        db_client, "nonready-owner@example.test", "Owner"
    )
    listener_headers, _ = register_user(db_client, "nonready-listener@example.test", "Listener")
    featured_headers, _, featured_artist_id = register_artist(
        db_client, "nonready-feat@example.test", "Featured"
    )
    admin_headers, admin_user_id = register_user(db_client, "nonready-admin@example.test", "Admin")

    owner = db_session.get(User, owner_user_id)
    owner_artist = db_session.get(Artist, owner_artist_id)
    featured_artist = db_session.get(Artist, featured_artist_id)
    admin = db_session.get(User, admin_user_id)
    assert owner and owner_artist and featured_artist and admin
    admin.role = UserRole.ADMIN
    db_session.flush()

    song = make_song(
        db_session,
        owner,
        title="Work in Progress",
        status=non_ready_status,
        status_reason="Transcoding" if non_ready_status is SongStatus.FAILED else None,
    )
    credit(db_session, song, owner_artist, SongArtistRole.PRIMARY, 0)
    credit(db_session, song, featured_artist, SongArtistRole.FEATURED, 1)

    # Public, listener, and even featured artist cannot see non-READY song.
    assert_error(db_client.get(f"{SONGS}/{song.id}"), 404, "song_not_found")
    assert_error(
        db_client.get(f"{SONGS}/{song.id}", headers=listener_headers), 404, "song_not_found"
    )
    assert_error(
        db_client.get(f"{SONGS}/{song.id}", headers=featured_headers), 404, "song_not_found"
    )

    # Owner and admin can see it, including `status` and `status_reason`.
    owner_resp = db_client.get(f"{SONGS}/{song.id}", headers=owner_headers)
    assert owner_resp.status_code == 200
    assert owner_resp.json()["status"] == non_ready_status.value
    assert owner_resp.json()["status_reason"] == song.status_reason

    admin_resp = db_client.get(f"{SONGS}/{song.id}", headers=admin_headers)
    assert admin_resp.status_code == 200
    assert admin_resp.json()["status"] == non_ready_status.value


def test_soft_deleted_ready_song_returns_404_even_for_owner_and_admin(
    db_client: TestClient, db_session: Session
) -> None:
    owner_headers, owner_user_id, owner_artist_id = register_artist(
        db_client, "del-owner@example.test", "Del Owner"
    )
    admin_headers, admin_user_id = register_user(db_client, "del-admin@example.test", "Admin")
    owner = db_session.get(User, owner_user_id)
    owner_artist = db_session.get(Artist, owner_artist_id)
    admin = db_session.get(User, admin_user_id)
    assert owner and owner_artist and admin
    admin.role = UserRole.ADMIN
    song = make_song(
        db_session,
        owner,
        status=SongStatus.READY,
        deleted_at=datetime.now(UTC),
    )
    credit(db_session, song, owner_artist, SongArtistRole.PRIMARY)

    assert_error(db_client.get(f"{SONGS}/{song.id}"), 404, "song_not_found")
    assert_error(db_client.get(f"{SONGS}/{song.id}", headers=owner_headers), 404, "song_not_found")
    assert_error(db_client.get(f"{SONGS}/{song.id}", headers=admin_headers), 404, "song_not_found")


def test_get_song_rejects_invalid_bearer_token_and_missing_song(db_client: TestClient) -> None:
    assert_error(
        db_client.get(f"{SONGS}/{uuid4()}", headers={"Authorization": "Bearer bad-token"}),
        401,
        "invalid_token",
    )
    assert_error(db_client.get(f"{SONGS}/{uuid4()}"), 404, "song_not_found")


# ---------------------------------------------------------------- GET /artists/{artist_id}/songs
def test_artist_songs_filters_non_ready_and_soft_deleted_and_includes_featured(
    db_client: TestClient, db_session: Session
) -> None:
    owner = make_user(db_session)
    artist = make_artist(db_session, owner, name="Main Artist")
    other_owner = make_user(db_session)
    other_artist = make_artist(db_session, other_owner, name="Collaborator")

    base_ts = datetime(2026, 1, 1, tzinfo=UTC)
    ready_primary = make_song(
        db_session,
        owner,
        title="Ready Primary",
        status=SongStatus.READY,
        created_at=base_ts + timedelta(minutes=1),
    )
    credit(db_session, ready_primary, artist, SongArtistRole.PRIMARY)

    ready_featured = make_song(
        db_session,
        other_owner,
        title="Ready Featured",
        status=SongStatus.READY,
        created_at=base_ts + timedelta(minutes=2),
    )
    credit(db_session, ready_featured, other_artist, SongArtistRole.PRIMARY, 0)
    credit(db_session, ready_featured, artist, SongArtistRole.FEATURED, 1)

    uploading = make_song(db_session, owner, title="Draft", status=SongStatus.UPLOADING)
    credit(db_session, uploading, artist, SongArtistRole.PRIMARY)

    deleted = make_song(
        db_session,
        owner,
        title="Deleted Ready",
        status=SongStatus.READY,
        deleted_at=datetime.now(UTC),
    )
    credit(db_session, deleted, artist, SongArtistRole.PRIMARY)

    response = db_client.get(f"{ARTISTS}/{artist.id}/songs")
    assert response.status_code == 200
    body = response.json()
    assert body["next_cursor"] is None
    assert [item["title"] for item in body["items"]] == ["Ready Featured", "Ready Primary"]
    assert all("status" not in item for item in body["items"])


def test_artist_songs_pagination_handles_timestamp_ties_and_is_stable_under_inserts(
    db_client: TestClient, db_session: Session
) -> None:
    owner = make_user(db_session)
    artist = make_artist(db_session, owner, name="Prolific")
    tied_ts = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)

    created_ids: list[UUID] = []
    for idx in range(5):
        song = make_song(
            db_session,
            owner,
            title=f"Track {idx}",
            status=SongStatus.READY,
            created_at=tied_ts,
        )
        credit(db_session, song, artist, SongArtistRole.PRIMARY)
        created_ids.append(song.id)

    page1 = db_client.get(f"{ARTISTS}/{artist.id}/songs?limit=2")
    assert page1.status_code == 200
    p1_body = page1.json()
    assert len(p1_body["items"]) == 2
    assert p1_body["next_cursor"] is not None

    # Insert a brand new READY song AFTER page 1 was fetched (newer created_at).
    inserted = make_song(
        db_session,
        owner,
        title="Newly Published",
        status=SongStatus.READY,
        created_at=tied_ts + timedelta(minutes=5),
    )
    credit(db_session, inserted, artist, SongArtistRole.PRIMARY)

    page2 = db_client.get(f"{ARTISTS}/{artist.id}/songs?limit=2&cursor={p1_body['next_cursor']}")
    assert page2.status_code == 200
    p2_body = page2.json()
    assert len(p2_body["items"]) == 2
    assert p2_body["next_cursor"] is not None

    page3 = db_client.get(f"{ARTISTS}/{artist.id}/songs?limit=2&cursor={p2_body['next_cursor']}")
    assert page3.status_code == 200
    p3_body = page3.json()
    assert len(p3_body["items"]) == 1
    assert p3_body["next_cursor"] is None

    collected_ids = [
        UUID(item["id"]) for page in (p1_body, p2_body, p3_body) for item in page["items"]
    ]
    assert len(collected_ids) == 5
    assert set(collected_ids) == set(created_ids)
    assert inserted.id not in collected_ids


def test_artist_songs_error_and_validation_cases(
    db_client: TestClient, db_session: Session
) -> None:
    assert_error(db_client.get(f"{ARTISTS}/{uuid4()}/songs"), 404, "artist_not_found")
    artist = make_artist(db_session)
    assert_error(
        db_client.get(f"{ARTISTS}/{artist.id}/songs?cursor=corrupt"),
        400,
        "invalid_cursor",
    )
    assert db_client.get(f"{ARTISTS}/{artist.id}/songs?limit=0").status_code == 422
    assert db_client.get(f"{ARTISTS}/{artist.id}/songs?limit=101").status_code == 422


# ---------------------------------------------------------------- GET /albums/{album_id}
def test_public_album_orders_ready_tracks_and_filters_non_ready_and_deleted(
    db_client: TestClient, db_session: Session
) -> None:
    owner = make_user(db_session)
    artist = make_artist(db_session, owner, name="Album Artist")
    guest = make_artist(db_session, name="Guest")
    album = make_album(db_session, artist, title="Double LP")

    # Insert out of order across discs, plus untracked, non-ready, and soft-deleted songs.
    d2_t1 = make_song(
        db_session,
        owner,
        album_id=album.id,
        title="Disc 2 Track 1",
        disc_number=2,
        track_number=1,
        status=SongStatus.READY,
    )
    d1_t2 = make_song(
        db_session,
        owner,
        album_id=album.id,
        title="Disc 1 Track 2",
        disc_number=1,
        track_number=2,
        status=SongStatus.READY,
    )
    d1_t1 = make_song(
        db_session,
        owner,
        album_id=album.id,
        title="Disc 1 Track 1",
        disc_number=1,
        track_number=1,
        status=SongStatus.READY,
        duration_ms=180000,
    )
    d1_untracked = make_song(
        db_session,
        owner,
        album_id=album.id,
        title="Disc 1 Bonus",
        disc_number=1,
        track_number=None,
        status=SongStatus.READY,
    )
    non_ready = make_song(
        db_session,
        owner,
        album_id=album.id,
        title="Still Processing",
        disc_number=1,
        track_number=3,
        status=SongStatus.PROCESSING,
    )
    deleted = make_song(
        db_session,
        owner,
        album_id=album.id,
        title="Removed Track",
        disc_number=1,
        track_number=4,
        status=SongStatus.READY,
        deleted_at=datetime.now(UTC),
    )
    for track in (d2_t1, d1_t2, d1_t1, d1_untracked, non_ready, deleted):
        credit(db_session, track, artist, SongArtistRole.PRIMARY, 0)
    credit(db_session, d1_t1, guest, SongArtistRole.FEATURED, 1)

    response = db_client.get(f"{ALBUMS}/{album.id}")
    assert response.status_code == 200
    body = response.json()
    assert body["id"] == str(album.id)
    assert [song["title"] for song in body["songs"]] == [
        "Disc 1 Track 1",
        "Disc 1 Track 2",
        "Disc 1 Bonus",
        "Disc 2 Track 1",
    ]
    first = body["songs"][0]
    assert first == {
        "id": str(d1_t1.id),
        "title": "Disc 1 Track 1",
        "track_number": 1,
        "disc_number": 1,
        "duration_ms": 180000,
        "explicit": False,
        "artists": [
            {"id": str(artist.id), "name": "Album Artist", "role": "primary"},
            {"id": str(guest.id), "name": "Guest", "role": "featured"},
        ],
        "liked": False,
        "play_count": 0,
    }


# ---------------------------------------------------------------- N+1 query bound checks
def test_public_catalogue_reads_have_bounded_query_count(
    db_client: TestClient, db_session: Session
) -> None:
    owner = make_user(db_session)
    primary = make_artist(db_session, owner, name="Query Bound")
    album = make_album(db_session, primary, title="Many Tracks")

    for idx in range(1, 13):
        guest = make_artist(db_session, name=f"Guest {idx}")
        song = make_song(
            db_session,
            owner,
            album_id=album.id,
            title=f"Song {idx}",
            track_number=idx,
            status=SongStatus.READY,
        )
        credit(db_session, song, primary, SongArtistRole.PRIMARY, 0)
        credit(db_session, song, guest, SongArtistRole.FEATURED, 1)

    with count_queries(db_session) as artist_queries:
        artist_resp = db_client.get(f"{ARTISTS}/{primary.id}/songs?limit=12")
    assert artist_resp.status_code == 200
    assert len(artist_resp.json()["items"]) == 12
    assert len(artist_queries) <= 5

    with count_queries(db_session) as album_queries:
        album_resp = db_client.get(f"{ALBUMS}/{album.id}")
    assert album_resp.status_code == 200
    assert len(album_resp.json()["songs"]) == 12
    assert len(album_queries) <= 4
