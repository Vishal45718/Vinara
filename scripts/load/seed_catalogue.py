#!/usr/bin/env python3
"""Deterministic benchmark catalogue seeder for Sonara load tests."""

from __future__ import annotations

import os
import sys
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
_BACKEND_DIR = _REPO_ROOT / "backend"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from sqlalchemy import text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.db.enums import (  # noqa: E402
    AlbumType,
    SongArtistRole,
    SongAssetStatus,
    SongStatus,
    SongVariantCodec,
    SongVariantContainer,
    SongVariantStatus,
    UserRole,
)
from app.db.registry import registry_loaded  # noqa: E402
from app.modules.analytics.models import SongPlayDaily  # noqa: E402
from app.modules.analytics.partitions import ensure_playback_events_partition  # noqa: E402
from app.modules.artists.models import Album, Artist  # noqa: E402
from app.modules.auth.security import hash_password  # noqa: E402
from app.modules.auth.tokens import create_access_token  # noqa: E402
from app.modules.catalogue.models import Song, SongArtist  # noqa: E402
from app.modules.uploads.models import SongAsset, SongVariant  # noqa: E402
from app.modules.users.models import User  # noqa: E402

assert registry_loaded

_GENRES = ("electronic", "indie", "ambient", "synthwave", "jazz", "rock")
_WORDS = (
    "aurora",
    "midnight",
    "horizon",
    "echo",
    "velvet",
    "neon",
    "solstice",
    "drift",
    "pulse",
    "cascade",
)


@dataclass(frozen=True)
class SeededDataset:
    song_ids: list[str]
    artist_ids: list[str]
    album_ids: list[str]
    listener_tokens: list[str]
    artist_tokens: list[str]
    search_terms: list[str]


def seed_benchmark_catalogue(
    session: Session,
    *,
    jwt_secret: str,
    num_artists: int = 20,
    albums_per_artist: int = 2,
    songs_per_album: int = 5,
    num_listeners: int = 20,
    rollup_days: int = 7,
) -> SeededDataset:
    """Populate a realistic READY catalogue, users, variants, and daily rollups."""
    password_hash = hash_password("benchmark-strong-password-123")
    artist_users: list[User] = []
    artists: list[Artist] = []
    albums: list[Album] = []
    songs: list[Song] = []
    listener_tokens: list[str] = []
    artist_tokens: list[str] = []

    for i in range(num_listeners):
        user = User(
            id=uuid.uuid4(),
            email=f"load-listener-{i}@example.test",
            password_hash=password_hash,
            display_name=f"Listener {i}",
            role=UserRole.LISTENER,
            is_active=True,
            preferences={"audio_quality": "auto", "explicit": True, "autoplay": True},
        )
        session.add(user)
        listener_tokens.append(create_access_token(user, jwt_secret))

    for i in range(num_artists):
        u = User(
            id=uuid.uuid4(),
            email=f"load-artist-{i}@example.test",
            password_hash=password_hash,
            display_name=f"Artist User {i}",
            role=UserRole.ARTIST,
            is_active=True,
            preferences={"audio_quality": "auto", "explicit": True, "autoplay": True},
        )
        session.add(u)
        session.flush()
        artist_users.append(u)
        artist_tokens.append(create_access_token(u, jwt_secret))

        word = _WORDS[i % len(_WORDS)]
        artist = Artist(
            id=uuid.uuid4(),
            owner_user_id=u.id,
            name=f"{word.title()} Collective {i}",
            slug=f"{word}-collective-{i}-{uuid.uuid4().hex[:6]}",
            bio=f"Benchmark artist {i}",
        )
        session.add(artist)
        artists.append(artist)

    session.flush()

    for a_idx, artist in enumerate(artists):
        for al_idx in range(albums_per_artist):
            word = _WORDS[(a_idx + al_idx) % len(_WORDS)]
            album = Album(
                id=uuid.uuid4(),
                artist_id=artist.id,
                title=f"{word.title()} Sessions {a_idx}-{al_idx}",
                album_type=AlbumType.ALBUM,
                release_date=date(2026, 1, 1) + timedelta(days=(a_idx + al_idx) % 28),
            )
            session.add(album)
            albums.append(album)

    session.flush()

    song_counter = 0
    for al_idx, album in enumerate(albums):
        artist = artists[al_idx // albums_per_artist]
        uploader = artist_users[al_idx // albums_per_artist]
        for track_idx in range(songs_per_album):
            word_a = _WORDS[(song_counter + track_idx) % len(_WORDS)]
            word_b = _WORDS[(song_counter * 3 + 1) % len(_WORDS)]
            song_id = uuid.uuid4()
            asset_id = uuid.uuid4()
            song = Song(
                id=song_id,
                uploader_user_id=uploader.id,
                album_id=album.id,
                title=f"{word_a.title()} {word_b.title()} {song_counter}",
                duration_ms=210_000,
                track_number=track_idx + 1,
                disc_number=1,
                genre=_GENRES[song_counter % len(_GENRES)],
                language="en",
                status=SongStatus.READY,
                play_count=(song_counter % 50) * 10,
            )
            session.add(song)
            songs.append(song)
            song_counter += 1

            session.flush()
            asset = SongAsset(
                id=asset_id,
                song_id=song_id,
                version=1,
                bucket="sonara-originals",
                storage_key=f"originals/{song_id}/v1/source.wav",
                content_type="audio/wav",
                size_bytes=2_000_000,
                master_manifest_key=f"media/{song_id}/v1/aac/master.m3u8",
                status=SongAssetStatus.VALIDATED,
            )
            session.add(asset)
            session.flush()
            song.active_asset_id = asset.id

            session.add(
                SongArtist(
                    song_id=song_id,
                    artist_id=artist.id,
                    role=SongArtistRole.PRIMARY,
                    position=0,
                )
            )
            for kbps in (64, 128, 320):
                session.add(
                    SongVariant(
                        song_id=song_id,
                        asset_id=asset_id,
                        codec=SongVariantCodec.AAC,
                        container=SongVariantContainer.HLS_FMP4,
                        bitrate_kbps=kbps,
                        bucket="sonara-media",
                        playlist_key=f"media/{song_id}/v1/aac/{kbps}k/index.m3u8",
                        segment_prefix=f"media/{song_id}/v1/aac/{kbps}k",
                        size_bytes=kbps * 26_250,
                        duration_ms=210_000,
                        segment_count=35,
                        status=SongVariantStatus.READY,
                    )
                )

    today = datetime.now(UTC).date()
    ensure_playback_events_partition(session, today.year, today.month)

    for day_offset in range(rollup_days):
        day = today - timedelta(days=day_offset)
        for idx, song in enumerate(songs[: min(50, len(songs))]):
            session.add(
                SongPlayDaily(
                    song_id=song.id,
                    day=day,
                    valid_plays=(idx + 1) * 5,
                    unique_listeners=(idx + 1) * 3,
                )
            )

    session.execute(text("ANALYZE"))
    session.commit()

    return SeededDataset(
        song_ids=[str(s.id) for s in songs],
        artist_ids=[str(a.id) for a in artists],
        album_ids=[str(al.id) for al in albums],
        listener_tokens=listener_tokens,
        artist_tokens=artist_tokens,
        search_terms=list(_WORDS),
    )


if __name__ == "__main__":
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    db_url = os.environ.get(
        "DATABASE_URL",
        "postgresql+psycopg://sonara:local-test-placeholder@localhost:5433/sonara_test",
    )
    jwt_secret = os.environ.get("JWT_SECRET_KEY", "change-me-local-only-placeholder")
    engine = create_engine(db_url, pool_pre_ping=True)
    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
    with SessionLocal() as db:
        result = seed_benchmark_catalogue(db, jwt_secret=jwt_secret)
    print(
        f"Seeded {len(result.song_ids)} songs, {len(result.artist_ids)} artists, "
        f"{len(result.album_ids)} albums, {len(result.listener_tokens)} listeners."
    )
