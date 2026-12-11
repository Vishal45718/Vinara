"""Artist profile API and service tests against real PostgreSQL."""

from __future__ import annotations

from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError, PermissionDeniedError
from app.db.enums import UserRole
from app.modules.artists.models import Artist
from app.modules.artists.repository import ArtistRepository
from app.modules.artists.schemas import ArtistCreate, ArtistUpdate
from app.modules.artists.service import ArtistService
from app.modules.users.models import User
from app.modules.users.service import UserService
from tests.support.factories import make_user

REGISTER = "/api/v1/auth/register"
USERS_ME = "/api/v1/users/me"
ARTISTS_ME = "/api/v1/artists/me"
ARTISTS = "/api/v1/artists"
PASSWORD = "tangerine-orbit-47"


def register_and_headers(
    client: TestClient, email: str, display_name: str = "User"
) -> dict[str, str]:
    response = client.post(
        REGISTER,
        json={"email": email, "password": PASSWORD, "display_name": display_name},
    )
    assert response.status_code == 201
    token = response.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def assert_envelope(body: dict[str, Any], code: str) -> None:
    assert set(body) == {"error"}
    assert set(body["error"]) == {"code", "message", "request_id", "details"}
    assert body["error"]["code"] == code


# ---------------------------------------------------------------- POST /artists/me
def test_create_artist_profile_promotes_listener_and_returns_owner_fields(
    db_client: TestClient, db_session: Session
) -> None:
    headers = register_and_headers(db_client, "nova@example.test", "Nova")

    response = db_client.post(
        ARTISTS_ME,
        headers=headers,
        json={
            "name": "Nova Sound",
            "bio": "Ambient electronics",
            "avatar_key": "images/artists/nova/avatar.jpg",
        },
    )
    assert response.status_code == 201
    body = response.json()
    assert body["name"] == "Nova Sound"
    assert body["slug"] == "nova-sound"
    assert body["bio"] == "Ambient electronics"
    assert body["avatar_key"] == "images/artists/nova/avatar.jpg"
    assert body["is_verified"] is False
    assert set(body) == {
        "id",
        "owner_user_id",
        "name",
        "slug",
        "bio",
        "avatar_key",
        "is_verified",
        "created_at",
        "updated_at",
    }

    # Same access token now sees role='artist' on GET /users/me because auth loads current DB role.
    me = db_client.get(USERS_ME, headers=headers)
    assert me.status_code == 200
    assert me.json()["role"] == "artist"

    stored_user = db_session.scalars(select(User)).one()
    assert stored_user.role is UserRole.ARTIST


def test_create_artist_profile_preserves_admin_role(
    db_client: TestClient, db_session: Session
) -> None:
    headers = register_and_headers(db_client, "admin@example.test", "Admin")
    user = db_session.scalars(select(User)).one()
    user.role = UserRole.ADMIN
    db_session.flush()

    response = db_client.post(ARTISTS_ME, headers=headers, json={"name": "Admin Project"})
    assert response.status_code == 201
    db_session.refresh(user)
    assert user.role is UserRole.ADMIN


def test_create_artist_profile_requires_authentication(db_client: TestClient) -> None:
    response = db_client.post(ARTISTS_ME, json={"name": "Anon"})
    assert response.status_code == 401
    assert_envelope(response.json(), "invalid_token")


def test_duplicate_artist_profile_returns_409(db_client: TestClient) -> None:
    headers = register_and_headers(db_client, "dup@example.test")
    assert db_client.post(ARTISTS_ME, headers=headers, json={"name": "First"}).status_code == 201

    second = db_client.post(ARTISTS_ME, headers=headers, json={"name": "Second"})
    assert second.status_code == 409
    assert_envelope(second.json(), "artist_profile_exists")


def test_concurrent_duplicate_profile_race_returns_409_and_session_stays_usable(
    db_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = register_and_headers(db_client, "race@example.test")
    assert db_client.post(ARTISTS_ME, headers=headers, json={"name": "First"}).status_code == 201

    monkeypatch.setattr(ArtistRepository, "get_by_owner", lambda _self, _uid: None)
    second = db_client.post(ARTISTS_ME, headers=headers, json={"name": "Second"})
    assert second.status_code == 409
    assert_envelope(second.json(), "artist_profile_exists")
    monkeypatch.undo()

    me = db_client.get(ARTISTS_ME, headers=headers)
    assert me.status_code == 200
    assert me.json()["name"] == "First"


def test_slug_collisions_across_users_are_resolved_deterministically(
    db_client: TestClient,
) -> None:
    h1 = register_and_headers(db_client, "a1@example.test")
    h2 = register_and_headers(db_client, "a2@example.test")
    h3 = register_and_headers(db_client, "a3@example.test")

    r1 = db_client.post(ARTISTS_ME, headers=h1, json={"name": "Aurora"})
    r2 = db_client.post(ARTISTS_ME, headers=h2, json={"name": "Aurora"})
    r3 = db_client.post(ARTISTS_ME, headers=h3, json={"name": "Aurora!!"})
    assert r1.status_code == r2.status_code == r3.status_code == 201
    assert r1.json()["slug"] == "aurora"
    assert r2.json()["slug"] == "aurora-2"
    assert r3.json()["slug"] == "aurora-3"


def test_concurrent_slug_race_retries_deterministically(
    db_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    h1 = register_and_headers(db_client, "s1@example.test")
    h2 = register_and_headers(db_client, "s2@example.test")
    assert db_client.post(ARTISTS_ME, headers=h1, json={"name": "Pulse"}).status_code == 201

    # Simulate a stale prefix lookup that missed "pulse" on the first attempt.
    original = ArtistRepository.get_slugs_with_prefix
    calls = {"n": 0}

    def stale_first(self: ArtistRepository, base_slug: str) -> set[str]:
        calls["n"] += 1
        if calls["n"] == 1:
            return set()
        return original(self, base_slug)

    monkeypatch.setattr(ArtistRepository, "get_slugs_with_prefix", stale_first)
    r2 = db_client.post(ARTISTS_ME, headers=h2, json={"name": "Pulse"})
    assert r2.status_code == 201
    assert r2.json()["slug"] == "pulse-2"


@pytest.mark.parametrize(
    "bad_body",
    [
        {},
        {"name": "   "},
        {"name": "Valid", "is_verified": True},
        {"name": "Valid", "slug": "hijack"},
        {"name": "Valid", "avatar_key": "../secret"},
    ],
)
def test_create_artist_invalid_payload_returns_422(
    db_client: TestClient, bad_body: dict[str, Any]
) -> None:
    headers = register_and_headers(db_client, "bad@example.test")
    response = db_client.post(ARTISTS_ME, headers=headers, json=bad_body)
    assert response.status_code == 422


# ---------------------------------------------------------------- GET/PATCH /artists/me
def test_listener_cannot_read_or_edit_artists_me(db_client: TestClient) -> None:
    headers = register_and_headers(db_client, "listener@example.test")
    get_resp = db_client.get(ARTISTS_ME, headers=headers)
    patch_resp = db_client.patch(ARTISTS_ME, headers=headers, json={"name": "New"})
    assert get_resp.status_code == patch_resp.status_code == 403
    assert_envelope(get_resp.json(), "forbidden")
    assert_envelope(patch_resp.json(), "forbidden")


def test_admin_without_profile_gets_404_on_artists_me(
    db_client: TestClient, db_session: Session
) -> None:
    headers = register_and_headers(db_client, "noprofile-admin@example.test")
    user = db_session.scalars(select(User)).one()
    user.role = UserRole.ADMIN
    db_session.flush()

    resp = db_client.get(ARTISTS_ME, headers=headers)
    assert resp.status_code == 404
    assert_envelope(resp.json(), "artist_not_found")


def test_artists_me_get_and_partial_patch(db_client: TestClient) -> None:
    headers = register_and_headers(db_client, "edit@example.test")
    created = db_client.post(
        ARTISTS_ME,
        headers=headers,
        json={"name": "Solaris", "bio": "Initial bio", "avatar_key": "images/artists/1/a.jpg"},
    ).json()

    fetched = db_client.get(ARTISTS_ME, headers=headers)
    assert fetched.status_code == 200
    assert fetched.json()["id"] == created["id"]

    # Partial update changes only name; slug and untouched fields stay intact.
    renamed = db_client.patch(ARTISTS_ME, headers=headers, json={"name": "Solaris II"})
    assert renamed.status_code == 200
    assert renamed.json()["name"] == "Solaris II"
    assert renamed.json()["slug"] == "solaris"
    assert renamed.json()["bio"] == "Initial bio"
    assert renamed.json()["avatar_key"] == "images/artists/1/a.jpg"

    # Explicit null clears nullable fields.
    cleared = db_client.patch(ARTISTS_ME, headers=headers, json={"bio": None, "avatar_key": None})
    assert cleared.status_code == 200
    assert cleared.json()["bio"] is None
    assert cleared.json()["avatar_key"] is None


def test_patch_artist_rejects_null_name_and_immutable_fields(db_client: TestClient) -> None:
    headers = register_and_headers(db_client, "patchbad@example.test")
    assert db_client.post(ARTISTS_ME, headers=headers, json={"name": "Echo"}).status_code == 201

    assert db_client.patch(ARTISTS_ME, headers=headers, json={"name": None}).status_code == 422
    assert (
        db_client.patch(ARTISTS_ME, headers=headers, json={"is_verified": True}).status_code == 422
    )


def test_patch_artists_me_never_touches_another_artists_profile(db_client: TestClient) -> None:
    h_a = register_and_headers(db_client, "artist-a@example.test")
    h_b = register_and_headers(db_client, "artist-b@example.test")
    a = db_client.post(ARTISTS_ME, headers=h_a, json={"name": "Artist A"}).json()
    db_client.post(ARTISTS_ME, headers=h_b, json={"name": "Artist B"})

    db_client.patch(ARTISTS_ME, headers=h_b, json={"name": "Artist B Updated"})
    a_after = db_client.get(f"{ARTISTS}/{a['id']}").json()
    assert a_after["name"] == "Artist A"


# ---------------------------------------------------------------- GET /artists/{artist_id}
def test_public_get_artist_hides_private_fields(db_client: TestClient) -> None:
    headers = register_and_headers(db_client, "public@example.test")
    created = db_client.post(
        ARTISTS_ME,
        headers=headers,
        json={"name": "Horizon", "bio": "Synthwave", "avatar_key": "images/artists/h/a.jpg"},
    ).json()

    public = db_client.get(f"{ARTISTS}/{created['id']}")
    assert public.status_code == 200
    body = public.json()
    assert body == {
        "id": created["id"],
        "name": "Horizon",
        "slug": "horizon",
        "bio": "Synthwave",
        "avatar_url": None,
        "followers": 0,
        "is_followed": False,
        "is_verified": False,
    }
    assert "owner_user_id" not in body
    assert "avatar_key" not in body
    assert "created_at" not in body
    assert "updated_at" not in body


def test_public_get_unknown_artist_returns_404(db_client: TestClient) -> None:
    response = db_client.get(f"{ARTISTS}/{uuid4()}")
    assert response.status_code == 404
    assert_envelope(response.json(), "artist_not_found")


# ---------------------------------------------------------------- service unit / DB checks
def test_service_get_owned_by_and_non_owner_edit_rejected(db_session: Session) -> None:
    owner = make_user(db_session)
    other = make_user(db_session)
    service = ArtistService(db_session)

    assert service.get_owned_by(owner.id) is None
    created = service.create_profile(owner.id, ArtistCreate(name="Vega"))
    assert isinstance(created, Artist)
    assert service.get_owned_by(owner.id) == created

    with pytest.raises(PermissionDeniedError):
        service.update_profile(UUID(str(created.id)), other.id, ArtistUpdate(name="Stolen"))


def test_user_service_promote_unknown_user_raises_not_found(db_session: Session) -> None:
    with pytest.raises(NotFoundError) as info:
        UserService(db_session).promote_to_artist(uuid4(), commit=False)
    assert info.value.code == "user_not_found"
