"""Upload orchestration service (presigned init; completion arrives in T13)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import ConflictError, DomainError
from app.db.enums import SongAssetStatus
from app.modules.catalogue.schemas import SongCreate
from app.modules.catalogue.service import CatalogueService
from app.modules.uploads.models import SongAsset
from app.modules.uploads.repository import SongAssetRepository
from app.modules.uploads.schemas import (
    PresignedUploadInstruction,
    UploadInitRequest,
    UploadInitResponse,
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
        storage: ObjectStorage,
        settings: Settings | None = None,
    ) -> None:
        self._session = session
        self._storage = storage
        self._settings = settings or get_settings()
        self._assets = SongAssetRepository(session)
        self._catalogue = CatalogueService(session)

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
            presigned = self._storage.presign_upload(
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


def _constraint_name(exc: IntegrityError) -> str | None:
    diag = getattr(exc.orig, "diag", None)
    return getattr(diag, "constraint_name", None)
