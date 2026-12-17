"""Authorised streaming business logic (entitlement/preference capping + signed URLs)."""

from __future__ import annotations

import logging
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import ConflictError, NotFoundError, PermissionDeniedError
from app.db.enums import SongAssetStatus, SongStatus, UserRole
from app.modules.catalogue.service import CatalogueService
from app.modules.observability.service import record_stream_authorization
from app.modules.streaming.schemas import (
    StreamAuthorizationRead,
    StreamQualityOption,
    StreamQualityRead,
)
from app.modules.streaming.signer import StreamSigner, redact_stream_token
from app.modules.uploads.service import UploadService
from app.modules.users.models import User

logger = logging.getLogger(__name__)


def entitled_max_quality_kbps(user: User, settings: Settings) -> int:
    """Resolve account entitlement ceiling in kbps (stub until payments/subscriptions exist)."""
    if user.role is UserRole.ADMIN:
        return settings.streaming_premium_max_quality_kbps
    prefs = user.preferences if isinstance(user.preferences, dict) else {}
    if (
        prefs.get("premium") is True
        or str(prefs.get("plan", "")).strip().lower() == "premium"
        or str(prefs.get("tier", "")).strip().lower() == "premium"
    ):
        return settings.streaming_premium_max_quality_kbps
    return settings.streaming_free_max_quality_kbps


def preference_quality_cap_kbps(user: User) -> int | None:
    """Resolve user playback quality preference ceiling in kbps, or None for uncapped auto."""
    prefs = user.preferences if isinstance(user.preferences, dict) else {}
    if prefs.get("data_saver") is True:
        return 64
    raw = str(prefs.get("audio_quality", "auto")).strip().lower()
    if raw in {"64", "128", "320"}:
        return int(raw)
    if raw == "data_saver":
        return 64
    return None


class StreamingService:
    def __init__(
        self,
        session: Session,
        signer: StreamSigner,
        settings: Settings | None = None,
    ) -> None:
        self._session = session
        self._signer = signer
        self._settings = settings or get_settings()
        self._catalogue = CatalogueService(session)
        self._uploads = UploadService(session, settings=self._settings)

    def authorize(
        self,
        user: User,
        song_id: UUID,
        *,
        quality: StreamQualityOption = StreamQualityOption.AUTO,
    ) -> StreamAuthorizationRead:
        """Verify song playability, enforce quality entitlement, and return a signed HLS URL."""
        try:
            song = self._catalogue.get_active_song_or_raise(song_id)
        except NotFoundError:
            record_stream_authorization("not_found")
            raise
        if song.status is not SongStatus.READY or song.active_asset_id is None:
            record_stream_authorization("not_ready")
            raise ConflictError("Song is not ready for streaming.", code="song_not_ready")

        asset_info = self._uploads.get_playable_asset(song.id, song.active_asset_id)
        if (
            asset_info is None
            or asset_info.status is not SongAssetStatus.VALIDATED
            or asset_info.master_manifest_key is None
            or not asset_info.ready_bitrates_kbps
        ):
            record_stream_authorization("not_ready")
            raise ConflictError("Song is not ready for streaming.", code="song_not_ready")

        entitled_max = entitled_max_quality_kbps(user, self._settings)
        if quality is not StreamQualityOption.AUTO:
            requested_kbps = int(quality.value)
            if requested_kbps > entitled_max:
                record_stream_authorization("quality_not_allowed")
                raise PermissionDeniedError(
                    f"Streaming at {requested_kbps} kbps is not allowed for this account.",
                    code="quality_not_allowed",
                )
            effective_cap = requested_kbps
        else:
            pref_cap = preference_quality_cap_kbps(user)
            effective_cap = entitled_max if pref_cap is None else min(entitled_max, pref_cap)

        offered_bitrates = [
            kbps for kbps in asset_info.ready_bitrates_kbps if kbps <= effective_cap
        ]
        if not offered_bitrates:
            record_stream_authorization("quality_not_allowed")
            raise PermissionDeniedError(
                "No streaming rendition matches your allowed quality level.",
                code="quality_not_allowed",
            )

        max_quality_kbps = offered_bitrates[-1]
        signed = self._signer.sign_hls_manifest(
            song_id=song.id,
            version=asset_info.version,
            max_quality_kbps=max_quality_kbps,
            codec="aac",
        )
        logger.info(
            "stream.authorized user_id=%s song_id=%s version=%s max_kbps=%s url=%s",
            user.id,
            song.id,
            asset_info.version,
            max_quality_kbps,
            redact_stream_token(signed.manifest_url),
        )
        record_stream_authorization("authorized")
        return StreamAuthorizationRead(
            song_id=song.id,
            version=asset_info.version,
            protocol="hls",
            manifest_url=signed.manifest_url,
            expires_at=signed.expires_at,
            qualities=[StreamQualityRead(bitrate_kbps=kbps) for kbps in offered_bitrates],
            max_quality_kbps=max_quality_kbps,
        )
