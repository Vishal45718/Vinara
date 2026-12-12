from __future__ import annotations

import uuid
from datetime import UTC, date, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.enums import PlaybackEventType, SongArtistRole, SongStatus, UserRole
from app.modules.analytics.models import ArtistPlayDaily, PlaybackEvent, SongPlayDaily
from app.modules.analytics.rollups import run_daily_rollup
from app.modules.auth.tokens import create_access_token
from app.modules.catalogue.models import SongArtist
from tests.support.factories import make_artist, make_song, make_user


def _insert_event(
    session: Session,
    *,
    user_id: uuid.UUID,
    song_id: uuid.UUID,
    played_ms: int,
    received_at: datetime,
) -> None:
    session.add(
        PlaybackEvent(
            client_event_id=uuid.uuid4(),
            user_id=user_id,
            song_id=song_id,
            asset_version=1,
            event_type=PlaybackEventType.COMPLETE,
            position_ms=played_ms,
            played_ms=played_ms,
            bitrate_kbps=128,
            session_id=uuid.uuid4(),
            occurred_at=received_at,
            received_at=received_at,
        )
    )


@pytest.mark.db
def test_daily_rollup_aggregates_valid_plays_and_is_idempotent(db_session: Session) -> None:
    artist_user = make_user(db_session, role=UserRole.ARTIST)
    artist = make_artist(db_session, owner_user_id=artist_user.id)
    song = make_song(
        db_session, uploader=artist_user, title="Rollup Track", status=SongStatus.READY
    )
    db_session.flush()
    db_session.add(SongArtist(song_id=song.id, artist_id=artist.id, role=SongArtistRole.PRIMARY))

    listener1 = make_user(db_session)
    listener2 = make_user(db_session)
    db_session.flush()

    target_day = date(2026, 12, 12)
    ts = datetime(2026, 12, 12, 14, 0, 0, tzinfo=UTC)

    # 2 valid plays from listener1, 1 valid play from listener2, 1 short play (< 30s) ignored
    _insert_event(
        db_session, user_id=listener1.id, song_id=song.id, played_ms=45_000, received_at=ts
    )
    _insert_event(
        db_session, user_id=listener1.id, song_id=song.id, played_ms=30_000, received_at=ts
    )
    _insert_event(
        db_session, user_id=listener2.id, song_id=song.id, played_ms=60_000, received_at=ts
    )
    _insert_event(
        db_session, user_id=listener2.id, song_id=song.id, played_ms=29_999, received_at=ts
    )
    db_session.commit()

    summary1 = run_daily_rollup(db_session, target_day)
    db_session.commit()
    assert summary1.songs_updated == 1
    assert summary1.artists_updated == 1

    # Re-run must be idempotent
    summary2 = run_daily_rollup(db_session, target_day)
    db_session.commit()
    assert summary2.songs_updated == 1

    db_session.refresh(song)
    assert song.play_count == 3

    song_daily = db_session.get(SongPlayDaily, (song.id, target_day))
    assert song_daily is not None
    assert song_daily.valid_plays == 3
    assert song_daily.unique_listeners == 2

    artist_daily = db_session.get(ArtistPlayDaily, (artist.id, target_day))
    assert artist_daily is not None
    assert artist_daily.valid_plays == 3


@pytest.mark.db
def test_artist_analytics_endpoint_rbac_and_isolation(
    db_client: TestClient,
    db_session: Session,
) -> None:
    # Unauthenticated -> 401
    unauth = db_client.get("/api/v1/artists/me/analytics")
    assert unauth.status_code == 401

    # Listener -> 403
    listener = make_user(db_session, role=UserRole.LISTENER)
    db_session.commit()
    listener_token = create_access_token(listener, get_settings().jwt_secret_key)
    forbidden = db_client.get(
        "/api/v1/artists/me/analytics",
        headers={"Authorization": f"Bearer {listener_token}"},
    )
    assert forbidden.status_code == 403

    # Artist A & Artist B
    user_a = make_user(db_session, role=UserRole.ARTIST)
    artist_a = make_artist(db_session, owner_user_id=user_a.id)
    song_a = make_song(db_session, uploader=user_a, title="Song A", status=SongStatus.READY)
    user_b = make_user(db_session, role=UserRole.ARTIST)
    artist_b = make_artist(db_session, owner_user_id=user_b.id)
    song_b = make_song(db_session, uploader=user_b, title="Song B", status=SongStatus.READY)
    db_session.flush()
    db_session.add_all(
        [
            SongArtist(song_id=song_a.id, artist_id=artist_a.id, role=SongArtistRole.PRIMARY),
            SongArtist(song_id=song_b.id, artist_id=artist_b.id, role=SongArtistRole.PRIMARY),
        ]
    )

    day = date(2026, 12, 12)
    ts = datetime(2026, 12, 12, 10, 0, 0, tzinfo=UTC)
    _insert_event(
        db_session, user_id=listener.id, song_id=song_a.id, played_ms=40_000, received_at=ts
    )
    _insert_event(
        db_session, user_id=listener.id, song_id=song_b.id, played_ms=50_000, received_at=ts
    )
    db_session.commit()

    run_daily_rollup(db_session, day)
    db_session.commit()

    token_a = create_access_token(user_a, get_settings().jwt_secret_key)
    headers_a = {"Authorization": f"Bearer {token_a}"}

    bad_range = db_client.get(
        "/api/v1/artists/me/analytics?from=2026-12-13&to=2026-12-12",
        headers=headers_a,
    )
    assert bad_range.status_code == 400

    res = db_client.get(
        "/api/v1/artists/me/analytics?from=2026-12-12&to=2026-12-12",
        headers=headers_a,
    )
    assert res.status_code == 200
    body = res.json()
    assert body["artist_id"] == str(artist_a.id)
    assert body["total_valid_plays"] == 1
    assert len(body["daily"]) == 1
    assert body["daily"][0] == {"day": "2026-12-12", "valid_plays": 1}
    assert len(body["top_songs"]) == 1
    assert body["top_songs"][0]["song_id"] == str(song_a.id)
