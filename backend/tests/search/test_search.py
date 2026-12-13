from __future__ import annotations

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db.enums import SongArtistRole, SongStatus, UserRole
from app.modules.catalogue.models import SongArtist
from app.modules.search.service import SearchService
from app.platform.search.base import SearchBackend
from app.platform.search.postgres import PostgresSearchBackend
from tests.support.factories import make_album, make_artist, make_song, make_user


def _assert_backend_contract(backend: SearchBackend) -> None:
    empty = backend.search("   ", entity_type="all", limit=10, offset=0)
    assert empty.songs == []
    assert empty.artists == []
    assert empty.albums == []

    songs_only = backend.search("Midnight", entity_type="songs", limit=10, offset=0)
    assert songs_only.artists == []
    assert songs_only.albums == []
    assert len(songs_only.songs) >= 1


@pytest.mark.db
def test_postgres_search_contract_fts_trigram_ready_only_and_explain(
    db_client: TestClient,
    db_session: Session,
) -> None:
    user = make_user(db_session, role=UserRole.ARTIST)
    artist = make_artist(db_session, owner_user_id=user.id, name="Radiohead", slug="radiohead")
    album = make_album(db_session, artist=artist, title="In Rainbows")
    ready_song = make_song(
        db_session,
        uploader=user,
        title="Midnight Echoes",
        status=SongStatus.READY,
        play_count=42,
    )
    draft_song = make_song(
        db_session,
        uploader=user,
        title="Midnight Draft",
        status=SongStatus.UPLOADING,
    )
    deleted_song = make_song(
        db_session,
        uploader=user,
        title="Midnight Deleted",
        status=SongStatus.READY,
        deleted_at=datetime.now(UTC),
    )
    db_session.flush()
    db_session.add_all(
        [
            SongArtist(song_id=ready_song.id, artist_id=artist.id, role=SongArtistRole.PRIMARY),
            SongArtist(song_id=draft_song.id, artist_id=artist.id, role=SongArtistRole.PRIMARY),
            SongArtist(song_id=deleted_song.id, artist_id=artist.id, role=SongArtistRole.PRIMARY),
        ]
    )
    db_session.commit()

    backend = PostgresSearchBackend(db_session)
    _assert_backend_contract(backend)

    # READY-only & non-deleted filtering
    res = db_client.get("/api/v1/search?q=Midnight&type=songs")
    assert res.status_code == 200
    titles = [s["title"] for s in res.json()["songs"]]
    assert titles == ["Midnight Echoes"]

    # Typo-tolerant artist search ("Radiohed" -> "Radiohead")
    typo_res = db_client.get("/api/v1/search?q=Radiohed&type=artists")
    assert typo_res.status_code == 200
    assert any(a["name"] == "Radiohead" for a in typo_res.json()["artists"])

    # Album trigram search
    album_res = db_client.get("/api/v1/search?q=Rainbows&type=albums")
    assert album_res.status_code == 200
    assert any(al["id"] == str(album.id) for al in album_res.json()["albums"])

    # Pagination & validation
    assert db_client.get("/api/v1/search?q=").status_code == 422
    assert db_client.get("/api/v1/search?q=Midnight&limit=51").status_code == 422

    # Service caps limit
    svc = SearchService(backend)
    capped = svc.search(query="Midnight", limit=999, offset=0)
    assert capped.limit == 50

    # EXPLAIN check on seeded data
    plan_rows = db_session.execute(
        text(
            "EXPLAIN SELECT id FROM songs "
            "WHERE status = 'READY' AND deleted_at IS NULL "
            "AND coalesce(search_vector, to_tsvector('simple', title)) "
            "@@ websearch_to_tsquery('simple', :q)"
        ),
        {"q": "Midnight"},
    ).all()
    assert len(plan_rows) >= 1
