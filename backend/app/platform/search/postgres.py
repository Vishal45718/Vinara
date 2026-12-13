from __future__ import annotations

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.db.enums import SongStatus
from app.modules.artists.models import Album, Artist
from app.modules.catalogue.models import Song, SongArtist
from app.platform.search.base import (
    AlbumHit,
    ArtistHit,
    SearchEntityType,
    SearchResult,
    SongHit,
)


class PostgresSearchBackend:
    """PostgreSQL FTS (songs) + pg_trgm (artists/albums) search backend."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def search(
        self,
        query: str,
        *,
        entity_type: SearchEntityType = "all",
        limit: int = 20,
        offset: int = 0,
    ) -> SearchResult:
        q = query.strip()
        if not q:
            return SearchResult()

        songs = (
            self._search_songs(q, limit=limit, offset=offset)
            if entity_type in ("all", "songs")
            else []
        )
        artists = (
            self._search_artists(q, limit=limit, offset=offset)
            if entity_type in ("all", "artists")
            else []
        )
        albums = (
            self._search_albums(q, limit=limit, offset=offset)
            if entity_type in ("all", "albums")
            else []
        )
        return SearchResult(songs=songs, artists=artists, albums=albums)

    def _search_songs(self, q: str, *, limit: int, offset: int) -> list[SongHit]:
        ts_query = func.websearch_to_tsquery("simple", q)
        vector = func.coalesce(Song.search_vector, func.to_tsvector("simple", Song.title))
        rank = func.ts_rank_cd(vector, ts_query)
        like_pattern = f"%{q}%"

        rows = self._session.execute(
            select(Song.id, Song.title, Song.duration_ms, Song.play_count)
            .where(
                Song.status == SongStatus.READY,
                Song.deleted_at.is_(None),
                or_(vector.op("@@")(ts_query), Song.title.ilike(like_pattern)),
            )
            .order_by(rank.desc(), Song.play_count.desc(), Song.id.asc())
            .limit(limit)
            .offset(offset)
        ).all()

        if not rows:
            return []

        song_ids = [r.id for r in rows]
        artist_rows = self._session.execute(
            select(SongArtist.song_id, Artist.name)
            .join(Artist, Artist.id == SongArtist.artist_id)
            .where(SongArtist.song_id.in_(song_ids))
            .order_by(SongArtist.position.asc())
        ).all()
        artists_by_song: dict[object, list[str]] = {}
        for ar in artist_rows:
            artists_by_song.setdefault(ar.song_id, []).append(ar.name)

        return [
            SongHit(
                id=r.id,
                title=r.title,
                duration_ms=r.duration_ms,
                play_count=r.play_count,
                artist_names=artists_by_song.get(r.id, []),
            )
            for r in rows
        ]

    def _search_artists(self, q: str, *, limit: int, offset: int) -> list[ArtistHit]:
        sim = func.similarity(Artist.name, q)
        like_pattern = f"%{q}%"
        rows = self._session.execute(
            select(Artist.id, Artist.name, Artist.slug)
            .where(or_(sim > 0.15, Artist.name.ilike(like_pattern)))
            .order_by(sim.desc(), Artist.name.asc())
            .limit(limit)
            .offset(offset)
        ).all()
        return [ArtistHit(id=r.id, name=r.name, slug=r.slug) for r in rows]

    def _search_albums(self, q: str, *, limit: int, offset: int) -> list[AlbumHit]:
        sim = func.similarity(Album.title, q)
        like_pattern = f"%{q}%"
        rows = self._session.execute(
            select(Album.id, Album.title, Album.artist_id, Artist.name.label("artist_name"))
            .join(Artist, Artist.id == Album.artist_id)
            .where(or_(sim > 0.15, Album.title.ilike(like_pattern)))
            .order_by(sim.desc(), Album.title.asc())
            .limit(limit)
            .offset(offset)
        ).all()
        return [
            AlbumHit(id=r.id, title=r.title, artist_id=r.artist_id, artist_name=r.artist_name)
            for r in rows
        ]
