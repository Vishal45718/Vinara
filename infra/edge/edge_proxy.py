"""Local CDN edge validation proxy for HMAC prefix-token streams and private MinIO."""

from __future__ import annotations

import base64
import hashlib
import hmac
import http.client
import json
import logging
import os
import re
import signal
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import quote, unquote, urlparse

logger = logging.getLogger("sonara.edge")

STREAM_TOKEN_VERSION = "v1"  # noqa: S105
_EMPTY_SHA256 = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
_SIG_TOKEN_URL_RE = re.compile(r"(/s/)([^/?#]+)")
_MEDIA_KEY_RE = re.compile(
    r"^media/([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})"
    r"/v([1-9][0-9]*)/(aac|opus)"
    r"/(master\.m3u8|([1-9][0-9]*)k/(index\.m3u8|init\.mp4|seg_[0-9]{5}\.m4s))$"
)
_URI_BITRATE_RE = re.compile(r"^([1-9][0-9]*)k/")
_CHUNK_SIZE = 65_536


class EdgeForbiddenError(Exception):
    """Raised when an edge stream request fails authentication, expiry, or quality checks."""

    def __init__(self, message: str, *, code: str = "forbidden") -> None:
        self.message = message
        self.code = code
        super().__init__(message)


@dataclass(frozen=True)
class EdgeVerifiedPath:
    song_id: str
    version: int
    codec: str
    media_key: str
    subpath: str
    variant_bitrate_kbps: int | None
    max_quality_kbps: int
    expires_at: int


@dataclass(frozen=True)
class EdgeConfig:
    host: str = "0.0.0.0"  # noqa: S104
    port: int = 9080
    origin_endpoint_url: str = "http://localhost:9000"
    origin_region: str = "us-east-1"
    origin_access_key_id: str = ""
    origin_secret_access_key: str = ""
    origin_bucket: str = "sonara-media"
    signing_secret: str = "change-me-stream-secret-local-only"  # noqa: S105
    previous_signing_secrets: tuple[str, ...] = ()
    cors_allow_origin: str = "http://localhost:3000"
    origin_timeout_seconds: float = 10.0

    @classmethod
    def from_env(cls) -> EdgeConfig:
        raw_cors = os.environ.get("EDGE_CORS_ALLOW_ORIGIN", "http://localhost:3000")
        first_origin = raw_cors.split(",", 1)[0].strip() or "*"
        return cls(
            host=os.environ.get("EDGE_HOST", "0.0.0.0"),  # noqa: S104
            port=int(os.environ.get("EDGE_PORT", "9080")),
            origin_endpoint_url=os.environ.get("S3_ENDPOINT_URL", "http://localhost:9000").rstrip(
                "/"
            ),
            origin_region=os.environ.get("S3_REGION", "us-east-1"),
            origin_access_key_id=os.environ.get("S3_ACCESS_KEY_ID", ""),
            origin_secret_access_key=os.environ.get("S3_SECRET_ACCESS_KEY", ""),
            origin_bucket=os.environ.get("S3_BUCKET_MEDIA", "sonara-media"),
            signing_secret=os.environ.get(
                "STREAM_SIGNING_SECRET", "change-me-stream-secret-local-only"
            ),
            previous_signing_secrets=tuple(
                item.strip()
                for item in os.environ.get("STREAM_PREVIOUS_SIGNING_SECRETS", "").split(",")
                if item.strip()
            ),
            cors_allow_origin=first_origin,
            origin_timeout_seconds=float(os.environ.get("EDGE_ORIGIN_TIMEOUT_SECONDS", "10.0")),
        )


def redact_edge_path(raw_path: str) -> str:
    """Mask signed token path components before logging."""
    return _SIG_TOKEN_URL_RE.sub(r"\1<redacted>", raw_path)


def verify_stream_path(
    raw_path: str,
    *,
    secret: str | Sequence[str],
    now_ts: int | None = None,
) -> EdgeVerifiedPath:
    """Validate `/s/<token>/media/<song_id>/v<ver>/<codec>/...` against HMAC, expiry, and cap."""
    secrets = (secret,) if isinstance(secret, str) else tuple(s for s in secret if s)
    if not secrets:
        raise EdgeForbiddenError(
            "Stream signing secret is not configured.", code="invalid_stream_token"
        )
    parsed_path = urlparse(raw_path).path
    if (
        not parsed_path
        or "\\" in parsed_path
        or ".." in parsed_path
        or any(ord(ch) < 32 or ch.isspace() for ch in parsed_path)
    ):
        raise EdgeForbiddenError("Invalid stream path.", code="invalid_stream_token")

    decoded = unquote(parsed_path)
    if (
        "\\" in decoded
        or ".." in decoded
        or "//" in decoded
        or any(ord(ch) < 32 or ch.isspace() for ch in decoded)
    ):
        raise EdgeForbiddenError("Invalid stream path.", code="invalid_stream_token")

    if not decoded.startswith("/s/"):
        raise EdgeForbiddenError("Missing stream token prefix.", code="invalid_stream_token")

    token, sep, media_key = decoded[3:].partition("/")
    if not sep or not token or not media_key:
        raise EdgeForbiddenError("Malformed stream path.", code="invalid_stream_token")

    match = _MEDIA_KEY_RE.fullmatch(media_key)
    if match is None:
        raise EdgeForbiddenError("Disallowed stream resource path.", code="invalid_stream_token")

    song_id, version_str, codec, subpath, variant_kbps_str, _file = match.groups()
    version = int(version_str)
    variant_kbps = int(variant_kbps_str) if variant_kbps_str is not None else None

    parts = token.split(".")
    if len(parts) != 4:
        raise EdgeForbiddenError("Malformed stream token.", code="invalid_stream_token")
    tok_ver, exp_raw, max_kbps_raw, sig = parts
    if tok_ver != STREAM_TOKEN_VERSION or not sig:
        raise EdgeForbiddenError("Unsupported stream token version.", code="invalid_stream_token")

    try:
        exp_ts = int(exp_raw)
        max_kbps = int(max_kbps_raw)
    except ValueError as exc:
        raise EdgeForbiddenError(
            "Invalid stream token metadata.", code="invalid_stream_token"
        ) from exc
    if exp_ts <= 0 or max_kbps <= 0:
        raise EdgeForbiddenError("Invalid stream token claims.", code="invalid_stream_token")

    prefix = f"media/{song_id}/v{version}/{codec}/"
    payload = f"{STREAM_TOKEN_VERSION}|{exp_ts}|{max_kbps}|{prefix}".encode()
    if not any(
        hmac.compare_digest(
            sig,
            base64.urlsafe_b64encode(
                hmac.new(key.encode("utf-8"), payload, hashlib.sha256).digest()
            )
            .rstrip(b"=")
            .decode("ascii"),
        )
        for key in secrets
    ):
        raise EdgeForbiddenError("Invalid stream signature.", code="invalid_stream_token")

    current_ts = int(datetime.now(UTC).timestamp()) if now_ts is None else now_ts
    if current_ts > exp_ts:
        raise EdgeForbiddenError("Stream token has expired.", code="invalid_stream_token")

    if variant_kbps is not None and variant_kbps > max_kbps:
        raise EdgeForbiddenError(
            "Requested streaming quality exceeds entitlement.",
            code="quality_not_allowed",
        )

    return EdgeVerifiedPath(
        song_id=song_id,
        version=version,
        codec=codec,
        media_key=media_key,
        subpath=subpath,
        variant_bitrate_kbps=variant_kbps,
        max_quality_kbps=max_kbps,
        expires_at=exp_ts,
    )


def filter_master_playlist(master_text: str, *, max_kbps: int) -> bytes:
    """Strip rendition entries above `max_kbps` so restricted tiers stay hidden."""
    lines = master_text.splitlines()
    header_lines: list[str] = []
    kept_entries: list[tuple[str, str]] = []

    idx = 0
    while idx < len(lines):
        line = lines[idx].strip()
        if not line:
            idx += 1
            continue
        if line.startswith("#EXT-X-STREAM-INF:"):
            if idx + 1 >= len(lines):
                idx += 1
                continue
            uri = lines[idx + 1].strip()
            uri_match = _URI_BITRATE_RE.match(uri)
            if uri_match is not None and int(uri_match.group(1)) <= max_kbps:
                kept_entries.append((line, uri))
            idx += 2
            continue
        if line.startswith("#") and not kept_entries:
            header_lines.append(line)
        idx += 1

    if not kept_entries:
        raise EdgeForbiddenError(
            "No entitled streaming quality is available for this track.",
            code="quality_not_allowed",
        )

    if not header_lines:
        header_lines = ["#EXTM3U", "#EXT-X-VERSION:7", "#EXT-X-INDEPENDENT-SEGMENTS"]

    output = [*header_lines]
    for inf_line, uri_line in kept_entries:
        output.extend([inf_line, uri_line])
    return ("\n".join(output) + "\n").encode("utf-8")


def _sign(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()


def _sigv4_signing_key(secret_key: str, date_stamp: str, region: str, service: str) -> bytes:
    k_date = _sign(("AWS4" + secret_key).encode("utf-8"), date_stamp)
    k_region = _sign(k_date, region)
    k_service = _sign(k_region, service)
    return _sign(k_service, "aws4_request")


def build_sigv4_headers(
    *,
    method: str,
    host: str,
    uri_path: str,
    region: str,
    access_key_id: str,
    secret_access_key: str,
    now: datetime | None = None,
) -> dict[str, str]:
    """Build AWS Signature Version 4 headers for authenticating GET/HEAD to private S3/MinIO."""
    if not access_key_id or not secret_access_key:
        return {}

    timestamp = (now or datetime.now(UTC)).astimezone(UTC)
    amz_date = timestamp.strftime("%Y%m%dT%H%M%SZ")
    date_stamp = timestamp.strftime("%Y%m%d")
    canonical_uri = quote(uri_path, safe="/-_.~")
    canonical_headers = (
        f"host:{host}\n" f"x-amz-content-sha256:{_EMPTY_SHA256}\n" f"x-amz-date:{amz_date}\n"
    )
    signed_headers = "host;x-amz-content-sha256;x-amz-date"
    canonical_request = "\n".join(
        [
            method.upper(),
            canonical_uri,
            "",
            canonical_headers,
            signed_headers,
            _EMPTY_SHA256,
        ]
    )
    scope = f"{date_stamp}/{region}/s3/aws4_request"
    string_to_sign = "\n".join(
        [
            "AWS4-HMAC-SHA256",
            amz_date,
            scope,
            hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
        ]
    )
    signing_key = _sigv4_signing_key(secret_access_key, date_stamp, region, "s3")
    signature = hmac.new(signing_key, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()
    return {
        "x-amz-date": amz_date,
        "x-amz-content-sha256": _EMPTY_SHA256,
        "Authorization": (
            f"AWS4-HMAC-SHA256 Credential={access_key_id}/{scope}, "
            f"SignedHeaders={signed_headers}, Signature={signature}"
        ),
    }


def make_edge_server(config: EdgeConfig) -> ThreadingHTTPServer:
    """Create a configured multi-threaded HTTP edge proxy server."""
    parsed_origin = urlparse(config.origin_endpoint_url)
    if parsed_origin.scheme not in {"http", "https"} or not parsed_origin.netloc:
        raise ValueError("Invalid origin_endpoint_url for edge proxy.")
    base_origin_path = parsed_origin.path.rstrip("/")

    class EdgeHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:
            rendered = redact_edge_path(format % args)
            logger.info("%s - %s", self.address_string(), rendered)

        def _send_cors_headers(self) -> None:
            self.send_header("Access-Control-Allow-Origin", config.cors_allow_origin)
            self.send_header("Access-Control-Allow-Methods", "GET, HEAD, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Range")
            self.send_header(
                "Access-Control-Expose-Headers",
                "Content-Length, Content-Range, Accept-Ranges, Cache-Control",
            )

        def _send_json(self, status_code: int, payload: dict[str, Any]) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status_code)
            self._send_cors_headers()
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def do_OPTIONS(self) -> None:
            self.send_response(HTTPStatus.NO_CONTENT)
            self._send_cors_headers()
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_HEAD(self) -> None:
            self._handle_request(send_body=False)

        def do_GET(self) -> None:
            self._handle_request(send_body=True)

        def _handle_request(self, *, send_body: bool) -> None:
            if urlparse(self.path).path == "/health":
                self._send_json(HTTPStatus.OK, {"status": "ok"})
                return

            try:
                verified = verify_stream_path(
                    self.path,
                    secret=(config.signing_secret, *config.previous_signing_secrets),
                )
            except EdgeForbiddenError as exc:
                self._send_json(
                    HTTPStatus.FORBIDDEN,
                    {"error": {"code": exc.code, "message": exc.message}},
                )
                return

            origin_uri = f"{base_origin_path}/{config.origin_bucket}/{verified.media_key}"
            origin_headers = build_sigv4_headers(
                method=self.command,
                host=parsed_origin.netloc,
                uri_path=origin_uri,
                region=config.origin_region,
                access_key_id=config.origin_access_key_id,
                secret_access_key=config.origin_secret_access_key,
            )
            range_header = self.headers.get("Range")
            if range_header and verified.subpath != "master.m3u8":
                origin_headers["Range"] = range_header

            conn_cls = (
                http.client.HTTPSConnection
                if parsed_origin.scheme == "https"
                else http.client.HTTPConnection
            )
            conn = conn_cls(parsed_origin.netloc, timeout=config.origin_timeout_seconds)
            try:
                conn.request(self.command, origin_uri, headers=origin_headers)
                upstream = conn.getresponse()

                if upstream.status == HTTPStatus.NOT_FOUND:
                    upstream.read()
                    self._send_json(
                        HTTPStatus.NOT_FOUND,
                        {"error": {"code": "stream_object_not_found", "message": "Not found."}},
                    )
                    return

                if upstream.status not in {HTTPStatus.OK, HTTPStatus.PARTIAL_CONTENT}:
                    upstream.read()
                    self._send_json(
                        HTTPStatus.BAD_GATEWAY,
                        {"error": {"code": "origin_error", "message": "Origin fetch failed."}},
                    )
                    return

                if verified.subpath == "master.m3u8":
                    raw_manifest = upstream.read().decode("utf-8") if send_body else ""
                    if send_body:
                        try:
                            filtered = filter_master_playlist(
                                raw_manifest, max_kbps=verified.max_quality_kbps
                            )
                        except EdgeForbiddenError as exc:
                            self._send_json(
                                HTTPStatus.FORBIDDEN,
                                {"error": {"code": exc.code, "message": exc.message}},
                            )
                            return
                        content_len = str(len(filtered))
                    else:
                        filtered = b""
                        content_len = upstream.getheader("Content-Length") or "0"

                    self.send_response(HTTPStatus.OK)
                    self._send_cors_headers()
                    self.send_header("Content-Type", "application/vnd.apple.mpegurl")
                    self.send_header("Cache-Control", "private, max-age=60")
                    self.send_header("Content-Length", content_len)
                    self.end_headers()
                    if send_body:
                        self.wfile.write(filtered)
                    return

                self.send_response(upstream.status)
                self._send_cors_headers()
                for hdr in (
                    "Content-Type",
                    "Content-Length",
                    "Content-Range",
                    "Accept-Ranges",
                    "Cache-Control",
                    "ETag",
                ):
                    val = upstream.getheader(hdr)
                    if val is not None:
                        self.send_header(hdr, val)
                self.end_headers()
                if send_body:
                    while True:
                        chunk = upstream.read(_CHUNK_SIZE)
                        if not chunk:
                            break
                        self.wfile.write(chunk)
            except (OSError, http.client.HTTPException):
                self._send_json(
                    HTTPStatus.BAD_GATEWAY,
                    {"error": {"code": "origin_unavailable", "message": "Origin unreachable."}},
                )
            finally:
                conn.close()

    return ThreadingHTTPServer((config.host, config.port), EdgeHandler)


def main() -> None:
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
    )
    config = EdgeConfig.from_env()
    server = make_edge_server(config)

    def _shutdown(_signum: int, _frame: Any) -> None:
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, _shutdown)
    logger.info(
        "edge proxy listening on %s:%s origin=%s bucket=%s",
        config.host,
        config.port,
        config.origin_endpoint_url,
        config.origin_bucket,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
