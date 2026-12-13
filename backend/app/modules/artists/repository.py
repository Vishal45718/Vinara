from __future__ import annotations

from collections.abc import Collection
from datetime import datetime
from uuid import UUID

from sqlalchemy import or_, select, text, tuple_
from sqlalchemy.orm import Session

from app.modules.artists.models import Album, Artist


class ArtistRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get_by_id(self, artist_id: UUID) -> Artist | None:
        return self._session.get(Artist, artist_id)

    def get_by_ids(self, artist_ids: Collection[UUID]) -> dict[UUID, Artist]:
        if not artist_ids:
            return {}
        stmt = select(Artist).where(Artist.id.in_(artist_ids))
        return {artist.id: artist for artist in self._session.scalars(stmt).all()}

    def get_by_owner(self, owner_user_id: UUID) -> Artist | None:
        stmt = select(Artist).where(Artist.owner_user_id == owner_user_id)
        return self._session.scalars(stmt).first()

    def get_slugs_with_prefix(self, base_slug: str) -> set[str]:
        """Return existing slugs equal to `base_slug` or starting with `<base_slug>-`."""
        stmt = select(Artist.slug).where(
            or_(Artist.slug == base_slug, Artist.slug.like(f"{base_slug}-%"))
        )
        return set(self._session.scalars(stmt).all())

    def add(self, artist: Artist) -> Artist:
        self._session.add(artist)
        self._session.flush()
        return artist

    def flush(self) -> None:
        self._session.flush()


class AlbumRepository:
    """Persistence operations for artist-owned albums."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get_by_id(self, album_id: UUID) -> Album | None:
        return self._session.get(Album, album_id)

    def get_by_ids(self, album_ids: Collection[UUID]) -> dict[UUID, Album]:
        if not album_ids:
            return {}
        stmt = select(Album).where(Album.id.in_(album_ids))
        return {album.id: album for album in self._session.scalars(stmt).all()}

    def list_by_artist(
        self,
        artist_id: UUID,
        *,
        limit: int,
        after: tuple[datetime, UUID] | None = None,
    ) -> list[Album]:
        """Return `limit + 1` albums owned by `artist_id` in stable keyset order."""
        stmt = select(Album).where(Album.artist_id == artist_id)
        if after is not None:
            stmt = stmt.where(tuple_(Album.created_at, Album.id) < after)
        stmt = stmt.order_by(Album.created_at.desc(), Album.id.desc()).limit(limit + 1)
        return list(self._session.scalars(stmt).all())

    def add(self, album: Album) -> Album:
        self._session.add(album)
        self._session.flush()
        return album

    def has_songs(self, album_id: UUID) -> bool:
        # Songs belong to catalogue; use a narrow existence check without importing its model.
        return bool(
            self._session.scalar(
                text("SELECT EXISTS (SELECT 1 FROM songs WHERE album_id = :album_id)"),
                {"album_id": album_id},
            )
        )

    def delete(self, album: Album) -> None:
        self._session.delete(album)
        self._session.flush()

    def list_ready_albums(
        self,
        ready_album_ids: set[UUID],
        *,
        limit: int,
        cursor: tuple[datetime, UUID] | None = None,
    ) -> list[Album]:
        if not ready_album_ids:
            return []
        statement = select(Album).where(Album.id.in_(ready_album_ids))
        if cursor is not None:
            cursor_created_at, cursor_id = cursor
            statement = statement.where(
                tuple_(Album.created_at, Album.id) < (cursor_created_at, cursor_id)
            )
        statement = statement.order_by(Album.created_at.desc(), Album.id.desc()).limit(limit + 1)
        return list(self._session.scalars(statement).all())

    def list_related_albums(
        self,
        *,
        artist_id: UUID,
        exclude_album_id: UUID,
        ready_album_ids: set[UUID],
        limit: int,
    ) -> list[Album]:
        if not ready_album_ids:
            return []
        statement = (
            select(Album)
            .where(
                Album.artist_id == artist_id,
                Album.id != exclude_album_id,
                Album.id.in_(ready_album_ids),
            )
            .order_by(
                Album.release_date.desc().nulls_last(), Album.created_at.desc(), Album.id.desc()
            )
            .limit(limit)
        )
        return list(self._session.scalars(statement).all())
