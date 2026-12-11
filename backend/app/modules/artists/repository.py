from __future__ import annotations

from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.modules.artists.models import Artist


class ArtistRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get_by_id(self, artist_id: UUID) -> Artist | None:
        return self._session.get(Artist, artist_id)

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
