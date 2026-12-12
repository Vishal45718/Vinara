from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.modules.analytics.models import PlaybackEvent
from app.modules.analytics.partitions import ensure_playback_events_partition
from app.modules.analytics.schemas import PlaybackEventsRequest
from app.modules.analytics.service import AnalyticsService, clamp_occurred_at
from app.modules.analytics.sink import InMemoryEventSink
from app.modules.auth.tokens import create_access_token
from tests.support.factories import make_user


def _event_payload(**overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "client_event_id": str(uuid.uuid4()),
        "song_id": str(uuid.uuid4()),
        "version": 1,
        "event_type": "complete",
        "position_ms": 120_000,
        "played_ms": 118_500,
        "bitrate_kbps": 128,
        "session_id": str(uuid.uuid4()),
        "occurred_at": datetime.now(UTC).isoformat(),
    }
    base.update(overrides)
    return base


def test_clamp_occurred_at_bounds() -> None:
    now = datetime(2026, 12, 12, 12, 0, 0, tzinfo=UTC)
    too_old = now - timedelta(days=45)
    too_future = now + timedelta(minutes=30)
    in_range = now - timedelta(minutes=2)

    assert clamp_occurred_at(too_old, now) == now - timedelta(days=30)
    assert clamp_occurred_at(too_future, now) == now + timedelta(minutes=5)
    assert clamp_occurred_at(in_range, now) == in_range


def test_service_rejects_invalid_items_without_failing_batch() -> None:
    sink = InMemoryEventSink()
    service = AnalyticsService(sink)
    user_id = uuid.uuid4()
    valid_id = uuid.uuid4()

    payload = PlaybackEventsRequest(
        events=[
            _event_payload(client_event_id=str(valid_id)),
            _event_payload(played_ms=-5),
            {"bad": "shape"},
        ]
    )
    res = service.ingest_events(user_id=user_id, payload=payload, user_agent="SonaraTest/1.0")

    assert res.accepted == 1
    assert res.duplicates == 0
    assert len(res.rejected) == 2
    assert [r.index for r in res.rejected] == [1, 2]
    assert len(sink.events) == 1
    assert sink.events[0].client_event_id == valid_id
    assert sink.events[0].user_agent_hash is not None


@pytest.mark.db
def test_post_playback_events_requires_auth(client: TestClient) -> None:
    res = client.post("/api/v1/playback/events", json={"events": [_event_payload()]})
    assert res.status_code == 401


@pytest.mark.db
def test_post_playback_events_rejects_over_50_items(
    db_client: TestClient,
    db_session: Session,
) -> None:
    user = make_user(db_session)
    db_session.commit()
    token = create_access_token(user, get_settings().jwt_secret_key)

    events = [_event_payload() for _ in range(51)]
    res = db_client.post(
        "/api/v1/playback/events",
        json={"events": events},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert res.status_code == 422


@pytest.mark.db
def test_post_playback_events_persists_and_deduplicates(
    db_client: TestClient,
    db_session: Session,
) -> None:
    user = make_user(db_session)
    db_session.commit()
    token = create_access_token(user, get_settings().jwt_secret_key)
    headers = {"Authorization": f"Bearer {token}"}

    cid = str(uuid.uuid4())
    payload = {
        "events": [
            _event_payload(client_event_id=cid),
            _event_payload(client_event_id=cid),
            _event_payload(played_ms=-10),
        ]
    }
    first = db_client.post("/api/v1/playback/events", json=payload, headers=headers)
    assert first.status_code == 202
    assert first.json()["accepted"] == 1
    assert first.json()["duplicates"] == 1
    assert len(first.json()["rejected"]) == 1

    # Retry with the same client_event_id -> reported as duplicate, not inserted.
    retry = db_client.post(
        "/api/v1/playback/events",
        json={"events": [_event_payload(client_event_id=cid)]},
        headers=headers,
    )
    assert retry.status_code == 202
    assert retry.json() == {"accepted": 0, "duplicates": 1, "rejected": []}

    rows = db_session.scalars(select(PlaybackEvent).where(PlaybackEvent.user_id == user.id)).all()
    assert len(rows) == 1
    assert str(rows[0].client_event_id) == cid


@pytest.mark.db
def test_ensure_playback_events_partition_is_idempotent(db_session: Session) -> None:
    name1 = ensure_playback_events_partition(db_session, 2027, 1)
    name2 = ensure_playback_events_partition(db_session, 2027, 1)
    assert name1 == "playback_events_2027_01"
    assert name2 == "playback_events_2027_01"
