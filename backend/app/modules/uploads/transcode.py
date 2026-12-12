"""FFmpeg AAC HLS (fMP4) transcoder (runs only inside Celery workers; no shell)."""

from __future__ import annotations

import logging
import re
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from app.modules.uploads.ladder import select_aac_ladder
from app.modules.uploads.probe import AudioProbeResult

logger = logging.getLogger(__name__)

HLS_SEGMENT_TIME_SECONDS = 6
DEFAULT_TRANSCODE_TIMEOUT_SECONDS = 300.0
_EXTINF_RE = re.compile(r"^#EXTINF:([0-9]+(?:\.[0-9]+)?),")


class TranscodeError(Exception):
    """Permanent transcode failure carrying a short, user-safe reason."""

    def __init__(self, reason: str, *, bitrate_kbps: int | None = None) -> None:
        self.reason = reason
        self.bitrate_kbps = bitrate_kbps
        super().__init__(reason)


@dataclass(frozen=True)
class TranscodedRendition:
    bitrate_kbps: int
    codec: str
    container: str
    output_dir: Path
    playlist_path: Path
    init_path: Path
    segment_paths: tuple[Path, ...]
    segment_count: int
    duration_ms: int
    size_bytes: int


def build_ffmpeg_hls_command(source_path: Path, variant_dir: Path, bitrate_kbps: int) -> list[str]:
    """Build the arg-list FFmpeg command for one AAC fMP4 HLS rendition (context/07)."""
    segment_pattern = str(variant_dir / "seg_%05d.m4s")
    playlist_path = str(variant_dir / "index.m3u8")
    return [
        "ffmpeg",
        "-nostdin",
        "-hide_banner",
        "-v",
        "error",
        "-i",
        str(source_path),
        "-map",
        "0:a:0",
        "-vn",
        "-c:a",
        "aac",
        "-profile:a",
        "aac_low",
        "-b:a",
        f"{bitrate_kbps}k",
        "-ar",
        "44100",
        "-ac",
        "2",
        "-f",
        "hls",
        "-hls_time",
        str(HLS_SEGMENT_TIME_SECONDS),
        "-hls_playlist_type",
        "vod",
        "-hls_segment_type",
        "fmp4",
        "-hls_flags",
        "independent_segments",
        "-hls_fmp4_init_filename",
        "init.mp4",
        "-hls_segment_filename",
        segment_pattern,
        playlist_path,
    ]


def parse_hls_duration_ms(playlist_text: str) -> int:
    """Sum `#EXTINF` segment durations in milliseconds from a VOD media playlist."""
    total_seconds = 0.0
    for line in playlist_text.splitlines():
        match = _EXTINF_RE.match(line.strip())
        if match:
            total_seconds += float(match.group(1))
    return round(total_seconds * 1000)


def transcode_aac_variant(
    source_path: Path,
    output_root: Path,
    bitrate_kbps: int,
    *,
    timeout_seconds: float = DEFAULT_TRANSCODE_TIMEOUT_SECONDS,
) -> TranscodedRendition:
    """Transcode `source_path` into `<output_root>/<bitrate>k/{index.m3u8,init.mp4,seg_*.m4s}`."""
    variant_dir = output_root / f"{bitrate_kbps}k"
    variant_dir.mkdir(parents=True, exist_ok=True)
    cmd = build_ffmpeg_hls_command(source_path, variant_dir, bitrate_kbps)

    try:
        proc = subprocess.run(  # noqa: S603
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        logger.warning("ffmpeg timed out bitrate=%sk timeout=%s", bitrate_kbps, timeout_seconds)
        raise TranscodeError("Audio transcoding timed out.", bitrate_kbps=bitrate_kbps) from exc

    if proc.returncode != 0:
        logger.error(
            "ffmpeg failed bitrate=%sk returncode=%s stderr=%s",
            bitrate_kbps,
            proc.returncode,
            proc.stderr.strip()[:500],
        )
        raise TranscodeError("Audio transcoding failed.", bitrate_kbps=bitrate_kbps)

    playlist_path = variant_dir / "index.m3u8"
    init_path = variant_dir / "init.mp4"
    segment_paths = tuple(sorted(variant_dir.glob("seg_*.m4s")))
    if not playlist_path.is_file() or not init_path.is_file() or not segment_paths:
        raise TranscodeError(
            "Audio transcoding produced incomplete HLS output.", bitrate_kbps=bitrate_kbps
        )

    playlist_text = playlist_path.read_text(encoding="utf-8")
    duration_ms = parse_hls_duration_ms(playlist_text)
    if duration_ms <= 0:
        raise TranscodeError(
            "Audio transcoding produced zero-duration output.", bitrate_kbps=bitrate_kbps
        )

    size_bytes = sum(path.stat().st_size for path in (init_path, *segment_paths))
    return TranscodedRendition(
        bitrate_kbps=bitrate_kbps,
        codec="aac",
        container="hls_fmp4",
        output_dir=variant_dir,
        playlist_path=playlist_path,
        init_path=init_path,
        segment_paths=segment_paths,
        segment_count=len(segment_paths),
        duration_ms=duration_ms,
        size_bytes=size_bytes,
    )


def transcode_hls_aac(
    source_path: Path,
    output_root: Path,
    probe: AudioProbeResult,
    *,
    configured_bitrates: Sequence[int] | None = None,
    timeout_seconds: float = DEFAULT_TRANSCODE_TIMEOUT_SECONDS,
) -> list[TranscodedRendition]:
    """Select the bitrate ladder from `probe` and transcode each AAC fMP4 HLS rendition."""
    ladder = select_aac_ladder(probe.codec_name, probe.bit_rate, configured_bitrates)
    return [
        transcode_aac_variant(
            source_path,
            output_root,
            bitrate_kbps,
            timeout_seconds=timeout_seconds,
        )
        for bitrate_kbps in ladder
    ]
