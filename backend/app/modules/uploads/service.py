"""Upload orchestration service (presigned init; completion arrives in T13)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import ConflictError, DomainError, NotFoundError
from app.db.enums import (
    SongAssetStatus,
    SongStatus,
    SongVariantCodec,
    SongVariantContainer,
    SongVariantStatus,
    UserRole,
)
from app.modules.catalogue.schemas import SongCreate
from app.modules.catalogue.service import CatalogueService
from app.modules.observability.service import record_processing_job, record_upload
from app.modules.uploads.models import SongAsset
from app.modules.uploads.queue import ProcessingQueue
from app.modules.uploads.repository import SongAssetRepository, SongVariantRepository
from app.modules.uploads.schemas import (
    PlayableAssetInfo,
    PresignedUploadInstruction,
    UploadCompleteRequest,
    UploadCompleteResponse,
    UploadInitRequest,
    UploadInitResponse,
    UploadRetryResponse,
)
from app.modules.uploads.state import (
    AssetTransition,
    SongTransition,
    next_asset_status,
    next_song_status,
)
from app.platform.storage.base import ObjectStorage
from app.platform.storage.keys import original_upload_key

CONTENT_TYPE_TO_EXT: dict[str, str] = {
    "audio/mpeg": "mp3",
    "audio/mp3": "mp3",
    "audio/mp4": "m4a",
    "audio/aac": "aac",
    "audio/x-m4a": "m4a",
    "audio/m4a": "m4a",
    "audio/flac": "flac",
    "audio/x-flac": "flac",
    "audio/wav": "wav",
    "audio/x-wav": "wav",
    "audio/wave": "wav",
    "audio/vnd.wave": "wav",
    "audio/ogg": "ogg",
    "application/ogg": "ogg",
    "audio/opus": "opus",
}


def resolve_audio_extension(content_type: str) -> tuple[str, str]:
    """Validate and normalize an allowed audio content type to `(mime_type, file_ext)`."""
    base_type = content_type.split(";", 1)[0].strip().lower()
    ext = CONTENT_TYPE_TO_EXT.get(base_type)
    if ext is None:
        raise DomainError("Unsupported audio content type.", code="unsupported_type")
    return base_type, ext


class UploadService:
    def __init__(
        self,
        session: Session,
        storage: ObjectStorage | None = None,
        settings: Settings | None = None,
        queue: ProcessingQueue | None = None,
    ) -> None:
        self._session = session
        self._storage = storage
        self._settings = settings or get_settings()
        self._queue = queue
        self._assets = SongAssetRepository(session)
        self._variants = SongVariantRepository(session)
        self._catalogue = CatalogueService(session)

    def get_playable_asset(self, song_id: UUID, asset_id: UUID) -> PlayableAssetInfo | None:
        """Public inter-module read helper returning asset version and READY HLS bitrates."""
        asset = self._assets.get_by_id(asset_id)
        if asset is None or asset.song_id != song_id:
            return None
        variants = self._variants.list_for_asset(asset.id)
        ready_bitrates = tuple(
            sorted(
                {
                    variant.bitrate_kbps
                    for variant in variants
                    if variant.status is SongVariantStatus.READY
                    and variant.codec is SongVariantCodec.AAC
                    and variant.container is SongVariantContainer.HLS_FMP4
                }
            )
        )
        return PlayableAssetInfo(
            asset_id=asset.id,
            version=asset.version,
            status=asset.status,
            master_manifest_key=asset.master_manifest_key,
            ready_bitrates_kbps=ready_bitrates,
        )

    def _require_storage(self) -> ObjectStorage:
        if self._storage is None:
            raise RuntimeError("ObjectStorage is required for this upload operation.")
        return self._storage

    def init_upload(self, actor_user_id: UUID, data: UploadInitRequest) -> UploadInitResponse:
        """Create a draft song (or add a version) and return a presigned direct-to-S3 PUT."""
        if data.size_bytes > self._settings.upload_max_size_bytes:
            raise DomainError(
                "File exceeds the maximum allowed upload size of 200 MB.",
                code="file_too_large",
            )
        clean_content_type, ext = resolve_audio_extension(data.content_type)

        if data.song_id is None:
            assert data.title is not None
            song = self._catalogue.create_draft(
                actor_user_id,
                SongCreate(
                    title=data.title,
                    album_id=data.album_id,
                    track_number=data.track_number,
                    disc_number=data.disc_number,
                    explicit=data.explicit,
                    genre=data.genre,
                    language=data.language,
                    release_date=data.release_date,
                    artists=data.artists,
                ),
                commit=False,
            )
            version = 1
        else:
            song = self._catalogue.require_owned_song(data.song_id, actor_user_id)
            version = self._assets.get_max_version(song.id) + 1

        storage_key = original_upload_key(song.id, version, ext)
        asset = SongAsset(
            song_id=song.id,
            version=version,
            bucket=self._settings.s3_bucket_originals,
            storage_key=storage_key,
            content_type=clean_content_type,
            size_bytes=data.size_bytes,
            status=SongAssetStatus.PENDING_UPLOAD,
        )
        try:
            with self._session.begin_nested():
                self._assets.add(asset)
        except IntegrityError as exc:
            self._session.rollback()
            if _constraint_name(exc) == "uq_song_assets_song_version":
                raise ConflictError(
                    "A concurrent upload version conflict occurred. Please retry.",
                    code="upload_version_conflict",
                ) from exc
            raise

        try:
            presigned = self._require_storage().presign_upload(
                bucket=asset.bucket,
                key=asset.storage_key,
                content_type=clean_content_type,
                max_size_bytes=data.size_bytes,
                expires_in=self._settings.s3_presign_upload_ttl_seconds,
            )
        except Exception:
            self._session.rollback()
            raise

        self._session.commit()
        record_upload("init")
        expires_at = datetime.now(UTC) + timedelta(seconds=presigned.expires_in_seconds)
        return UploadInitResponse(
            song_id=song.id,
            version=version,
            asset_id=asset.id,
            upload=PresignedUploadInstruction(
                method="PUT",
                url=presigned.url,
                headers=presigned.headers,
                expires_at=expires_at,
            ),
            status=song.status,
        )

    def complete_upload(
        self,
        song_id: UUID,
        actor_user_id: UUID,
        data: UploadCompleteRequest,
    ) -> UploadCompleteResponse:
        """Verify uploaded object in storage, advance states, and enqueue processing."""
        if self._queue is None:
            raise RuntimeError("ProcessingQueue is required to complete an upload.")

        song = self._catalogue.require_owned_song(song_id, actor_user_id)
        asset = self._assets.get_by_id_for_song_for_update(data.asset_id, song.id)
        if asset is None:
            raise NotFoundError("Upload asset not found for this song.", code="asset_not_found")

        if asset.status in {SongAssetStatus.UPLOADED, SongAssetStatus.VALIDATED}:
            if data.sha256 is not None and asset.sha256 is not None and data.sha256 != asset.sha256:
                raise ConflictError(
                    "Provided checksum does not match the completed upload.",
                    code="checksum_mismatch",
                )
            return UploadCompleteResponse(song_id=song.id, status=song.status)

        next_asset = next_asset_status(asset.status, AssetTransition.UPLOAD_COMPLETE)
        next_song = next_song_status(song.status, SongTransition.UPLOAD_COMPLETE)

        info = self._require_storage().head(bucket=asset.bucket, key=asset.storage_key)
        if info is None:
            raise ConflictError(
                "Uploaded object was not found in storage.",
                code="upload_missing",
            )
        if info.size_bytes != asset.size_bytes:
            raise ConflictError(
                "Uploaded object size does not match the initialized upload.",
                code="upload_size_mismatch",
            )

        previous_asset_status = asset.status
        previous_uploaded_at = asset.uploaded_at
        previous_sha256 = asset.sha256
        previous_song_status = song.status
        previous_status_reason = song.status_reason

        asset.status = next_asset
        asset.uploaded_at = datetime.now(UTC)
        if data.sha256 is not None:
            asset.sha256 = data.sha256
        next_reason = None if next_song is SongStatus.PROCESSING else song.status_reason
        self._catalogue.set_upload_status(song, next_song, status_reason=next_reason, commit=False)
        self._session.commit()

        try:
            self._queue.enqueue_process_upload(asset.id)
        except Exception:
            asset.status = previous_asset_status
            asset.uploaded_at = previous_uploaded_at
            asset.sha256 = previous_sha256
            self._catalogue.set_upload_status(
                song, previous_song_status, status_reason=previous_status_reason, commit=False
            )
            self._session.commit()
            raise

        record_upload("complete")
        return UploadCompleteResponse(song_id=song.id, status=song.status)

    def retry_failed_upload(
        self,
        song_id: UUID,
        actor_user_id: UUID,
        role: UserRole,
    ) -> UploadRetryResponse:
        """Reset a FAILED song and its latest upload asset to PROCESSING and enqueue once."""
        if self._queue is None:
            raise RuntimeError("ProcessingQueue is required to retry upload processing.")

        song = self._catalogue.require_song_for_retry(song_id, actor_user_id, role, for_update=True)
        next_song = next_song_status(song.status, SongTransition.RETRY)
        asset = self._assets.get_latest_for_song_for_update(song.id)
        if asset is None:
            raise ConflictError(
                "No uploaded asset exists to retry for this song.",
                code="invalid_state_transition",
            )
        next_asset = next_asset_status(asset.status, AssetTransition.RETRY)

        previous_asset_status = asset.status
        previous_song_status = song.status
        previous_status_reason = song.status_reason

        asset.status = next_asset
        self._catalogue.set_upload_status(song, next_song, status_reason=None, commit=False)
        self._session.commit()

        try:
            self._queue.enqueue_process_upload(asset.id)
        except Exception:
            asset.status = previous_asset_status
            self._catalogue.set_upload_status(
                song, previous_song_status, status_reason=previous_status_reason, commit=False
            )
            self._session.commit()
            raise

        record_processing_job("retried")
        return UploadRetryResponse(song_id=song.id, asset_id=asset.id, status=song.status)


def _constraint_name(exc: IntegrityError) -> str | None:
    diag = getattr(exc.orig, "diag", None)
    return getattr(diag, "constraint_name", None)
