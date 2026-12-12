"""Tiny ORM factories for DB tests. They flush (so constraints fire) but never commit."""

from __future__ import annotations

import itertools
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.db.enums import (
    SongArtistRole,
    SongVariantCodec,
    SongVariantContainer,
    SongVariantStatus,
)
from app.db.registry import registry_loaded
from app.modules.artists.models import Album, Artist
from app.modules.auth.models import RefreshToken
from app.modules.catalogue.models import Song, SongArtist
from app.modules.uploads.models import SongAsset, SongVariant
from app.modules.users.models import User

assert registry_loaded
_counter = itertools.count(1)


def make_user(session: Session, **overrides: Any) -> User:
    n = next(_counter)
    values: dict[str, Any] = {
        "email": f"user{n}@example.test",
        "password_hash": "x" * 20,
        "display_name": f"User {n}",
    }
    user = User(**{**values, **overrides})
    session.add(user)
    session.flush()
    return user


def make_artist(session: Session, owner: User | None = None, **overrides: Any) -> Artist:
    n = next(_counter)
    owner = owner or make_user(session)
    values: dict[str, Any] = {
        "owner_user_id": owner.id,
        "name": f"Artist {n}",
        "slug": f"artist-{n}",
    }
    artist = Artist(**{**values, **overrides})
    session.add(artist)
    session.flush()
    return artist


def make_album(session: Session, artist: Artist, **overrides: Any) -> Album:
    n = next(_counter)
    values: dict[str, Any] = {"artist_id": artist.id, "title": f"Album {n}"}
    album = Album(**{**values, **overrides})
    session.add(album)
    session.flush()
    return album


def make_song(session: Session, uploader: User, **overrides: Any) -> Song:
    n = next(_counter)
    values: dict[str, Any] = {"uploader_user_id": uploader.id, "title": f"Song {n}"}
    song = Song(**{**values, **overrides})
    session.add(song)
    session.flush()
    return song


def credit(
    session: Session,
    song: Song,
    artist: Artist,
    role: SongArtistRole = SongArtistRole.PRIMARY,
    position: int = 0,
) -> SongArtist:
    link = SongArtist(song_id=song.id, artist_id=artist.id, role=role, position=position)
    session.add(link)
    session.flush()
    return link


def make_refresh_token(session: Session, user: User, **overrides: Any) -> RefreshToken:
    n = next(_counter)
    values: dict[str, Any] = {
        "user_id": user.id,
        "family_id": uuid.uuid4(),
        "token_hash": f"{n:064x}",
        "expires_at": datetime.now(UTC) + timedelta(days=30),
    }
    token = RefreshToken(**{**values, **overrides})
    session.add(token)
    session.flush()
    return token


def make_song_asset(session: Session, song: Song, **overrides: Any) -> SongAsset:
    n = next(_counter)
    version = int(overrides.get("version", 1))
    values: dict[str, Any] = {
        "song_id": song.id,
        "version": version,
        "bucket": "sonara-originals",
        "storage_key": f"originals/{song.id}/v{version}/source-{n}.flac",
        "content_type": "audio/flac",
        "size_bytes": 1024,
    }
    asset = SongAsset(**{**values, **overrides})
    session.add(asset)
    session.flush()
    return asset


def make_song_variant(session: Session, asset: SongAsset, **overrides: Any) -> SongVariant:
    bitrate = int(overrides.get("bitrate_kbps", 128))
    codec = overrides.get("codec", SongVariantCodec.AAC)
    codec_val = codec.value if isinstance(codec, SongVariantCodec) else str(codec)
    prefix = f"media/{asset.song_id}/v{asset.version}/{codec_val}/{bitrate}k"
    values: dict[str, Any] = {
        "song_id": asset.song_id,
        "asset_id": asset.id,
        "codec": codec,
        "bitrate_kbps": bitrate,
        "container": SongVariantContainer.HLS_FMP4,
        "bucket": "sonara-media",
        "playlist_key": f"{prefix}/index.m3u8",
        "segment_prefix": prefix,
        "size_bytes": 16_000,
        "duration_ms": 1_000,
        "segment_count": 1,
        "status": SongVariantStatus.READY,
    }
    variant = SongVariant(**{**values, **overrides})
    session.add(variant)
    session.flush()
    return variant
