"""StreamSigner interface, HMAC prefix-token signer, verification, and token redaction."""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Protocol
from urllib.parse import unquote, urlparse
from uuid import UUID

from app.core.config import Settings
from app.core.errors import PermissionDeniedError
from app.platform.storage.keys import media_master_manifest_key, media_prefix

STREAM_TOKEN_VERSION = "v1"  # noqa: S105
_SIG_TOKEN_URL_RE = re.compile(r"(/s/)([^/?#]+)")
_RAW_TOKEN_RE = re.compile(r"\bv1\.[0-9]+\.[0-9]+\.[A-Za-z0-9_-]{16,}\b")
_MEDIA_KEY_RE = re.compile(
    r"^media/([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})"
    r"/v([1-9][0-9]*)/(aac|opus)"
    r"/(master\.m3u8|([1-9][0-9]*)k/(index\.m3u8|init\.mp4|seg_[0-9]{5}\.m4s))$"
)


class StreamTokenError(PermissionDeniedError):
    """Raised when a signed stream path or HMAC prefix token is invalid or expired."""

    default_code = "invalid_stream_token"
    default_message = "Stream authorization token is invalid or expired."


@dataclass(frozen=True)
class SignedStreamURL:
    manifest_url: str
    expires_at: datetime
    prefix: str
    max_quality_kbps: int


@dataclass(frozen=True)
class VerifiedStreamRequest:
    song_id: str
    version: int
    codec: str
    media_key: str
    subpath: str
    variant_bitrate_kbps: int | None
    max_quality_kbps: int
    expires_at: int


class StreamSigner(Protocol):
    def sign_hls_manifest(
        self,
        *,
        song_id: UUID,
        version: int,
        max_quality_kbps: int,
        codec: str = "aac",
        ttl_seconds: int | None = None,
        now: datetime | None = None,
    ) -> SignedStreamURL: ...


def redact_stream_token(text: str) -> str:
    """Mask signed stream tokens before writing URLs or debug details to logs."""
    masked = _SIG_TOKEN_URL_RE.sub(r"\1<redacted>", text)
    return _RAW_TOKEN_RE.sub("v1.<redacted>", masked)


def _compute_signature(secret: bytes, *, exp_ts: int, max_kbps: int, prefix: str) -> str:
    payload = f"{STREAM_TOKEN_VERSION}|{exp_ts}|{max_kbps}|{prefix}".encode()
    digest = hmac.new(secret, payload, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def verify_signed_stream_path(
    raw_path: str,
    *,
    secret: str | Sequence[str],
    now_ts: int | None = None,
) -> VerifiedStreamRequest:
    """Validate `/s/<token>/media/<song_id>/v<ver>/<codec>/...` against HMAC, expiry, and cap."""
    secrets = (secret,) if isinstance(secret, str) else tuple(s for s in secret if s)
    if not secrets or any(not s for s in secrets):
        raise ValueError("Stream signing secret must not be empty.")
    parsed_path = urlparse(raw_path).path
    if (
        not parsed_path
        or "\\" in parsed_path
        or ".." in parsed_path
        or any(ord(ch) < 32 or ch.isspace() for ch in parsed_path)
    ):
        raise StreamTokenError()

    decoded_path = unquote(parsed_path)
    if (
        "\\" in decoded_path
        or ".." in decoded_path
        or "//" in decoded_path
        or any(ord(ch) < 32 or ch.isspace() for ch in decoded_path)
    ):
        raise StreamTokenError()

    if not decoded_path.startswith("/s/"):
        raise StreamTokenError()

    rest = decoded_path[3:]
    token, sep, media_key = rest.partition("/")
    if not sep or not token or not media_key:
        raise StreamTokenError()

    media_match = _MEDIA_KEY_RE.fullmatch(media_key)
    if media_match is None:
        raise StreamTokenError()

    song_id_str, version_str, codec, subpath, variant_kbps_str, _file = media_match.groups()
    version = int(version_str)
    variant_bitrate_kbps = int(variant_kbps_str) if variant_kbps_str is not None else None

    parts = token.split(".")
    if len(parts) != 4:
        raise StreamTokenError()
    tok_ver, exp_raw, max_kbps_raw, sig = parts
    if tok_ver != STREAM_TOKEN_VERSION or not sig:
        raise StreamTokenError()
    try:
        exp_ts = int(exp_raw)
        max_kbps = int(max_kbps_raw)
    except ValueError as exc:
        raise StreamTokenError() from exc
    if exp_ts <= 0 or max_kbps <= 0:
        raise StreamTokenError()

    prefix = f"media/{song_id_str}/v{version}/{codec}/"
    if not any(
        hmac.compare_digest(
            sig,
            _compute_signature(
                key.encode("utf-8"), exp_ts=exp_ts, max_kbps=max_kbps, prefix=prefix
            ),
        )
        for key in secrets
    ):
        raise StreamTokenError()

    current_ts = int(datetime.now(UTC).timestamp()) if now_ts is None else now_ts
    if current_ts > exp_ts:
        raise StreamTokenError("Stream authorization token has expired.")

    if variant_bitrate_kbps is not None and variant_bitrate_kbps > max_kbps:
        raise StreamTokenError(
            "Requested streaming quality exceeds token entitlement.",
            code="quality_not_allowed",
        )

    return VerifiedStreamRequest(
        song_id=song_id_str,
        version=version,
        codec=codec,
        media_key=media_key,
        subpath=subpath,
        variant_bitrate_kbps=variant_bitrate_kbps,
        max_quality_kbps=max_kbps,
        expires_at=exp_ts,
    )


class HmacEdgeStreamSigner:
    """Signs CDN/edge path-prefix HLS URLs using HMAC-SHA256 bound to song, version, and cap."""

    def __init__(
        self,
        *,
        base_url: str,
        secret: str,
        previous_secrets: Sequence[str] = (),
        default_ttl_seconds: int = 300,
    ) -> None:
        cleaned_base = base_url.strip().rstrip("/")
        if not cleaned_base or not cleaned_base.startswith(("http://", "https://")):
            raise ValueError("CDN base URL must start with http:// or https://.")
        if not secret:
            raise ValueError("Stream signing secret must not be empty.")
        if default_ttl_seconds < 1:
            raise ValueError("default_ttl_seconds must be positive.")
        self._base_url = cleaned_base
        self._secret = secret
        self._secret_bytes = secret.encode("utf-8")
        self._verification_secrets = tuple(
            dict.fromkeys([secret, *(s for s in previous_secrets if s)])
        )
        self._default_ttl_seconds = default_ttl_seconds

    @classmethod
    def from_settings(cls, settings: Settings) -> HmacEdgeStreamSigner:
        return cls(
            base_url=settings.cdn_base_url,
            secret=settings.stream_signing_secret,
            previous_secrets=settings.stream_previous_signing_secrets,
            default_ttl_seconds=settings.stream_url_ttl_seconds,
        )

    def sign_hls_manifest(
        self,
        *,
        song_id: UUID,
        version: int,
        max_quality_kbps: int,
        codec: str = "aac",
        ttl_seconds: int | None = None,
        now: datetime | None = None,
    ) -> SignedStreamURL:
        if max_quality_kbps < 1:
            raise ValueError("max_quality_kbps must be positive.")
        ttl = self._default_ttl_seconds if ttl_seconds is None else ttl_seconds
        if ttl < 1:
            raise ValueError("ttl_seconds must be positive.")

        issued_at = now or datetime.now(UTC)
        expires_at = issued_at + timedelta(seconds=ttl)
        exp_ts = int(expires_at.timestamp())
        prefix = f"{media_prefix(song_id, version, codec)}/"
        master_key = media_master_manifest_key(song_id, version, codec)
        sig = _compute_signature(
            self._secret_bytes, exp_ts=exp_ts, max_kbps=max_quality_kbps, prefix=prefix
        )
        token = f"{STREAM_TOKEN_VERSION}.{exp_ts}.{max_quality_kbps}.{sig}"
        return SignedStreamURL(
            manifest_url=f"{self._base_url}/s/{token}/{master_key}",
            expires_at=expires_at,
            prefix=prefix,
            max_quality_kbps=max_quality_kbps,
        )

    def verify_path(self, raw_path: str, *, now: datetime | None = None) -> VerifiedStreamRequest:
        now_ts = int(now.timestamp()) if now is not None else None
        return verify_signed_stream_path(raw_path, secret=self._verification_secrets, now_ts=now_ts)
