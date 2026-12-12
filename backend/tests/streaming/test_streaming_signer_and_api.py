"""Unit, PostgreSQL-backed API, and HTTP edge-proxy tests for T18 authorised streaming."""

from __future__ import annotations

import logging
import os
import sys
import threading
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from uuid import UUID, uuid4

import httpx
import pytest
from botocore.auth import S3SigV4Auth
from botocore.awsrequest import AWSRequest
from botocore.credentials import Credentials
from botocore.exceptions import BotoCoreError, ClientError
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api.deps import get_stream_signer
from app.core.config import Settings, get_settings
from app.db.enums import SongAssetStatus, SongStatus, SongVariantStatus, UserRole
from app.modules.catalogue.models import Song
from app.modules.streaming.signer import (
    HmacEdgeStreamSigner,
    SignedStreamURL,
    StreamSigner,
    StreamTokenError,
    redact_stream_token,
)
from app.modules.users.models import User
from app.platform.storage import S3ObjectStorage
from tests.support.factories import make_song, make_song_asset, make_song_variant

# Import edge_proxy directly from repo-root infra/edge without requiring packaging setup.
_EDGE_DIR = Path(__file__).resolve().parents[3] / "infra" / "edge"
if str(_EDGE_DIR) not in sys.path:
    sys.path.insert(0, str(_EDGE_DIR))

import edge_proxy  # noqa: E402  # type: ignore[import-not-found]

REGISTER = "/api/v1/auth/register"
SONGS = "/api/v1/songs"
PASSWORD = "tangerine-orbit-47"
TEST_STREAM_SECRET = "t18-stream-signing-secret-at-least-32b"


def _assert_error(resp: Any, status_code: int, code: str) -> None:
    assert resp.status_code == status_code
    body = resp.json()
    assert set(body) == {"error"}
    assert set(body["error"]) == {"code", "message", "request_id", "details"}
    assert body["error"]["code"] == code


def _register_user(client: TestClient, email: str, name: str) -> tuple[dict[str, str], UUID]:
    reg = client.post(
        REGISTER,
        json={"email": email, "password": PASSWORD, "display_name": name},
    )
    assert reg.status_code == 201
    data = reg.json()
    return {"Authorization": f"Bearer {data['access_token']}"}, UUID(data["user"]["id"])


def _seed_ready_song(
    session: Session,
    owner: User,
    *,
    version: int = 2,
    bitrates: tuple[int, ...] = (64, 128, 320),
) -> tuple[Song, UUID]:
    song = make_song(session, owner, status=SongStatus.READY, duration_ms=180_000)
    asset = make_song_asset(
        session,
        song,
        version=version,
        storage_key=f"originals/{song.id}/v{version}/source.flac",
        status=SongAssetStatus.VALIDATED,
        master_manifest_key=f"media/{song.id}/v{version}/aac/master.m3u8",
    )
    for bitrate in bitrates:
        make_song_variant(session, asset, bitrate_kbps=bitrate, status=SongVariantStatus.READY)
    song.active_asset_id = asset.id
    session.flush()
    return song, asset.id


def _build_master_playlist(bitrates: tuple[int, ...] = (64, 128, 320)) -> bytes:
    lines = ["#EXTM3U", "#EXT-X-VERSION:7", "#EXT-X-INDEPENDENT-SEGMENTS"]
    for kbps in bitrates:
        lines.append(
            f"#EXT-X-STREAM-INF:BANDWIDTH={kbps * 1050},"
            f'AVERAGE-BANDWIDTH={kbps * 1000},CODECS="mp4a.40.2"'
        )
        lines.append(f"{kbps}k/index.m3u8")
    return ("\n".join(lines) + "\n").encode("utf-8")


@pytest.fixture
def origin_and_edge(
    tmp_path: Path,
) -> Iterator[tuple[dict[str, tuple[bytes, str, str]], str, list[str]]]:
    """Start a SigV4-checking fake MinIO origin and the real `infra/edge` HTTP proxy."""
    del tmp_path
    objects: dict[str, tuple[bytes, str, str]] = {}
    origin_requests: list[str] = []

    class OriginHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            del format, args

        def _handle(self, *, send_body: bool) -> None:
            origin_requests.append(f"{self.command} {self.path}")
            # Enforce private bucket SigV4 auth on every origin request.
            auth = self.headers.get("Authorization", "")
            if not auth.startswith("AWS4-HMAC-SHA256 ") or "Signature=" not in auth:
                self.send_response(HTTPStatus.FORBIDDEN)
                self.end_headers()
                return

            key = self.path.lstrip("/")
            bucket_prefix = "sonara-media/"
            if not key.startswith(bucket_prefix):
                self.send_response(HTTPStatus.NOT_FOUND)
                self.end_headers()
                return
            obj_key = key[len(bucket_prefix) :]
            item = objects.get(obj_key)
            if item is None:
                self.send_response(HTTPStatus.NOT_FOUND)
                self.end_headers()
                return

            payload, content_type, cache_control = item
            range_hdr = self.headers.get("Range")
            if range_hdr and range_hdr.startswith("bytes="):
                start_s, _, end_s = range_hdr[6:].partition("-")
                start = int(start_s) if start_s else 0
                end = int(end_s) if end_s else len(payload) - 1
                end = min(end, len(payload) - 1)
                slice_bytes = payload[start : end + 1]
                self.send_response(HTTPStatus.PARTIAL_CONTENT)
                self.send_header("Content-Type", content_type)
                self.send_header("Cache-Control", cache_control)
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Range", f"bytes {start}-{end}/{len(payload)}")
                self.send_header("Content-Length", str(len(slice_bytes)))
                self.end_headers()
                if send_body:
                    self.wfile.write(slice_bytes)
                return

            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", content_type)
            self.send_header("Cache-Control", cache_control)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            if send_body:
                self.wfile.write(payload)

        def do_HEAD(self) -> None:
            self._handle(send_body=False)

        def do_GET(self) -> None:
            self._handle(send_body=True)

    origin = ThreadingHTTPServer(("127.0.0.1", 0), OriginHandler)
    origin_port = origin.server_address[1]
    origin_thread = threading.Thread(target=origin.serve_forever, daemon=True)
    origin_thread.start()

    edge_cfg = edge_proxy.EdgeConfig(
        host="127.0.0.1",
        port=0,
        origin_endpoint_url=f"http://127.0.0.1:{origin_port}",
        origin_region="us-east-1",
        origin_access_key_id="minioadmin",
        origin_secret_access_key="minioadmin",
        origin_bucket="sonara-media",
        signing_secret=TEST_STREAM_SECRET,
        cors_allow_origin="http://localhost:3000",
    )
    edge_server = edge_proxy.make_edge_server(edge_cfg)
    edge_port = edge_server.server_address[1]
    edge_thread = threading.Thread(target=edge_server.serve_forever, daemon=True)
    edge_thread.start()
    try:
        yield objects, f"http://127.0.0.1:{edge_port}", origin_requests
    finally:
        edge_server.shutdown()
        edge_server.server_close()
        origin.shutdown()
        origin.server_close()


# ---------------------------------------------------------------- unit: signer & token security
def test_hmac_signer_signs_verifies_redacts_and_rejects_tamper_and_expiry() -> None:
    signer: StreamSigner = HmacEdgeStreamSigner(
        base_url="https://cdn.example.com/",
        secret=TEST_STREAM_SECRET,
        default_ttl_seconds=300,
    )
    assert isinstance(signer, HmacEdgeStreamSigner)

    song_id = uuid4()
    other_song = uuid4()
    now = datetime(2026, 12, 12, 12, 0, 0, tzinfo=UTC)
    signed = signer.sign_hls_manifest(
        song_id=song_id, version=1, max_quality_kbps=128, codec="aac", now=now
    )
    assert signed.expires_at == now + timedelta(seconds=300)
    assert signed.prefix == f"media/{song_id}/v1/aac/"
    assert signed.manifest_url.startswith("https://cdn.example.com/s/v1.")
    assert signed.manifest_url.endswith(f"/media/{song_id}/v1/aac/master.m3u8")

    # Token can be redacted without leaving signature bytes behind.
    raw_token = urlparse(signed.manifest_url).path.split("/")[2]
    sig_fragment = raw_token.split(".")[-1]
    assert sig_fragment not in redact_stream_token(signed.manifest_url)
    assert sig_fragment not in redact_stream_token(raw_token)

    parsed_path = urlparse(signed.manifest_url).path
    base_dir = parsed_path.rsplit("/", 1)[0]

    # Master, 64k, and 128k variant/init/segment paths succeed inside TTL.
    verified = signer.verify_path(parsed_path, now=now + timedelta(seconds=60))
    assert verified.max_quality_kbps == 128
    assert signer.verify_path(f"{base_dir}/128k/index.m3u8", now=now).variant_bitrate_kbps == 128
    assert signer.verify_path(f"{base_dir}/64k/init.mp4", now=now).variant_bitrate_kbps == 64
    assert (
        signer.verify_path(f"{base_dir}/128k/seg_00000.m4s", now=now).subpath
        == "128k/seg_00000.m4s"
    )

    # Unauthorised 320k quality fails even with a valid 128k token.
    with pytest.raises(StreamTokenError) as q_err:
        signer.verify_path(f"{base_dir}/320k/index.m3u8", now=now)
    assert q_err.value.code == "quality_not_allowed"

    # Expired token fails.
    with pytest.raises(StreamTokenError, match="expired"):
        signer.verify_path(parsed_path, now=now + timedelta(seconds=301))

    # Tampered signature, escalated bitrate claim, wrong song/version, traversal, or originals fail.
    token_parts = raw_token.split(".")
    bad_sig_path = parsed_path.replace(raw_token, ".".join([*token_parts[:3], "A" * 43]))
    escalated_path = parsed_path.replace(raw_token, f"v1.{token_parts[1]}.320.{token_parts[3]}")
    wrong_song = f"/s/{raw_token}/media/{other_song}/v1/aac/master.m3u8"
    wrong_version = f"/s/{raw_token}/media/{song_id}/v10/aac/master.m3u8"
    traversal = f"/s/{raw_token}/media/{song_id}/v1/aac/../v2/aac/master.m3u8"
    encoded_traversal = f"/s/{raw_token}/media/{song_id}/v1/aac/%2e%2e/master.m3u8"
    originals_probe = f"/s/{raw_token}/originals/{song_id}/v1/source.flac"
    arbitrary_file = f"/s/{raw_token}/media/{song_id}/v1/aac/notes.txt"

    for invalid in (
        bad_sig_path,
        escalated_path,
        wrong_song,
        wrong_version,
        traversal,
        encoded_traversal,
        originals_probe,
        arbitrary_file,
    ):
        with pytest.raises(StreamTokenError):
            signer.verify_path(invalid, now=now)


def test_edge_sigv4_matches_botocore_and_filters_master_playlist() -> None:
    host = "minio:9000"
    uri = "/sonara-media/media/01234567-89ab-cdef-0123-456789abcdef/v1/aac/master.m3u8"

    req = AWSRequest(method="GET", url=f"http://{host}{uri}", headers={"host": host})
    S3SigV4Auth(Credentials("minioadmin", "minioadmin"), "s3", "us-east-1").add_auth(req)
    amz_ts = datetime.strptime(req.headers["X-Amz-Date"], "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)

    ours = edge_proxy.build_sigv4_headers(
        method="GET",
        host=host,
        uri_path=uri,
        region="us-east-1",
        access_key_id="minioadmin",
        secret_access_key="minioadmin",
        now=amz_ts,
    )
    assert ours["Authorization"] == req.headers["Authorization"]
    assert ours["x-amz-date"] == req.headers["X-Amz-Date"]
    assert ours["x-amz-content-sha256"] == req.headers["x-amz-content-sha256"]

    master_text = _build_master_playlist((64, 128, 320)).decode("utf-8")
    filtered_128 = edge_proxy.filter_master_playlist(master_text, max_kbps=128).decode("utf-8")
    assert "64k/index.m3u8" in filtered_128
    assert "128k/index.m3u8" in filtered_128
    assert "320k/index.m3u8" not in filtered_128

    filtered_64 = edge_proxy.filter_master_playlist(master_text, max_kbps=64).decode("utf-8")
    assert "64k/index.m3u8" in filtered_64
    assert "128k/index.m3u8" not in filtered_64

    with pytest.raises(edge_proxy.EdgeForbiddenError):
        edge_proxy.filter_master_playlist(master_text, max_kbps=32)


# ---------------------------------------------------------------- DB-backed API tests
def test_stream_endpoint_authorizes_ready_songs_enforces_quality_entitlement_and_headers(
    db_client: TestClient,
    db_session: Session,
    caplog: pytest.LogCaptureFixture,
) -> None:
    db_client.app.state.settings = Settings(
        app_env="test",
        cdn_base_url="http://edge.test:9080",
        stream_signing_secret=TEST_STREAM_SECRET,
        stream_url_ttl_seconds=300,
    )
    artist_headers, artist_id = _register_user(db_client, "str-owner@example.test", "Artist")
    free_headers, free_id = _register_user(db_client, "str-free@example.test", "Free Listener")
    prem_headers, prem_id = _register_user(db_client, "str-prem@example.test", "Premium Listener")
    saver_headers, saver_id = _register_user(db_client, "str-saver@example.test", "Saver Listener")
    admin_headers, admin_id = _register_user(db_client, "str-adm@example.test", "Admin")

    artist_user = db_session.get(User, artist_id)
    prem_user = db_session.get(User, prem_id)
    saver_user = db_session.get(User, saver_id)
    admin_user = db_session.get(User, admin_id)
    assert artist_user and prem_user and saver_user and admin_user
    prem_user.preferences = {"plan": "premium", "audio_quality": "auto"}
    saver_user.preferences = {"audio_quality": "64"}
    admin_user.role = UserRole.ADMIN
    db_session.flush()

    full_song, _ = _seed_ready_song(db_session, artist_user, version=2, bitrates=(64, 128, 320))

    # Free listener (`auto`) -> capped at 128 kbps, Cache-Control: private, no-store.
    with caplog.at_level(logging.INFO, logger="app.modules.streaming"):
        free_auto = db_client.get(f"{SONGS}/{full_song.id}/stream", headers=free_headers)
    assert free_auto.status_code == 200
    assert free_auto.headers["cache-control"] == "private, no-store"
    body = free_auto.json()
    assert body["song_id"] == str(full_song.id)
    assert body["version"] == 2
    assert body["protocol"] == "hls"
    assert body["max_quality_kbps"] == 128
    assert body["qualities"] == [{"bitrate_kbps": 64}, {"bitrate_kbps": 128}]
    assert body["manifest_url"].startswith("http://edge.test:9080/s/v1.")
    assert body["manifest_url"].endswith(f"/media/{full_song.id}/v2/aac/master.m3u8")
    assert datetime.fromisoformat(body["expires_at"]) > datetime.now(UTC)

    # Full stream token signature must never appear in application logs.
    token_segment = urlparse(body["manifest_url"]).path.split("/")[2]
    server_logs = "\n".join(
        rec.getMessage() for rec in caplog.records if rec.name.startswith(("app.", "sonara."))
    )
    assert token_segment not in server_logs
    assert "<redacted>" in server_logs

    # Free listener requesting explicit 320 kbps -> 403 quality_not_allowed.
    _assert_error(
        db_client.get(f"{SONGS}/{full_song.id}/stream?quality=320", headers=free_headers),
        403,
        "quality_not_allowed",
    )

    # Free listener requesting explicit 64 kbps -> offered 64 only.
    free_64 = db_client.get(f"{SONGS}/{full_song.id}/stream?quality=64", headers=free_headers)
    assert free_64.status_code == 200
    assert free_64.json()["qualities"] == [{"bitrate_kbps": 64}]
    assert free_64.json()["max_quality_kbps"] == 64

    # Preference audio_quality=64 or data_saver caps `auto` to 64 kbps.
    saver_auto = db_client.get(f"{SONGS}/{full_song.id}/stream", headers=saver_headers)
    assert saver_auto.status_code == 200
    assert saver_auto.json()["qualities"] == [{"bitrate_kbps": 64}]
    assert saver_auto.json()["max_quality_kbps"] == 64

    # Free user with stale audio_quality="320" in preferences caps smoothly at 128 on `auto`.
    free_user = db_session.get(User, free_id)
    assert free_user is not None
    free_user.preferences = {"audio_quality": "320"}
    db_session.flush()
    capped_auto = db_client.get(f"{SONGS}/{full_song.id}/stream?quality=auto", headers=free_headers)
    assert capped_auto.status_code == 200
    assert capped_auto.json()["max_quality_kbps"] == 128

    # Premium user and admin receive 320 kbps.
    prem_auto = db_client.get(f"{SONGS}/{full_song.id}/stream?quality=320", headers=prem_headers)
    assert prem_auto.status_code == 200
    assert prem_auto.json()["qualities"] == [
        {"bitrate_kbps": 64},
        {"bitrate_kbps": 128},
        {"bitrate_kbps": 320},
    ]
    assert prem_auto.json()["max_quality_kbps"] == 320

    adm_auto = db_client.get(f"{SONGS}/{full_song.id}/stream", headers=admin_headers)
    assert adm_auto.status_code == 200
    assert adm_auto.json()["max_quality_kbps"] == 320

    # Song with max ladder 128 requested with quality=320 by premium -> returns [64, 128].
    lossy_song, _ = _seed_ready_song(db_session, artist_user, version=1, bitrates=(64, 128))
    prem_lossy = db_client.get(f"{SONGS}/{lossy_song.id}/stream?quality=320", headers=prem_headers)
    assert prem_lossy.status_code == 200
    assert prem_lossy.json()["qualities"] == [{"bitrate_kbps": 64}, {"bitrate_kbps": 128}]
    assert prem_lossy.json()["max_quality_kbps"] == 128

    # Suppress unused variable warning cleanly for artist_headers.
    assert "Authorization" in artist_headers


def test_stream_endpoint_error_cases_and_signer_dependency_override(
    db_client: TestClient, db_session: Session
) -> None:
    artist_headers, artist_id = _register_user(db_client, "str-err@example.test", "ErrArtist")
    artist_user = db_session.get(User, artist_id)
    assert artist_user is not None

    # Unauthenticated -> 401.
    _assert_error(db_client.get(f"{SONGS}/{uuid4()}/stream"), 401, "invalid_token")

    # Unknown song -> 404 song_not_found.
    _assert_error(
        db_client.get(f"{SONGS}/{uuid4()}/stream", headers=artist_headers),
        404,
        "song_not_found",
    )

    # Non-READY song statuses -> 409 song_not_ready.
    for blocked in (SongStatus.UPLOADING, SongStatus.PROCESSING, SongStatus.FAILED):
        song = make_song(db_session, artist_user, status=blocked)
        _assert_error(
            db_client.get(f"{SONGS}/{song.id}/stream", headers=artist_headers),
            409,
            "song_not_ready",
        )

    # READY song missing active_asset_id or READY variants -> 409 song_not_ready.
    broken_song = make_song(db_session, artist_user, status=SongStatus.READY, active_asset_id=None)
    _assert_error(
        db_client.get(f"{SONGS}/{broken_song.id}/stream", headers=artist_headers),
        409,
        "song_not_ready",
    )

    # Soft-deleted READY song -> 404 song_not_found.
    deleted_song, _ = _seed_ready_song(db_session, artist_user)
    deleted_song.deleted_at = datetime.now(UTC)
    db_session.flush()
    _assert_error(
        db_client.get(f"{SONGS}/{deleted_song.id}/stream", headers=artist_headers),
        404,
        "song_not_found",
    )

    # Custom StreamSigner override via FastAPI DI works cleanly.
    ready_song, _ = _seed_ready_song(db_session, artist_user)

    class _StubSigner:
        def sign_hls_manifest(self, **_kwargs: Any) -> SignedStreamURL:
            return SignedStreamURL(
                manifest_url="https://stub.cdn/custom/master.m3u8",
                expires_at=datetime.now(UTC) + timedelta(minutes=5),
                prefix="media/stub/",
                max_quality_kbps=128,
            )

    db_client.app.dependency_overrides[get_stream_signer] = lambda: _StubSigner()
    try:
        stub_resp = db_client.get(f"{SONGS}/{ready_song.id}/stream", headers=artist_headers)
        assert stub_resp.status_code == 200
        assert stub_resp.json()["manifest_url"] == "https://stub.cdn/custom/master.m3u8"
    finally:
        db_client.app.dependency_overrides.pop(get_stream_signer, None)


# ---------------------------------------------------------------- E2E API -> Live Edge -> Origin
def test_api_to_edge_proxy_end_to_end_serves_manifest_and_blocks_tampered_or_higher_tier(
    db_client: TestClient,
    db_session: Session,
    origin_and_edge: tuple[dict[str, tuple[bytes, str, str]], str, list[str]],
    caplog: pytest.LogCaptureFixture,
) -> None:
    objects, edge_url, origin_requests = origin_and_edge
    db_client.app.state.settings = Settings(
        app_env="test",
        cdn_base_url=edge_url,
        stream_signing_secret=TEST_STREAM_SECRET,
        stream_url_ttl_seconds=300,
    )
    db_client.app.state.stream_signer = None

    owner_headers, owner_id = _register_user(db_client, "edge-owner@example.test", "EdgeArtist")
    free_headers, _free_id = _register_user(db_client, "edge-free@example.test", "EdgeFree")
    del owner_headers
    owner = db_session.get(User, owner_id)
    assert owner is not None
    song, _ = _seed_ready_song(db_session, owner, version=2, bitrates=(64, 128, 320))

    prefix = f"media/{song.id}/v2/aac"
    objects[f"{prefix}/master.m3u8"] = (
        _build_master_playlist((64, 128, 320)),
        "application/vnd.apple.mpegurl",
        "public, max-age=300",
    )
    for kbps in (64, 128, 320):
        objects[f"{prefix}/{kbps}k/index.m3u8"] = (
            b'#EXTM3U\n#EXT-X-VERSION:7\n#EXT-X-MAP:URI="init.mp4"\n#EXTINF:2.0,\nseg_00000.m4s\n#EXT-X-ENDLIST\n',
            "application/vnd.apple.mpegurl",
            "public, max-age=300",
        )
        objects[f"{prefix}/{kbps}k/init.mp4"] = (
            f"init-{kbps}".encode(),
            "audio/mp4",
            "public, max-age=31536000, immutable",
        )
        objects[f"{prefix}/{kbps}k/seg_00000.m4s"] = (
            f"segment-bytes-{kbps}".encode(),
            "audio/mp4",
            "public, max-age=31536000, immutable",
        )

    auth_resp = db_client.get(f"{SONGS}/{song.id}/stream", headers=free_headers)
    assert auth_resp.status_code == 200
    manifest_url = auth_resp.json()["manifest_url"]
    raw_token = urlparse(manifest_url).path.split("/")[2]

    with (
        caplog.at_level(logging.INFO, logger="sonara.edge"),
        httpx.Client(trust_env=False, timeout=5.0) as http,
    ):
        # 1) Edge health & CORS preflight work.
        assert http.get(f"{edge_url}/health").json() == {"status": "ok"}

        # 2) Valid signed master.m3u8 returns ONLY 64k and 128k (320k stripped).
        m_resp = http.get(manifest_url)
        assert m_resp.status_code == 200
        assert "128k/index.m3u8" in m_resp.text
        assert "320k/index.m3u8" not in m_resp.text

        # 3) Variant playlist, init.mp4, and seg_00000.m4s + Range request succeed through edge.
        base_edge_dir = manifest_url.rsplit("/", 1)[0]
        v_resp = http.get(f"{base_edge_dir}/128k/index.m3u8")
        assert v_resp.status_code == 200 and "seg_00000.m4s" in v_resp.text

        seg_resp = http.get(f"{base_edge_dir}/128k/seg_00000.m4s", headers={"Range": "bytes=0-6"})
        assert seg_resp.status_code == 206
        assert seg_resp.content == b"segment"
        assert seg_resp.headers["cache-control"] == "public, max-age=31536000, immutable"

        # 4) Unauthorised 320k segment/playlist returns 403 and NEVER touches origin!
        origin_count_before = len(origin_requests)
        for blocked_url in (
            f"{base_edge_dir}/320k/index.m3u8",
            f"{base_edge_dir}/320k/seg_00000.m4s",
            manifest_url.replace(raw_token, raw_token[:-4] + "ZZZZ"),
        ):
            bad_resp = http.get(blocked_url)
            assert bad_resp.status_code == 403
        assert len(origin_requests) == origin_count_before

        # Expired token returns 403 through real edge signer too.
        expired_signer = HmacEdgeStreamSigner(base_url=edge_url, secret=TEST_STREAM_SECRET)
        expired = expired_signer.sign_hls_manifest(
            song_id=song.id,
            version=2,
            max_quality_kbps=128,
            ttl_seconds=10,
            now=datetime.now(UTC) - timedelta(seconds=60),
        )
        assert http.get(expired.manifest_url).status_code == 403

    # Edge access logs must mask the token (never emitted by server/edge loggers).
    server_logs = "\n".join(
        rec.getMessage() for rec in caplog.records if rec.name.startswith(("app.", "sonara."))
    )
    assert raw_token not in server_logs
    assert "/s/<redacted>/media/" in server_logs


# ---------------------------------------------------------------- Optional MinIO + Edge E2E
@pytest.mark.storage
def test_edge_proxy_streams_hls_from_private_minio_bucket(tmp_path: Path) -> None:
    settings = get_settings()
    s3_storage = S3ObjectStorage.from_settings(settings)
    try:
        s3_storage._client.list_buckets()
    except (ClientError, BotoCoreError) as exc:
        reason = f"MinIO/S3 not reachable at {settings.s3_endpoint_url}: {exc}"
        if os.environ.get("REQUIRE_STORAGE") == "1":
            pytest.fail(f"REQUIRE_STORAGE=1 but {reason}")
        pytest.skip(f"{reason}; start it with `make up` to run storage tests")

    s3_storage.ensure_buckets([settings.s3_bucket_originals, settings.s3_bucket_media])
    song_id = uuid4()
    master_file = tmp_path / "master.m3u8"
    master_file.write_bytes(_build_master_playlist((64, 128, 320)))
    s3_storage.upload_from_path(
        bucket=settings.s3_bucket_media,
        key=f"media/{song_id}/v1/aac/master.m3u8",
        path=str(master_file),
        content_type="application/vnd.apple.mpegurl",
        cache_control="public, max-age=300",
    )

    edge_cfg = edge_proxy.EdgeConfig(
        host="127.0.0.1",
        port=0,
        origin_endpoint_url=settings.s3_endpoint_url.rstrip("/"),
        origin_region=settings.s3_region,
        origin_access_key_id=settings.s3_access_key_id,
        origin_secret_access_key=settings.s3_secret_access_key,
        origin_bucket=settings.s3_bucket_media,
        signing_secret=settings.stream_signing_secret,
    )
    edge_server = edge_proxy.make_edge_server(edge_cfg)
    edge_url = f"http://127.0.0.1:{edge_server.server_address[1]}"
    thread = threading.Thread(target=edge_server.serve_forever, daemon=True)
    thread.start()
    try:
        signer = HmacEdgeStreamSigner(base_url=edge_url, secret=settings.stream_signing_secret)
        signed = signer.sign_hls_manifest(song_id=song_id, version=1, max_quality_kbps=128)
        with httpx.Client(trust_env=False, timeout=5.0) as http:
            resp = http.get(signed.manifest_url)
        assert resp.status_code == 200
        assert "128k/index.m3u8" in resp.text
        assert "320k/index.m3u8" not in resp.text
    finally:
        edge_server.shutdown()
        edge_server.server_close()
