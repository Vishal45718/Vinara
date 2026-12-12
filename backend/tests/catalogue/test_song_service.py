"""PostgreSQL-backed CatalogueService tests."""

from __future__ import annotations

from datetime import date
from uuid import UUID, uuid4

import pytest
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError, PermissionDeniedError
from app.db.enums import SongArtistRole, SongStatus, UserRole
from app.modules.artists.models import Album
from app.modules.catalogue.schemas import SongCreate, SongCreditInput, SongUpdate
from app.modules.catalogue.service import CatalogueService
from tests.support.factories import credit, make_artist, make_song, make_user


def make_song_input(
    artist_id: UUID,
    *,
    album_id: UUID | None = None,
    track_number: int | None = 1,
    disc_number: int = 1,
    title: str = "Track",
    featured_artist_id: UUID | None = None,
) -> SongCreate:
    credits = [SongCreditInput(artist_id=artist_id, role=SongArtistRole.PRIMARY)]
    if featured_artist_id is not None:
        credits.append(
            SongCreditInput(artist_id=featured_artist_id, role=SongArtistRole.FEATURED, position=1)
        )
    return SongCreate(
        title=title,
        album_id=album_id,
        track_number=track_number,
        disc_number=disc_number,
        release_date=date(2025, 1, 2),
        artists=credits,
    )


def test_create_draft_and_retrieve_credits(db_session: Session) -> None:
    owner = make_user(db_session)
    primary = make_artist(db_session, owner)
    featured = make_artist(db_session)
    service = CatalogueService(db_session)

    song = service.create_draft(
        owner.id,
        make_song_input(primary.id, title="Aurora", featured_artist_id=featured.id),
    )
    retrieved = service.get_song(song.id, owner.id, UserRole.ARTIST)
    credits = service.get_credits(song.id)

    assert retrieved.title == "Aurora"
    assert retrieved.uploader_user_id == owner.id
    assert retrieved.status is SongStatus.UPLOADING
    assert [(credit.artist_id, credit.role) for credit in credits] == [
        (primary.id, SongArtistRole.PRIMARY),
        (featured.id, SongArtistRole.FEATURED),
    ]


def test_create_draft_defaults_primary_credit_to_uploader_artist(db_session: Session) -> None:
    owner = make_user(db_session)
    artist = make_artist(db_session, owner)
    song = CatalogueService(db_session).create_draft(owner.id, SongCreate(title="Upload draft"))

    credits = CatalogueService(db_session).get_credits(song.id)
    assert len(credits) == 1
    assert credits[0].artist_id == artist.id
    assert credits[0].role is SongArtistRole.PRIMARY


def test_track_slot_is_unique_per_album_and_disc_and_freed_by_soft_delete(
    db_session: Session,
) -> None:
    owner = make_user(db_session)
    artist = make_artist(db_session, owner)
    album = Album(artist_id=artist.id, title="LP")
    db_session.add(album)
    db_session.flush()
    service = CatalogueService(db_session)

    first = service.create_draft(owner.id, make_song_input(artist.id, album_id=album.id))
    with pytest.raises(ConflictError) as conflict:
        service.create_draft(
            owner.id, make_song_input(artist.id, album_id=album.id, title="Duplicate")
        )
    assert conflict.value.code == "track_conflict"

    second_disc = service.create_draft(
        owner.id, make_song_input(artist.id, album_id=album.id, disc_number=2, title="Disc Two")
    )
    service.soft_delete_song(first.id, owner.id, UserRole.ARTIST)
    with pytest.raises(NotFoundError):
        service.get_song(first.id, owner.id, UserRole.ARTIST)

    reused_slot = service.create_draft(
        owner.id, make_song_input(artist.id, album_id=album.id, title="Replacement")
    )
    assert second_disc.id != reused_slot.id


def test_song_metadata_update_maps_track_conflicts_and_rolls_back(db_session: Session) -> None:
    owner = make_user(db_session)
    artist = make_artist(db_session, owner)
    album = Album(artist_id=artist.id, title="Update LP")
    db_session.add(album)
    db_session.flush()
    service = CatalogueService(db_session)
    first = service.create_draft(owner.id, make_song_input(artist.id, album_id=album.id))
    second = service.create_draft(
        owner.id, make_song_input(artist.id, album_id=album.id, track_number=2, title="Second")
    )

    with pytest.raises(ConflictError) as conflict:
        service.update_song(second.id, owner.id, SongUpdate(track_number=1))
    assert conflict.value.code == "track_conflict"
    assert service.get_song(second.id, owner.id, UserRole.ARTIST).track_number == 2
    assert service.get_song(first.id, owner.id, UserRole.ARTIST).track_number == 1


def test_song_mutations_require_uploader_and_owned_primary_credit(db_session: Session) -> None:
    owner = make_user(db_session)
    make_artist(db_session, owner)
    other_owner = make_user(db_session)
    other_artist = make_artist(db_session, other_owner)
    song = make_song(db_session, owner)
    credit(db_session, song, other_artist, role=SongArtistRole.PRIMARY)
    service = CatalogueService(db_session)

    with pytest.raises(PermissionDeniedError):
        service.update_song(song.id, other_owner.id, SongUpdate(title="Not yours"))

    with pytest.raises(PermissionDeniedError):
        service.update_song(song.id, owner.id, SongUpdate(title="Primary changed"))


def test_primary_credit_must_match_owner_and_featured_artist_must_exist(
    db_session: Session,
) -> None:
    owner = make_user(db_session)
    own_artist = make_artist(db_session, owner)
    other_artist = make_artist(db_session)
    service = CatalogueService(db_session)

    with pytest.raises(PermissionDeniedError):
        service.create_draft(owner.id, make_song_input(other_artist.id))
    with pytest.raises(NotFoundError):
        service.create_draft(owner.id, make_song_input(own_artist.id, featured_artist_id=uuid4()))


def test_song_album_must_belong_to_primary_artist(db_session: Session) -> None:
    owner = make_user(db_session)
    artist = make_artist(db_session, owner)
    other_artist = make_artist(db_session)
    album = Album(artist_id=other_artist.id, title="Foreign album")
    db_session.add(album)
    db_session.flush()

    with pytest.raises(PermissionDeniedError):
        CatalogueService(db_session).create_draft(
            owner.id, make_song_input(artist.id, album_id=album.id)
        )
