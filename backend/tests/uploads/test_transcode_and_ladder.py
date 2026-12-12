"""Unit and real-FFmpeg tests for bitrate ladder selection and AAC fMP4 HLS transcoding (T16)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from app.core.config import Settings
from app.modules.uploads.ladder import normalize_bitrate_ladder, select_aac_ladder
from app.modules.uploads.probe import probe_audio_file
from app.modules.uploads.transcode import (
    TranscodeError,
    build_ffmpeg_hls_command,
    parse_hls_duration_ms,
    transcode_aac_variant,
    transcode_hls_aac,
)


def _require_ffmpeg() -> str:
    ffmpeg_bin = shutil.which("ffmpeg")
    if ffmpeg_bin is None or shutil.which("ffprobe") is None:
        pytest.skip("ffmpeg/ffprobe not installed; install FFmpeg >= 6.0 to run transcode tests")
    return ffmpeg_bin


def _generate_sine(
    target: Path, *, duration_s: float = 7.0, codec: str = "flac", bitrate: str | None = None
) -> Path:
    ffmpeg_bin = _require_ffmpeg()
    cmd = [
        ffmpeg_bin,
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"sine=frequency=440:duration={duration_s}",
        "-ar",
        "44100",
        "-ac",
        "2",
        "-c:a",
        codec,
    ]
    if bitrate is not None:
        cmd.extend(["-b:a", bitrate])
    cmd.append(str(target))
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=20, check=False)  # noqa: S603
    assert proc.returncode == 0, proc.stderr
    return target


# ---------------------------------------------------------------- unit: ladder & command
def test_select_aac_ladder_caps_lossy_and_preserves_full_ladder_for_lossless() -> None:
    assert select_aac_ladder("flac", None) == (64, 128, 320)
    assert select_aac_ladder("pcm_s16le", 1411_200) == (64, 128, 320)
    assert select_aac_ladder("mp3", 320_000) == (64, 128, 320)
    assert select_aac_ladder("mp3", 192_000) == (64, 128)
    assert select_aac_ladder("mp3", 126_000) == (64, 128)
    assert select_aac_ladder("aac", 64_000) == (64,)
    assert select_aac_ladder("opus", 32_000) == (64,)
    assert select_aac_ladder("mp3", None) == (64, 128)
    assert select_aac_ladder("flac", None, [96, 192]) == (96, 192)


def test_normalize_bitrate_ladder_rejects_empty_or_non_positive() -> None:
    assert normalize_bitrate_ladder([320, 64, 128, 128]) == (64, 128, 320)
    with pytest.raises(ValueError):
        normalize_bitrate_ladder([])
    with pytest.raises(ValueError):
        normalize_bitrate_ladder([64, 0])


def test_settings_parses_comma_separated_transcode_bitrates() -> None:
    settings = Settings(transcode_aac_bitrates_kbps="64, 128")  # type: ignore[arg-type]
    assert settings.transcode_aac_bitrates_kbps == [64, 128]


def test_build_ffmpeg_hls_command_matches_reference_flags(tmp_path: Path) -> None:
    cmd = build_ffmpeg_hls_command(tmp_path / "source.flac", tmp_path / "128k", 128)
    assert cmd[0] == "ffmpeg"
    assert "-c:a" in cmd and cmd[cmd.index("-c:a") + 1] == "aac"
    assert cmd[cmd.index("-b:a") + 1] == "128k"
    assert cmd[cmd.index("-hls_time") + 1] == "6"
    assert cmd[cmd.index("-hls_segment_type") + 1] == "fmp4"
    assert cmd[cmd.index("-hls_flags") + 1] == "independent_segments"
    assert cmd[cmd.index("-hls_fmp4_init_filename") + 1] == "init.mp4"
    assert cmd[-1].endswith("128k/index.m3u8")


def test_parse_hls_duration_ms_sums_extinf_tags() -> None:
    playlist = (
        "#EXTM3U\n"
        "#EXT-X-VERSION:7\n"
        "#EXTINF:6.000000,\n"
        "seg_00000.m4s\n"
        "#EXTINF:1.250000,\n"
        "seg_00001.m4s\n"
        "#EXT-X-ENDLIST\n"
    )
    assert parse_hls_duration_ms(playlist) == 7250


def test_transcode_error_handling_on_timeout_and_nonzero_exit(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def _timeout(*_args: Any, **_kwargs: Any) -> Any:
        raise subprocess.TimeoutExpired(cmd=["ffmpeg"], timeout=1.0)

    monkeypatch.setattr(subprocess, "run", _timeout)
    with pytest.raises(TranscodeError, match="timed out"):
        transcode_aac_variant(tmp_path / "in.flac", tmp_path / "out", 128, timeout_seconds=1.0)

    def _fail(*_args: Any, **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(
            args=["ffmpeg"], returncode=1, stdout="", stderr="bad input"
        )

    monkeypatch.setattr(subprocess, "run", _fail)
    with pytest.raises(TranscodeError, match="failed"):
        transcode_aac_variant(tmp_path / "in.flac", tmp_path / "out", 128)


# ---------------------------------------------------------------- real FFmpeg transcoding
def test_real_ffmpeg_generates_aac_fmp4_hls_renditions_from_lossless_source(tmp_path: Path) -> None:
    source = _generate_sine(tmp_path / "source.flac", duration_s=7.0, codec="flac")
    probe = probe_audio_file(source)
    out_dir = tmp_path / "hls"

    renditions = transcode_hls_aac(source, out_dir, probe)
    assert [r.bitrate_kbps for r in renditions] == [64, 128, 320]

    for rendition in renditions:
        assert rendition.playlist_path.is_file()
        assert rendition.init_path.is_file()
        assert rendition.segment_count >= 2  # 7 s / 6 s -> 2 segments
        assert all(seg.is_file() and seg.stat().st_size > 0 for seg in rendition.segment_paths)

        playlist_text = rendition.playlist_path.read_text(encoding="utf-8")
        assert "#EXT-X-VERSION:7" in playlist_text
        assert "#EXT-X-PLAYLIST-TYPE:VOD" in playlist_text
        assert '#EXT-X-MAP:URI="init.mp4"' in playlist_text
        assert "#EXT-X-ENDLIST" in playlist_text
        assert abs(rendition.duration_ms - probe.duration_ms) <= 500

        # Actual encoded bitrate within reasonable AAC-LC tolerance of target.
        actual_kbps = (rendition.size_bytes * 8.0) / (rendition.duration_ms / 1000.0) / 1000.0
        assert rendition.bitrate_kbps * 0.5 <= actual_kbps <= rendition.bitrate_kbps * 1.5


def test_real_ffmpeg_omits_renditions_above_lossy_source_bitrate(tmp_path: Path) -> None:
    source = _generate_sine(
        tmp_path / "source128.mp3", duration_s=3.0, codec="libmp3lame", bitrate="128k"
    )
    probe = probe_audio_file(source)
    out_dir = tmp_path / "hls-128"

    renditions = transcode_hls_aac(source, out_dir, probe)
    assert [r.bitrate_kbps for r in renditions] == [64, 128]
    assert not (out_dir / "320k").exists()
