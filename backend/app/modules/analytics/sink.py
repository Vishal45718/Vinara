from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from sqlalchemy import select, tuple_
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.db.enums import PlaybackEventType
from app.modules.analytics.models import PlaybackEvent


@dataclass(frozen=True)
class NormalizedPlaybackEvent:
    client_event_id: uuid.UUID
    user_id: uuid.UUID
    song_id: uuid.UUID
    asset_version: int
    event_type: PlaybackEventType
    position_ms: int
    played_ms: int
    bitrate_kbps: int
    session_id: uuid.UUID
    occurred_at: datetime
    received_at: datetime
    user_agent_hash: str | None


@dataclass(frozen=True)
class SinkWriteResult:
    accepted: int
    duplicates: int


class EventSink(Protocol):
    """Abstraction over playback event persistence (PostgreSQL now, Kafka/ClickHouse later)."""

    def write_batch(self, events: list[NormalizedPlaybackEvent]) -> SinkWriteResult: ...


class PostgresEventSink:
    """Batch-inserts playback events into the partitioned PostgreSQL ``playback_events`` table."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def write_batch(self, events: list[NormalizedPlaybackEvent]) -> SinkWriteResult:
        if not events:
            return SinkWriteResult(accepted=0, duplicates=0)

        # Dedupe within the incoming batch first on (user_id, client_event_id).
        seen_keys: set[tuple[uuid.UUID, uuid.UUID]] = set()
        unique_events: list[NormalizedPlaybackEvent] = []
        in_batch_duplicates = 0
        for ev in events:
            key = (ev.user_id, ev.client_event_id)
            if key in seen_keys:
                in_batch_duplicates += 1
                continue
            seen_keys.add(key)
            unique_events.append(ev)

        # Check existing (user_id, client_event_id) across partitions for cross-month retries.
        existing_keys = set(
            self._session.execute(
                select(PlaybackEvent.user_id, PlaybackEvent.client_event_id).where(
                    tuple_(PlaybackEvent.user_id, PlaybackEvent.client_event_id).in_(
                        list(seen_keys)
                    )
                )
            ).all()
        )

        to_insert = [
            ev for ev in unique_events if (ev.user_id, ev.client_event_id) not in existing_keys
        ]
        db_duplicates = len(unique_events) - len(to_insert)

        if to_insert:
            rows = [
                {
                    "client_event_id": ev.client_event_id,
                    "user_id": ev.user_id,
                    "song_id": ev.song_id,
                    "asset_version": ev.asset_version,
                    "event_type": ev.event_type,
                    "position_ms": ev.position_ms,
                    "played_ms": ev.played_ms,
                    "bitrate_kbps": ev.bitrate_kbps,
                    "session_id": ev.session_id,
                    "occurred_at": ev.occurred_at,
                    "received_at": ev.received_at,
                    "user_agent_hash": ev.user_agent_hash,
                }
                for ev in to_insert
            ]
            stmt = (
                pg_insert(PlaybackEvent)
                .values(rows)
                .on_conflict_do_nothing(constraint="uq_playback_events_user_client_event")
                .returning(PlaybackEvent.id)
            )
            inserted = len(self._session.scalars(stmt).all())
            conflict_duplicates = len(to_insert) - inserted
            return SinkWriteResult(
                accepted=inserted,
                duplicates=in_batch_duplicates + db_duplicates + conflict_duplicates,
            )

        return SinkWriteResult(accepted=0, duplicates=in_batch_duplicates + db_duplicates)


class InMemoryEventSink:
    """In-memory ``EventSink`` for unit tests."""

    def __init__(self) -> None:
        self.events: list[NormalizedPlaybackEvent] = []
        self._keys: set[tuple[uuid.UUID, uuid.UUID]] = set()

    def write_batch(self, events: list[NormalizedPlaybackEvent]) -> SinkWriteResult:
        accepted = 0
        duplicates = 0
        for ev in events:
            key = (ev.user_id, ev.client_event_id)
            if key in self._keys:
                duplicates += 1
            else:
                self._keys.add(key)
                self.events.append(ev)
                accepted += 1
        return SinkWriteResult(accepted=accepted, duplicates=duplicates)
