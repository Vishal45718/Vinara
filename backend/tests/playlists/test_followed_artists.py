"""Unit and DB-backed API tests for followed artists (T29)."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.enums import UserRole
from app.modules.playlists.library_schemas import FollowedArtistsPage
from app.modules.playlists.library_service import LibraryService
from tests.support.factories import make_artist, make_user


def _register_and_login(
    client: TestClient,
    *,
    email: str,
    password: str = "Str0ngPass!123",  # noqa: S107
) -> dict[str, str]:
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "display_name": "Listener"},
    )
    assert reg.status_code == 201, reg.text
    token = reg.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_library_service_get_followed_artist_ids_empty_short_circuits() -> None:
    svc = LibraryService(db=None)  # type: ignore[arg-type]
    assert svc.get_followed_artist_ids(None, [uuid.uuid4()]) == set()
    assert svc.get_followed_artist_ids(uuid.uuid4(), []) == set()
    page = FollowedArtistsPage(items=[], next_cursor=None)
    assert page.items == []


@pytest.mark.db
def test_follow_unfollow_and_list_followed_artists(
    db_client: TestClient, db_session: Session
) -> None:
    client = db_client
    db = db_session
    u1 = make_user(db, email="artist-follow-1@example.com", role=UserRole.ARTIST)
    u2 = make_user(db, email="artist-follow-2@example.com", role=UserRole.ARTIST)
    artist_a = make_artist(db, owner=u1, name="Follow Artist A")
    artist_b = make_artist(db, owner=u2, name="Follow Artist B")
    db.commit()

    # Unauthenticated requests return 401.
    assert client.post(f"/api/v1/artists/{artist_a.id}/follow").status_code == 401
    assert client.delete(f"/api/v1/artists/{artist_a.id}/follow").status_code == 401
    assert client.get("/api/v1/users/me/following").status_code == 401

    headers = _register_and_login(client, email="fan-follow@example.com")

    # Nonexistent artist returns 404.
    r_missing = client.post(f"/api/v1/artists/{uuid.uuid4()}/follow", headers=headers)
    assert r_missing.status_code == 404

    # Follow artist_a twice (idempotent 204), then follow artist_b.
    assert client.post(f"/api/v1/artists/{artist_a.id}/follow", headers=headers).status_code == 204
    assert client.post(f"/api/v1/artists/{artist_a.id}/follow", headers=headers).status_code == 204
    assert client.post(f"/api/v1/artists/{artist_b.id}/follow", headers=headers).status_code == 204

    # List with limit=1 and cursor pagination.
    page1 = client.get("/api/v1/users/me/following?limit=1", headers=headers)
    assert page1.status_code == 200
    body1: dict[str, Any] = page1.json()
    assert len(body1["items"]) == 1
    assert body1["next_cursor"] is not None

    page2 = client.get(
        f"/api/v1/users/me/following?limit=1&cursor={body1['next_cursor']}",
        headers=headers,
    )
    assert page2.status_code == 200
    body2: dict[str, Any] = page2.json()
    assert len(body2["items"]) == 1
    assert body2["next_cursor"] is None
    returned_ids = {body1["items"][0]["artist_id"], body2["items"][0]["artist_id"]}
    assert returned_ids == {str(artist_a.id), str(artist_b.id)}

    # Unfollow artist_a twice (idempotent 204).
    assert (
        client.delete(f"/api/v1/artists/{artist_a.id}/follow", headers=headers).status_code == 204
    )
    assert (
        client.delete(f"/api/v1/artists/{artist_a.id}/follow", headers=headers).status_code == 204
    )

    after = client.get("/api/v1/users/me/following", headers=headers)
    assert after.status_code == 200
    assert [item["artist_id"] for item in after.json()["items"]] == [str(artist_b.id)]
