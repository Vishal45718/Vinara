"""Constraint, index and FK behaviour of the T03 core schema (context/05)."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest
from sqlalchemy import Engine, delete, inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.enums import AlbumType, SongArtistRole, SongStatus, UserRole
from app.modules.artists.models import Album, Artist
from app.modules.auth.models import RefreshToken
from app.modules.catalogue.models import Song, SongArtist
from app.modules.users.models import User
from tests.support.factories import (
    credit,
    make_album,
    make_artist,
    make_refresh_token,
    make_song,
    make_user,
)

CORE_TABLES = {"users", "refresh_tokens", "artists", "albums", "songs", "song_artists"}


def violates(session: Session, statement: str, **params: object) -> None:
    """Run SQL that must be rejected; a SAVEPOINT keeps the test session usable afterwards."""
    with pytest.raises(IntegrityError), session.begin_nested():
        session.execute(text(statement), params)


# ---------------------------------------------------------------- structure
def test_all_core_tables_exist(db_engine: Engine) -> None:
    assert set(inspect(db_engine).get_table_names()) >= CORE_TABLES


def test_every_table_has_a_primary_key(db_engine: Engine) -> None:
    insp = inspect(db_engine)
    for table in CORE_TABLES:
        assert insp.get_pk_constraint(table)["constrained_columns"], table


def test_email_unique_index_is_on_lower_email(db_session: Session) -> None:
    definition = db_session.execute(
        text("SELECT indexdef FROM pg_indexes WHERE indexname = 'uq_users_email_lower'")
    ).scalar_one()
    assert "UNIQUE" in definition
    assert "lower((email)::text)" in definition


# ---------------------------------------------------------------- users
def test_user_defaults_and_enum_round_trip(db_session: Session) -> None:
    user = make_user(db_session)
    db_session.refresh(user)
    assert user.role is UserRole.LISTENER
    assert user.preferences == {}
    assert user.is_active is True
    assert user.created_at.tzinfo is not None
    assert user.id is not None


def test_duplicate_email_is_rejected(db_session: Session) -> None:
    make_user(db_session, email="ada@example.test")
    with pytest.raises(IntegrityError), db_session.begin_nested():
        make_user(db_session, email="ada@example.test")


def test_mixed_case_email_is_rejected_by_check(db_session: Session) -> None:
    with pytest.raises(IntegrityError, match="email_lowercase"), db_session.begin_nested():
        make_user(db_session, email="Ada@Example.test")


def test_case_insensitive_uniqueness_holds_even_if_check_is_bypassed(db_session: Session) -> None:
    """Defence in depth: the lower(email) index alone must catch a case-variant duplicate."""
    make_user(db_session, email="grace@example.test")
    db_session.execute(text("ALTER TABLE users DROP CONSTRAINT ck_users_email_lowercase"))
    with pytest.raises(IntegrityError, match="uq_users_email_lower"), db_session.begin_nested():
        make_user(db_session, email="GRACE@example.test")


def test_invalid_role_is_rejected(db_session: Session) -> None:
    user = make_user(db_session)
    violates(db_session, "UPDATE users SET role = 'root' WHERE id = :id", id=user.id)


def test_blank_display_name_is_rejected(db_session: Session) -> None:
    with pytest.raises(IntegrityError, match="display_name_not_blank"), db_session.begin_nested():
        make_user(db_session, display_name="   ")


# ---------------------------------------------------------------- refresh tokens
def test_refresh_token_hash_is_unique(db_session: Session) -> None:
    user = make_user(db_session)
    make_refresh_token(db_session, user, token_hash="a" * 64)
    with pytest.raises(IntegrityError), db_session.begin_nested():
        make_refresh_token(db_session, user, token_hash="a" * 64)


def test_deleting_user_cascades_refresh_tokens(db_session: Session) -> None:
    user = make_user(db_session)
    make_refresh_token(db_session, user)
    db_session.execute(delete(User).where(User.id == user.id))
    assert db_session.scalar(select(RefreshToken.id).where(RefreshToken.user_id == user.id)) is None


def test_replaced_by_is_nulled_when_successor_is_deleted(db_session: Session) -> None:
    user = make_user(db_session)
    old = make_refresh_token(db_session, user)
    new = make_refresh_token(db_session, user, family_id=old.family_id)
    old.replaced_by = new.id
    old.revoked_at = datetime.now(UTC)
    db_session.flush()
    db_session.execute(delete(RefreshToken).where(RefreshToken.id == new.id))
    db_session.refresh(old)
    assert old.replaced_by is None


# ---------------------------------------------------------------- artists
def test_one_artist_profile_per_user(db_session: Session) -> None:
    owner = make_user(db_session)
    make_artist(db_session, owner)
    with pytest.raises(IntegrityError), db_session.begin_nested():
        make_artist(db_session, owner)


def test_artist_slug_must_be_unique_and_well_formed(db_session: Session) -> None:
    make_artist(db_session, slug="nova")
    with pytest.raises(IntegrityError), db_session.begin_nested():
        make_artist(db_session, slug="nova")
    for bad in ("Nova", "no va", "-nova", "nova-", "no--va", ""):
        with pytest.raises(IntegrityError, match="slug_format"), db_session.begin_nested():
            make_artist(db_session, slug=bad)


def test_user_owning_an_artist_cannot_be_deleted(db_session: Session) -> None:
    owner = make_user(db_session)
    make_artist(db_session, owner)
    with pytest.raises(IntegrityError), db_session.begin_nested():
        db_session.execute(delete(User).where(User.id == owner.id))


# ---------------------------------------------------------------- albums
def test_album_defaults(db_session: Session) -> None:
    album = make_album(db_session, make_artist(db_session))
    db_session.refresh(album)
    assert album.album_type is AlbumType.ALBUM
    assert album.release_date is None


def test_album_unique_per_artist_title_and_release_date(db_session: Session) -> None:
    artist = make_artist(db_session)
    make_album(db_session, artist, title="Skyline", release_date=date(2026, 1, 1))
    with pytest.raises(IntegrityError), db_session.begin_nested():
        make_album(db_session, artist, title="Skyline", release_date=date(2026, 1, 1))
    make_album(db_session, artist, title="Skyline", release_date=date(2027, 1, 1))  # new date ok
    make_album(db_session, make_artist(db_session), title="Skyline", release_date=date(2026, 1, 1))


def test_undated_albums_with_same_title_clash(db_session: Session) -> None:
    artist = make_artist(db_session)
    make_album(db_session, artist, title="Demo")
    with pytest.raises(IntegrityError), db_session.begin_nested():
        make_album(db_session, artist, title="Demo")


def test_artist_with_albums_cannot_be_deleted(db_session: Session) -> None:
    artist = make_artist(db_session)
    make_album(db_session, artist)
    with pytest.raises(IntegrityError), db_session.begin_nested():
        db_session.execute(delete(Artist).where(Artist.id == artist.id))


# ---------------------------------------------------------------- songs
def test_song_defaults(db_session: Session) -> None:
    song = make_song(db_session, make_user(db_session))
    db_session.refresh(song)
    assert song.status is SongStatus.UPLOADING
    assert (song.disc_number, song.play_count, song.explicit) == (1, 0, False)
    assert song.deleted_at is None


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE songs SET duration_ms = 0 WHERE id = :id",
        "UPDATE songs SET track_number = 0 WHERE id = :id",
        "UPDATE songs SET disc_number = 0 WHERE id = :id",
        "UPDATE songs SET play_count = -1 WHERE id = :id",
    ],
)
def test_song_numeric_checks(db_session: Session, statement: str) -> None:
    song = make_song(db_session, make_user(db_session))
    violates(db_session, statement, id=song.id)


def test_invalid_song_status_is_rejected(db_session: Session) -> None:
    song = make_song(db_session, make_user(db_session))
    violates(db_session, "UPDATE songs SET status = 'DONE' WHERE id = :id", id=song.id)


def test_track_slot_is_unique_per_album_and_disc(db_session: Session) -> None:
    user = make_user(db_session)
    album = make_album(db_session, make_artist(db_session))
    make_song(db_session, user, album_id=album.id, disc_number=1, track_number=1)
    with pytest.raises(IntegrityError), db_session.begin_nested():
        make_song(db_session, user, album_id=album.id, disc_number=1, track_number=1)
    make_song(db_session, user, album_id=album.id, disc_number=2, track_number=1)  # other disc ok
    make_song(db_session, user, album_id=album.id, disc_number=1, track_number=2)  # other track ok


def test_untracked_songs_and_singles_are_not_constrained(db_session: Session) -> None:
    user = make_user(db_session)
    album = make_album(db_session, make_artist(db_session))
    for _ in range(2):
        make_song(db_session, user, album_id=album.id, track_number=None)  # no track number
        make_song(db_session, user, album_id=None, track_number=1)  # not on an album


def test_soft_deleted_song_frees_its_track_slot(db_session: Session) -> None:
    user = make_user(db_session)
    album = make_album(db_session, make_artist(db_session))
    first = make_song(db_session, user, album_id=album.id, track_number=1)
    first.deleted_at = datetime.now(UTC)
    db_session.flush()
    make_song(db_session, user, album_id=album.id, track_number=1)


def test_deleting_album_keeps_songs_as_singles(db_session: Session) -> None:
    song_owner = make_user(db_session)
    album = make_album(db_session, make_artist(db_session))
    song = make_song(db_session, song_owner, album_id=album.id, track_number=1)
    db_session.execute(delete(Album).where(Album.id == album.id))
    db_session.refresh(song)
    assert song.album_id is None


def test_user_with_uploaded_songs_cannot_be_deleted(db_session: Session) -> None:
    uploader = make_user(db_session)
    make_song(db_session, uploader)
    with pytest.raises(IntegrityError), db_session.begin_nested():
        db_session.execute(delete(User).where(User.id == uploader.id))


# ---------------------------------------------------------------- song_artists
def test_song_can_have_one_primary_and_many_other_credits(db_session: Session) -> None:
    song = make_song(db_session, make_user(db_session))
    credit(db_session, song, make_artist(db_session), SongArtistRole.PRIMARY)
    credit(db_session, song, make_artist(db_session), SongArtistRole.FEATURED, 1)
    credit(db_session, song, make_artist(db_session), SongArtistRole.FEATURED, 2)
    credit(db_session, song, make_artist(db_session), SongArtistRole.PRODUCER, 3)
    count = db_session.scalar(select(text("count(*)")).select_from(SongArtist))
    assert count == 4


def test_second_primary_artist_is_rejected(db_session: Session) -> None:
    song = make_song(db_session, make_user(db_session))
    credit(db_session, song, make_artist(db_session), SongArtistRole.PRIMARY)
    with (
        pytest.raises(IntegrityError, match="uq_song_artists_one_primary"),
        db_session.begin_nested(),
    ):
        credit(db_session, song, make_artist(db_session), SongArtistRole.PRIMARY, 1)


def test_same_artist_cannot_be_credited_twice_on_a_song(db_session: Session) -> None:
    song = make_song(db_session, make_user(db_session))
    artist = make_artist(db_session)
    credit(db_session, song, artist, SongArtistRole.PRIMARY)
    with pytest.raises(IntegrityError), db_session.begin_nested():
        credit(db_session, song, artist, SongArtistRole.FEATURED, 1)


def test_one_artist_can_be_primary_on_many_songs(db_session: Session) -> None:
    artist = make_artist(db_session)
    uploader = make_user(db_session)
    for _ in range(3):
        credit(db_session, make_song(db_session, uploader), artist)


def test_deleting_song_cascades_credits_but_artist_delete_is_restricted(
    db_session: Session,
) -> None:
    song = make_song(db_session, make_user(db_session))
    artist = make_artist(db_session)
    credit(db_session, song, artist)
    with pytest.raises(IntegrityError), db_session.begin_nested():
        db_session.execute(delete(Artist).where(Artist.id == artist.id))
    db_session.execute(delete(Song).where(Song.id == song.id))
    assert (
        db_session.scalar(select(SongArtist.song_id).where(SongArtist.song_id == song.id)) is None
    )
    db_session.execute(delete(Artist).where(Artist.id == artist.id))  # now allowed


def test_invalid_credit_role_is_rejected(db_session: Session) -> None:
    song = make_song(db_session, make_user(db_session))
    artist = make_artist(db_session)
    violates(
        db_session,
        "INSERT INTO song_artists (song_id, artist_id, role) VALUES (:song, :artist, 'drummer')",
        song=song.id,
        artist=artist.id,
    )
