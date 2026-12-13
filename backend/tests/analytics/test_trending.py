from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from redis import Redis
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.enums import SongArtistRole, SongStatus, UserRole
from app.modules.analytics.models import SongPlayDaily
from app.modules.analytics.trending import get_trending_songs
from app.modules.catalogue.models import SongArtist
from tests.support.factories import make_artist, make_song, make_user


@pytest.mark.db
def test_trending_empty_data_falls_back_to_newest_ready_releases(db_session: Session) -> None:
    user = make_user(db_session, role=UserRole.ARTIST)
    artist = make_artist(db_session, owner_user_id=user.id)
    now = datetime.now(UTC)

    older = make_song(
        db_session,
        uploader=user,
        title="Older Release",
        status=SongStatus.READY,
        created_at=now - timedelta(days=2),
    )
    newer = make_song(
        db_session,
        uploader=user,
        title="Newer Release",
        status=SongStatus.READY,
        created_at=now - timedelta(hours=1),
    )
    draft = make_song(
        db_session,
        uploader=user,
        title="Draft Release",
        status=SongStatus.UPLOADING,
        created_at=now,
    )
    db_session.flush()
    db_session.add_all(
        [
            SongArtist(song_id=older.id, artist_id=artist.id, role=SongArtistRole.PRIMARY),
            SongArtist(song_id=newer.id, artist_id=artist.id, role=SongArtistRole.PRIMARY),
            SongArtist(song_id=draft.id, artist_id=artist.id, role=SongArtistRole.PRIMARY),
        ]
    )
    db_session.commit()

    res = get_trending_songs(db_session, window="7d", limit=10, redis_client=None)
    assert [s.title for s in res.songs] == ["Newer Release", "Older Release"]
    assert all(s.valid_plays == 0 for s in res.songs)


@pytest.mark.db
@pytest.mark.redis
def test_trending_ranking_windows_and_redis_cache_hit(
    db_client: TestClient,
    db_session: Session,
) -> None:
    redis_client = Redis.from_url(get_settings().redis_url, decode_responses=True)
    for key in redis_client.scan_iter("sonara:trending:*"):
        redis_client.delete(key)

    user = make_user(db_session, role=UserRole.ARTIST)
    artist = make_artist(db_session, owner_user_id=user.id)
    top_song = make_song(db_session, uploader=user, title="Top Hit", status=SongStatus.READY)
    second_song = make_song(db_session, uploader=user, title="Second Hit", status=SongStatus.READY)
    deleted_song = make_song(
        db_session,
        uploader=user,
        title="Deleted Hit",
        status=SongStatus.READY,
        deleted_at=datetime.now(UTC),
    )
    db_session.flush()
    db_session.add_all(
        [
            SongArtist(song_id=top_song.id, artist_id=artist.id, role=SongArtistRole.PRIMARY),
            SongArtist(song_id=second_song.id, artist_id=artist.id, role=SongArtistRole.PRIMARY),
            SongArtist(song_id=deleted_song.id, artist_id=artist.id, role=SongArtistRole.PRIMARY),
        ]
    )

    today = datetime.now(UTC).date()
    db_session.add_all(
        [
            SongPlayDaily(song_id=top_song.id, day=today, valid_plays=100, unique_listeners=50),
            SongPlayDaily(song_id=second_song.id, day=today, valid_plays=25, unique_listeners=10),
            SongPlayDaily(song_id=deleted_song.id, day=today, valid_plays=999, unique_listeners=99),
        ]
    )
    db_session.commit()

    # First call populates Redis cache
    res1 = db_client.get("/api/v1/trending?window=1d&limit=10")
    assert res1.status_code == 200
    assert [s["title"] for s in res1.json()["songs"]] == ["Top Hit", "Second Hit"]
    assert res1.json()["songs"][0]["valid_plays"] == 100

    # Verify Redis key exists with TTL <= 300s
    ttl = redis_client.ttl("sonara:trending:1d:10")
    assert 0 < ttl <= 300

    # Mutate DB directly; second call should still return cached result
    db_session.query(SongPlayDaily).filter(SongPlayDaily.song_id == second_song.id).update(
        {"valid_plays": 500}
    )
    db_session.commit()
    res2 = db_client.get("/api/v1/trending?window=1d&limit=10")
    assert res2.status_code == 200
    assert [s["title"] for s in res2.json()["songs"]] == ["Top Hit", "Second Hit"]

    # Invalid window -> 422
    assert db_client.get("/api/v1/trending?window=99d").status_code == 422
    redis_client.close()
