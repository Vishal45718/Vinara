"""Public interface of the artists module (other modules import this, never models/repository)."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Collection
from datetime import datetime
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.common.pagination import (
    DEFAULT_PAGE_LIMIT,
    CursorPage,
    decode_timestamp_id_cursor,
    encode_timestamp_id_cursor,
    paginate_items,
)
from app.core.errors import ConflictError, NotFoundError, PermissionDeniedError
from app.modules.artists.models import Album, Artist
from app.modules.artists.repository import AlbumRepository, ArtistRepository
from app.modules.artists.schemas import (
    AlbumCreate,
    AlbumOwnerRead,
    AlbumUpdate,
    ArtistCreate,
    ArtistUpdate,
)
from app.modules.users.service import UserService

SLUG_MAX_LENGTH = 100
_NON_ALNUM_RUN = re.compile(r"[^a-z0-9]+")
_FALLBACK_SLUG_BASE = "artist"
_MAX_SLUG_ALLOCATION_ATTEMPTS = 5


def slugify_artist_name(name: str) -> str:
    """Convert an artist display name into a valid, bounded lowercase slug base."""
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    slug = _NON_ALNUM_RUN.sub("-", ascii_name.lower()).strip("-")
    if not slug:
        return _FALLBACK_SLUG_BASE
    return slug[:SLUG_MAX_LENGTH].strip("-") or _FALLBACK_SLUG_BASE


def next_available_slug(base_slug: str, taken_slugs: set[str]) -> str:
    """Pick the first unused slug deterministically: `<base>`, `<base>-2`, `<base>-3`, ..."""
    if base_slug not in taken_slugs:
        return base_slug
    counter = 2
    while True:
        suffix = f"-{counter}"
        max_prefix_len = SLUG_MAX_LENGTH - len(suffix)
        prefix = base_slug[:max_prefix_len].rstrip("-") or _FALLBACK_SLUG_BASE[:max_prefix_len]
        candidate = f"{prefix}{suffix}"
        if candidate not in taken_slugs:
            return candidate
        counter += 1


class ArtistService:
    def __init__(self, session: Session) -> None:
        self._session = session
        self._repo = ArtistRepository(session)
        self._users = UserService(session)
        self._albums = AlbumRepository(session)

    def get_owned_by(self, owner_user_id: UUID) -> Artist | None:
        """Public inter-module lookup: return the artist owned by `owner_user_id`, if any."""
        return self._repo.get_by_owner(owner_user_id)

    def get_my_profile(self, owner_user_id: UUID) -> Artist:
        artist = self._repo.get_by_owner(owner_user_id)
        if artist is None:
            raise _artist_not_found()
        return artist

    def get_public_profile(self, artist_id: UUID) -> Artist:
        artist = self._repo.get_by_id(artist_id)
        if artist is None:
            raise _artist_not_found()
        return artist

    def get_public_profiles(self, artist_ids: Collection[UUID]) -> dict[UUID, Artist]:
        """Batch-fetch artists by ID for cross-module DTO hydration."""
        return self._repo.get_by_ids(artist_ids)

    def create_profile(self, owner_user_id: UUID, data: ArtistCreate) -> Artist:
        """Create one artist profile for `owner_user_id` and grant the `artist` role."""
        if self._repo.get_by_owner(owner_user_id) is not None:
            raise _profile_exists()

        base_slug = slugify_artist_name(data.name)
        seen_collisions: set[str] = set()
        artist: Artist | None = None

        for _ in range(_MAX_SLUG_ALLOCATION_ATTEMPTS):
            taken = self._repo.get_slugs_with_prefix(base_slug) | seen_collisions
            candidate_slug = next_available_slug(base_slug, taken)
            candidate = Artist(
                owner_user_id=owner_user_id,
                name=data.name,
                slug=candidate_slug,
                bio=data.bio,
                avatar_key=data.avatar_key,
            )
            try:
                # SAVEPOINT: a concurrent owner/slug collision must not abort the outer session.
                with self._session.begin_nested():
                    self._repo.add(candidate)
                artist = candidate
                break
            except IntegrityError as exc:
                constraint = _constraint_name(exc)
                if (
                    constraint == "uq_artists_owner_user_id"
                    or self._repo.get_by_owner(owner_user_id) is not None
                ):
                    raise _profile_exists() from exc
                if constraint == "uq_artists_slug":
                    seen_collisions.add(candidate_slug)
                    continue
                raise

        if artist is None:
            raise ConflictError(
                "Could not allocate a unique artist slug. Please try again.",
                code="slug_conflict",
            )

        self._users.promote_to_artist(owner_user_id, commit=False)
        self._session.commit()
        return artist

    def update_my_profile(self, owner_user_id: UUID, data: ArtistUpdate) -> Artist:
        artist = self.get_my_profile(owner_user_id)
        return self._apply_update(artist, data)

    def update_profile(self, artist_id: UUID, actor_user_id: UUID, data: ArtistUpdate) -> Artist:
        artist = self.get_public_profile(artist_id)
        if artist.owner_user_id != actor_user_id:
            raise PermissionDeniedError("Only the owning artist can edit this profile.")
        return self._apply_update(artist, data)

    def _apply_update(self, artist: Artist, data: ArtistUpdate) -> Artist:
        fields = data.model_fields_set
        if "name" in fields and data.name is not None:
            artist.name = data.name
        if "bio" in fields:
            artist.bio = data.bio
        if "avatar_key" in fields:
            artist.avatar_key = data.avatar_key
        if fields:
            self._repo.flush()
            self._session.commit()
            self._session.refresh(artist)
        return artist

    def create_album(self, owner_user_id: UUID, data: AlbumCreate) -> Album:
        artist = self._repo.get_by_owner(owner_user_id)
        if artist is None:
            raise _artist_not_found()
        album = Album(
            artist_id=artist.id,
            title=data.title,
            album_type=data.album_type,
            release_date=data.release_date,
            cover_key=data.cover_key,
        )
        try:
            with self._session.begin_nested():
                self._albums.add(album)
        except IntegrityError as exc:
            if _constraint_name(exc) == "uq_albums_artist_title_release":
                raise _album_conflict() from exc
            raise
        self._session.commit()
        return album

    def get_album(self, album_id: UUID) -> Album:
        album = self._albums.get_by_id(album_id)
        if album is None:
            raise _album_not_found()
        return album

    def get_albums_by_ids(self, album_ids: Collection[UUID]) -> dict[UUID, Album]:
        """Batch-fetch albums by ID for cross-module DTO hydration."""
        return self._albums.get_by_ids(album_ids)

    def list_my_albums(
        self,
        owner_user_id: UUID,
        *,
        limit: int = DEFAULT_PAGE_LIMIT,
        cursor: str | None = None,
    ) -> CursorPage[AlbumOwnerRead]:
        """Return cursor-paginated albums owned by the authenticated artist."""
        artist = self.get_my_profile(owner_user_id)
        after = decode_timestamp_id_cursor(cursor) if cursor is not None else None
        rows = self._albums.list_by_artist(artist.id, limit=limit, after=after)
        albums, next_cursor = paginate_items(
            rows,
            limit,
            lambda album: encode_timestamp_id_cursor(album.created_at, album.id),
        )
        return CursorPage(
            items=[AlbumOwnerRead.model_validate(album) for album in albums],
            next_cursor=next_cursor,
        )

    def update_album(self, album_id: UUID, owner_user_id: UUID, data: AlbumUpdate) -> Album:
        album = self._owned_album(album_id, owner_user_id)
        fields = data.model_fields_set
        if fields:
            try:
                with self._session.begin_nested():
                    for field in fields:
                        setattr(album, field, getattr(data, field))
                    self._session.flush()
            except IntegrityError as exc:
                if _constraint_name(exc) == "uq_albums_artist_title_release":
                    raise _album_conflict() from exc
                raise
            self._session.commit()
            self._session.refresh(album)
        return album

    def delete_album(self, album_id: UUID, owner_user_id: UUID) -> None:
        album = self._owned_album(album_id, owner_user_id)
        if self._albums.has_songs(album_id):
            raise ConflictError("An album with songs cannot be deleted.", code="album_not_empty")
        self._albums.delete(album)

    def list_ready_albums(
        self,
        ready_album_ids: set[UUID],
        *,
        limit: int,
        cursor: tuple[datetime, UUID] | None = None,
    ) -> list[Album]:
        return self._albums.list_ready_albums(ready_album_ids, limit=limit, cursor=cursor)

    def list_related_albums(
        self,
        *,
        artist_id: UUID,
        exclude_album_id: UUID,
        ready_album_ids: set[UUID],
        limit: int,
    ) -> list[Album]:
        return self._albums.list_related_albums(
            artist_id=artist_id,
            exclude_album_id=exclude_album_id,
            ready_album_ids=ready_album_ids,
            limit=limit,
        )
        self._session.commit()

    def _owned_album(self, album_id: UUID, owner_user_id: UUID) -> Album:
        album = self.get_album(album_id)
        artist = self._repo.get_by_owner(owner_user_id)
        if artist is None or album.artist_id != artist.id:
            raise PermissionDeniedError("Only the owning artist can modify this album.")
        return album


def _constraint_name(exc: IntegrityError) -> str | None:
    diag = getattr(exc.orig, "diag", None)
    return getattr(diag, "constraint_name", None)


def _profile_exists() -> ConflictError:
    return ConflictError(
        "An artist profile already exists for this account.",
        code="artist_profile_exists",
    )


def _artist_not_found() -> NotFoundError:
    return NotFoundError("Artist not found.", code="artist_not_found")


def _album_not_found() -> NotFoundError:
    return NotFoundError("Album not found.", code="album_not_found")


def _album_conflict() -> ConflictError:
    return ConflictError(
        "An album with this title and release date already exists for the artist.",
        code="album_conflict",
    )
