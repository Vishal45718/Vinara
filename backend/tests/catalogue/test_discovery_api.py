"""Unit and DB-backed API tests for T25 artist and album discovery endpoints."""

from __future__ import annotations

from datetime import date
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.enums import AlbumType, SongStatus
from app.modules.catalogue.schemas import (
    ArtistTopSongsResponse,
    DiscoveryArtistSummary,
    NewReleaseAlbumRead,
    RelatedAlbumsResponse,
)
from tests.support.factories import make_album, make_artist, make_song, make_user


def test_discovery_schemas_serialize_cleanly() -> None:
    artist = DiscoveryArtistSummary(id=uuid4(), name="Nova")
    album = NewReleaseAlbumRead(
        id=uuid4(),
        title="Skyline",
        album_type=AlbumType.ALBUM,
        release_date=date(2026, 1, 1),
        cover_url=None,
        artist=artist,
    )
    related = RelatedAlbumsResponse(items=[album])
    top = ArtistTopSongsResponse(items=[])
    assert related.items[0].artist.name == "Nova"
    assert top.items == []


@pytest.mark.db
def test_new_releases_filters_non_ready_and_paginates(
    client: TestClient,
    db_session: Session,
) -> None:
    user = make_user(db_session, email="disc-nr@example.com")
    artist = make_artist(db_session, user_id=user.id, name="Nova")
    album_ready_1 = make_album(db_session, artist_id=artist.id, title="Ready One")
    album_ready_2 = make_album(db_session, artist_id=artist.id, title="Ready Two")
    album_empty = make_album(db_session, artist_id=artist.id, title="Empty Album")
    album_processing = make_album(db_session, artist_id=artist.id, title="Processing Album")

    make_song(
        db_session,
        uploader_user_id=user.id,
        artist_id=artist.id,
        album_id=album_ready_1.id,
        title="Song 1",
        status=SongStatus.READY,
    )
    make_song(
        db_session,
        uploader_user_id=user.id,
        artist_id=artist.id,
        album_id=album_ready_2.id,
        title="Song 2",
        status=SongStatus.READY,
    )
    make_song(
        db_session,
        uploader_user_id=user.id,
        artist_id=artist.id,
        album_id=album_processing.id,
        title="Song Proc",
        status=SongStatus.PROCESSING,
    )
    db_session.commit()

    page_1 = client.get("/api/v1/discover/new-releases", params={"limit": 1})
    assert page_1.status_code == 200
    assert page_1.headers["Cache-Control"] == "public, max-age=60"
    body_1 = page_1.json()
    assert len(body_1["items"]) == 1
    assert body_1["next_cursor"] is not None

    page_2 = client.get(
        "/api/v1/discover/new-releases",
        params={"limit": 1, "cursor": body_1["next_cursor"]},
    )
    assert page_2.status_code == 200
    body_2 = page_2.json()
    assert len(body_2["items"]) == 1
    returned_ids = {body_1["items"][0]["id"], body_2["items"][0]["id"]}
    assert returned_ids == {str(album_ready_1.id), str(album_ready_2.id)}
    assert str(album_empty.id) not in returned_ids
    assert str(album_processing.id) not in returned_ids

    bad_cursor = client.get("/api/v1/discover/new-releases", params={"cursor": "not-valid"})
    assert bad_cursor.status_code == 400
    assert bad_cursor.json()["error"]["code"] == "invalid_cursor"


@pytest.mark.db
def test_artist_top_songs_orders_by_play_count_and_filters_non_ready(
    client: TestClient,
    db_session: Session,
) -> None:
    user = make_user(db_session, email="disc-top@example.com")
    artist = make_artist(db_session, user_id=user.id, name="Aurora")
    low = make_song(
        db_session,
        uploader_user_id=user.id,
        artist_id=artist.id,
        title="Low Plays",
        status=SongStatus.READY,
        play_count=5,
    )
    high = make_song(
        db_session,
        uploader_user_id=user.id,
        artist_id=artist.id,
        title="High Plays",
        status=SongStatus.READY,
        play_count=100,
    )
    make_song(
        db_session,
        uploader_user_id=user.id,
        artist_id=artist.id,
        title="Unpublished",
        status=SongStatus.UPLOADING,
        play_count=999,
    )
    db_session.commit()

    resp = client.get(f"/api/v1/artists/{artist.id}/top-songs", params={"limit": 10})
    assert resp.status_code == 200
    assert resp.headers["Cache-Control"] == "public, max-age=60"
    items = resp.json()["items"]
    assert [item["id"] for item in items] == [str(high.id), str(low.id)]

    missing = client.get(f"/api/v1/artists/{uuid4()}/top-songs")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "artist_not_found"


@pytest.mark.db
def test_related_albums_excludes_self_and_non_ready(
    client: TestClient,
    db_session: Session,
) -> None:
    user = make_user(db_session, email="disc-rel@example.com")
    artist = make_artist(db_session, user_id=user.id, name="Echo")
    current = make_album(db_session, artist_id=artist.id, title="Current")
    sibling = make_album(db_session, artist_id=artist.id, title="Sibling")
    draft_album = make_album(db_session, artist_id=artist.id, title="Draft")

    make_song(
        db_session,
        uploader_user_id=user.id,
        artist_id=artist.id,
        album_id=current.id,
        title="Track 1",
        status=SongStatus.READY,
    )
    make_song(
        db_session,
        uploader_user_id=user.id,
        artist_id=artist.id,
        album_id=sibling.id,
        title="Track 2",
        status=SongStatus.READY,
    )
    make_song(
        db_session,
        uploader_user_id=user.id,
        artist_id=artist.id,
        album_id=draft_album.id,
        title="Track 3",
        status=SongStatus.FAILED,
    )
    db_session.commit()

    resp = client.get(f"/api/v1/albums/{current.id}/related", params={"limit": 10})
    assert resp.status_code == 200
    assert resp.headers["Cache-Control"] == "public, max-age=60"
    items = resp.json()["items"]
    assert [item["id"] for item in items] == [str(sibling.id)]

    missing = client.get(f"/api/v1/albums/{uuid4()}/related")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "album_not_found"
