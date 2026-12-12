"""Table-driven processing state machine for songs and upload assets (see context/07)."""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum
from typing import TypeVar

from app.core.errors import ConflictError
from app.db.enums import SongAssetStatus, SongStatus

StateT = TypeVar("StateT", bound=StrEnum)
TriggerT = TypeVar("TriggerT", bound=StrEnum)


class SongTransition(StrEnum):
    UPLOAD_COMPLETE = "upload_complete"
    PROCESSING_SUCCEEDED = "processing_succeeded"
    PROCESSING_FAILED = "processing_failed"
    RETRY = "retry"


class AssetTransition(StrEnum):
    UPLOAD_COMPLETE = "upload_complete"
    VALIDATE = "validate"
    REJECT = "reject"
    RETRY = "retry"


ALLOWED_SONG_TRANSITIONS: dict[tuple[SongStatus, SongTransition], SongStatus] = {
    (SongStatus.UPLOADING, SongTransition.UPLOAD_COMPLETE): SongStatus.PROCESSING,
    # A song stays READY and playable on its active version while a newer version processes.
    (SongStatus.READY, SongTransition.UPLOAD_COMPLETE): SongStatus.READY,
    (SongStatus.PROCESSING, SongTransition.PROCESSING_SUCCEEDED): SongStatus.READY,
    (SongStatus.READY, SongTransition.PROCESSING_SUCCEEDED): SongStatus.READY,
    (SongStatus.PROCESSING, SongTransition.PROCESSING_FAILED): SongStatus.FAILED,
    (SongStatus.READY, SongTransition.PROCESSING_FAILED): SongStatus.READY,
    (SongStatus.FAILED, SongTransition.RETRY): SongStatus.PROCESSING,
}

ALLOWED_ASSET_TRANSITIONS: dict[tuple[SongAssetStatus, AssetTransition], SongAssetStatus] = {
    (SongAssetStatus.PENDING_UPLOAD, AssetTransition.UPLOAD_COMPLETE): SongAssetStatus.UPLOADED,
    (SongAssetStatus.UPLOADED, AssetTransition.VALIDATE): SongAssetStatus.VALIDATED,
    (SongAssetStatus.UPLOADED, AssetTransition.REJECT): SongAssetStatus.REJECTED,
    (SongAssetStatus.UPLOADED, AssetTransition.RETRY): SongAssetStatus.UPLOADED,
    (SongAssetStatus.REJECTED, AssetTransition.RETRY): SongAssetStatus.UPLOADED,
}


def apply_transition(
    current: StateT,
    trigger: TriggerT,
    table: Mapping[tuple[StateT, TriggerT], StateT],
    *,
    entity: str,
) -> StateT:
    """Resolve the next state from `table` or raise 409 `invalid_state_transition`."""
    next_state = table.get((current, trigger))
    if next_state is None:
        raise ConflictError(
            f"Illegal {entity} transition from '{current.value}' on '{trigger.value}'.",
            code="invalid_state_transition",
        )
    return next_state


def next_song_status(current: SongStatus, trigger: SongTransition) -> SongStatus:
    return apply_transition(current, trigger, ALLOWED_SONG_TRANSITIONS, entity="song")


def next_asset_status(current: SongAssetStatus, trigger: AssetTransition) -> SongAssetStatus:
    return apply_transition(current, trigger, ALLOWED_ASSET_TRANSITIONS, entity="asset")
