"""Unit, real-FFmpeg, and PostgreSQL-backed tests for audio probing and validation (T15)."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from app.core.errors import StorageError
from app.db.enums import SongAssetStatus, SongStatus
from app.modules.uploads.probe import (
    MAX_DURATION_MS,
    AudioValidationError,
    probe_audio_file,
    run_ffprobe,
    validate_probe_output,
)
from app.modules.uploads.processing import process_uploaded_asset
from app.platform.storage import InMemoryObjectStorage
from tests.support.factories import make_song, make_song_asset, make_user


def _require_ffmpeg() -> None:
    if shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None:
        pytest.skip("ffmpeg/ffprobe not installed; install FFmpeg >= 6.0 to run probe tests")


def _generate_sine_audio(
    target: Path, *, duration_s: float = 1.5, codec: str = "libmp3lame"
) -> bytes:
    _require_ffmpeg()
    cmd = [
        "ffmpeg",
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"sine=frequency=440:duration={duration_s}",
        "-c:a",
        codec,
        str(target),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=15, check=False)  # noqa: S603
    assert proc.returncode == 0, proc.stderr
    return target.read_bytes()


# ---------------------------------------------------------------- unit: validate_probe_output
def test_validate_probe_output_accepts_valid_audio_and_embedded_cover_art() -> None:
    payload: dict[str, Any] = {
        "streams": [
            {
                "codec_type": "video",
                "codec_name": "mjpeg",
                "disposition": {"attached_pic": 1},
            },
            {
                "codec_type": "audio",
                "codec_name": "MP3",
                "duration": "123.456",
                "bit_rate": "320000",
                "sample_rate": "44100",
                "channels": 2,
            },
        ],
        "format": {"format_name": "mp3"},
    }
    result = validate_probe_output(payload)
    assert result.codec_name == "mp3"
    assert result.format_name == "mp3"
    assert result.duration_ms == 123456
    assert result.bit_rate == 320000
    assert result.sample_rate == 44100
    assert result.channels == 2
    assert result.raw_probe["duration_ms"] == 123456


@pytest.mark.parametrize(
    ("payload", "expected_reason"),
    [
        ({"streams": [], "format": {}}, "no audio stream"),
        (
            {
                "streams": [
                    {
                        "codec_type": "video",
                        "codec_name": "h264",
                        "disposition": {"attached_pic": 0},
                    }
                ],
                "format": {},
            },
            "Video streams",
        ),
        (
            {
                "streams": [
                    {"codec_type": "audio", "codec_name": "aac", "duration": "10.0"},
                    {"codec_type": "video", "codec_name": "h264", "disposition": {}},
                ],
                "format": {},
            },
            "Video streams",
        ),
        (
            {
                "streams": [{"codec_type": "audio", "codec_name": "wmapro", "duration": "10.0"}],
                "format": {},
            },
            "Unsupported audio codec",
        ),
        (
            {
                "streams": [{"codec_type": "audio", "codec_name": "mp3", "duration": "0"}],
                "format": {},
            },
            "greater than zero",
        ),
        (
            {
                "streams": [{"codec_type": "audio", "codec_name": "mp3", "duration": "nan"}],
                "format": {},
            },
            "greater than zero",
        ),
        (
            {
                "streams": [
                    {
                        "codec_type": "audio",
                        "codec_name": "mp3",
                        "duration": str(MAX_DURATION_MS / 1000 + 1),
                    }
                ],
                "format": {},
            },
            "20-minute limit",
        ),
    ],
)
def test_validate_probe_output_rejects_invalid_streams_codecs_and_durations(
    payload: dict[str, Any], expected_reason: str
) -> None:
    with pytest.raises(AudioValidationError) as exc_info:
        validate_probe_output(payload)
    assert expected_reason in exc_info.value.reason


def test_run_ffprobe_timeout_maps_to_audio_validation_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def _timeout(*_args: Any, **_kwargs: Any) -> Any:
        raise subprocess.TimeoutExpired(cmd=["ffprobe"], timeout=1.0)

    monkeypatch.setattr(subprocess, "run", _timeout)
    with pytest.raises(AudioValidationError, match="timed out"):
        run_ffprobe(tmp_path / "slow.mp3", timeout_seconds=1.0)


# ---------------------------------------------------------------- real FFmpeg / ffprobe
def test_real_ffprobe_accepts_generated_mp3_and_flac(tmp_path: Path) -> None:
    mp3_path = tmp_path / "sine.mp3"
    _generate_sine_audio(mp3_path, duration_s=1.5, codec="libmp3lame")
    mp3_res = probe_audio_file(mp3_path)
    assert mp3_res.codec_name == "mp3"
    assert 1300 <= mp3_res.duration_ms <= 1700
    assert mp3_res.channels == 1

    flac_path = tmp_path / "sine.flac"
    _generate_sine_audio(flac_path, duration_s=1.0, codec="flac")
    flac_res = probe_audio_file(flac_path)
    assert flac_res.codec_name == "flac"
    assert 900 <= flac_res.duration_ms <= 1100


def test_real_ffprobe_rejects_text_renamed_mp3_empty_and_zero_length(tmp_path: Path) -> None:
    _require_ffmpeg()

    fake_mp3 = tmp_path / "not-audio.mp3"
    fake_mp3.write_text("definitely not an mp3 file", encoding="utf-8")
    with pytest.raises(AudioValidationError):
        probe_audio_file(fake_mp3)

    empty_mp3 = tmp_path / "empty.mp3"
    empty_mp3.write_bytes(b"")
    with pytest.raises(AudioValidationError, match="empty"):
        probe_audio_file(empty_mp3)

    zero_wav = tmp_path / "zero.wav"
    ffmpeg_bin = shutil.which("ffmpeg") or "ffmpeg"
    proc = subprocess.run(  # noqa: S603
        [
            ffmpeg_bin,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=44100:cl=mono",
            "-t",
            "0",
            str(zero_wav),
        ],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    with pytest.raises(AudioValidationError):
        probe_audio_file(zero_wav)


# ---------------------------------------------------------------- DB-backed processing
def test_process_uploaded_asset_validates_audio_saves_probe_and_cleans_temp_files(
    db_session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    audio_bytes = _generate_sine_audio(tmp_path / "source.mp3", duration_s=1.2)
    scratch_root = tmp_path / "worker-tmp"
    scratch_root.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(scratch_root))

    owner = make_user(db_session)
    song = make_song(db_session, owner, status=SongStatus.PROCESSING)
    asset = make_song_asset(
        db_session,
        song,
        storage_key=f"originals/{song.id}/v1/source.mp3",
        content_type="audio/mpeg",
        size_bytes=len(audio_bytes),
        status=SongAssetStatus.UPLOADED,
    )
    storage = InMemoryObjectStorage()
    storage.put_bytes(bucket=asset.bucket, key=asset.storage_key, data=audio_bytes)

    outcome = process_uploaded_asset(db_session, storage, asset.id)
    assert outcome["status"] == "ready"
    db_session.refresh(asset)
    db_session.refresh(song)
    assert asset.status is SongAssetStatus.VALIDATED
    assert asset.probe is not None
    assert asset.probe["codec"] == "mp3"
    assert asset.master_manifest_key == f"media/{song.id}/v1/aac/master.m3u8"
    assert song.duration_ms is not None and 1000 <= song.duration_ms <= 1400
    assert song.status is SongStatus.READY
    assert song.active_asset_id == asset.id
    assert list(scratch_root.iterdir()) == []

    # Idempotent repeat does not re-probe or re-transcode.
    repeat = process_uploaded_asset(db_session, storage, asset.id)
    assert repeat == {"asset_id": str(asset.id), "status": "already_ready"}


def test_process_uploaded_asset_rejects_corrupt_audio_and_sets_song_failed(
    db_session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _require_ffmpeg()
    scratch_root = tmp_path / "worker-tmp-fail"
    scratch_root.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(scratch_root))

    owner = make_user(db_session)
    song = make_song(db_session, owner, status=SongStatus.PROCESSING)
    bad_bytes = b"plain text masquerading as an mp3"
    asset = make_song_asset(
        db_session,
        song,
        storage_key=f"originals/{song.id}/v1/source.mp3",
        size_bytes=len(bad_bytes),
        status=SongAssetStatus.UPLOADED,
    )
    storage = InMemoryObjectStorage()
    storage.put_bytes(bucket=asset.bucket, key=asset.storage_key, data=bad_bytes)

    outcome = process_uploaded_asset(db_session, storage, asset.id)
    assert outcome["status"] == "rejected"
    db_session.refresh(asset)
    db_session.refresh(song)
    assert asset.status is SongAssetStatus.REJECTED
    assert song.status is SongStatus.FAILED
    assert song.status_reason == "Uploaded file is not a valid audio file."
    assert list(scratch_root.iterdir()) == []

    # Repeat on rejected asset is idempotent.
    assert process_uploaded_asset(db_session, storage, asset.id)["status"] == "already_rejected"


def test_process_uploaded_asset_keeps_ready_song_ready_when_v2_is_rejected(
    db_session: Session,
) -> None:
    _require_ffmpeg()
    owner = make_user(db_session)
    song = make_song(db_session, owner, status=SongStatus.READY, duration_ms=180_000)
    asset_v2 = make_song_asset(
        db_session,
        song,
        version=2,
        storage_key=f"originals/{song.id}/v2/source.mp3",
        size_bytes=12,
        status=SongAssetStatus.UPLOADED,
    )
    storage = InMemoryObjectStorage()
    storage.put_bytes(bucket=asset_v2.bucket, key=asset_v2.storage_key, data=b"not-an-audio")

    outcome = process_uploaded_asset(db_session, storage, asset_v2.id)
    assert outcome["status"] == "rejected"
    db_session.refresh(asset_v2)
    db_session.refresh(song)
    assert asset_v2.status is SongAssetStatus.REJECTED
    assert song.status is SongStatus.READY
    assert song.duration_ms == 180_000


def test_process_uploaded_asset_propagates_transient_storage_error_and_cleans_temp_dir(
    db_session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scratch_root = tmp_path / "worker-tmp-err"
    scratch_root.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(scratch_root))

    owner = make_user(db_session)
    song = make_song(db_session, owner, status=SongStatus.PROCESSING)
    asset = make_song_asset(db_session, song, status=SongAssetStatus.UPLOADED)
    storage = InMemoryObjectStorage()

    def _boom(**_kwargs: Any) -> None:
        raise StorageError("S3 timeout")

    storage.download_to_path = _boom  # type: ignore[method-assign]
    with pytest.raises(StorageError):
        process_uploaded_asset(db_session, storage, asset.id)

    db_session.refresh(asset)
    assert asset.status is SongAssetStatus.UPLOADED
    assert list(scratch_root.iterdir()) == []
    assert process_uploaded_asset(db_session, storage, uuid4())["status"] == "not_found"
