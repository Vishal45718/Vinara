"""Audio probing and validation using `ffprobe` (never shell=True)."""

from __future__ import annotations

import json
import logging
import math
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

MAX_DURATION_MS = 20 * 60 * 1000  # 20 minutes (context/07)
FFPROBE_TIMEOUT_SECONDS = 30.0

ALLOWED_AUDIO_CODECS: frozenset[str] = frozenset(
    {
        "mp3",
        "aac",
        "flac",
        "vorbis",
        "opus",
        "alac",
        "pcm_u8",
        "pcm_s16le",
        "pcm_s16be",
        "pcm_s24le",
        "pcm_s24be",
        "pcm_s32le",
        "pcm_s32be",
        "pcm_f32le",
        "pcm_f64le",
    }
)


class AudioValidationError(Exception):
    """Permanent validation failure carrying a short, user-safe reason."""

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


@dataclass(frozen=True)
class AudioProbeResult:
    codec_name: str
    format_name: str
    duration_ms: int
    bit_rate: int | None
    sample_rate: int | None
    channels: int | None
    raw_probe: dict[str, Any]


def run_ffprobe(path: Path, *, timeout_seconds: float = FFPROBE_TIMEOUT_SECONDS) -> dict[str, Any]:
    """Execute `ffprobe` with an argument list and return parsed JSON output."""
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_streams",
        "-show_format",
        "-of",
        "json",
        str(path),
    ]
    try:
        proc = subprocess.run(  # noqa: S603
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        logger.warning("ffprobe timed out path=%s timeout=%s", path.name, timeout_seconds)
        raise AudioValidationError("Audio inspection timed out.") from exc

    if proc.returncode != 0:
        logger.info(
            "ffprobe failed path=%s returncode=%s stderr=%s",
            path.name,
            proc.returncode,
            proc.stderr.strip()[:500],
        )
        raise AudioValidationError("Uploaded file is not a valid audio file.")

    try:
        parsed = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        logger.warning("ffprobe returned invalid JSON path=%s", path.name)
        raise AudioValidationError("Uploaded file could not be inspected.") from exc

    if not isinstance(parsed, dict):
        raise AudioValidationError("Uploaded file could not be inspected.")
    return parsed


def validate_probe_output(payload: dict[str, Any]) -> AudioProbeResult:
    """Validate `ffprobe` JSON metadata against audio codec, stream, and duration rules."""
    streams = payload.get("streams")
    fmt = payload.get("format")
    if not isinstance(streams, list) or not isinstance(fmt, dict):
        raise AudioValidationError("Uploaded file metadata is incomplete.")

    for stream in streams:
        if not isinstance(stream, dict):
            continue
        if stream.get("codec_type") == "video":
            disposition = stream.get("disposition")
            is_attached_pic = isinstance(disposition, dict) and bool(
                disposition.get("attached_pic")
            )
            if not is_attached_pic:
                raise AudioValidationError("Video streams are not supported.")

    audio_streams = [
        stream
        for stream in streams
        if isinstance(stream, dict) and stream.get("codec_type") == "audio"
    ]
    if not audio_streams:
        raise AudioValidationError("Uploaded file contains no audio stream.")

    primary = audio_streams[0]
    codec_raw = primary.get("codec_name")
    codec_name = codec_raw.strip().lower() if isinstance(codec_raw, str) else ""
    if codec_name not in ALLOWED_AUDIO_CODECS:
        raise AudioValidationError("Unsupported audio codec.")

    duration_seconds = _parse_positive_float(primary.get("duration")) or _parse_positive_float(
        fmt.get("duration")
    )
    if duration_seconds is None:
        raise AudioValidationError("Audio duration must be greater than zero.")

    duration_ms = round(duration_seconds * 1000)
    if duration_ms <= 0:
        raise AudioValidationError("Audio duration must be greater than zero.")
    if duration_ms > MAX_DURATION_MS:
        raise AudioValidationError("Audio duration exceeds the 20-minute limit.")

    bit_rate = _parse_positive_int(primary.get("bit_rate")) or _parse_positive_int(
        fmt.get("bit_rate")
    )
    sample_rate = _parse_positive_int(primary.get("sample_rate"))
    channels = _parse_positive_int(primary.get("channels"))
    format_raw = fmt.get("format_name")
    format_name = format_raw.strip().lower() if isinstance(format_raw, str) else "unknown"

    raw_probe: dict[str, Any] = {
        "codec": codec_name,
        "format": format_name,
        "duration_ms": duration_ms,
        "duration_seconds": round(duration_seconds, 3),
        "bit_rate": bit_rate,
        "sample_rate": sample_rate,
        "channels": channels,
    }
    return AudioProbeResult(
        codec_name=codec_name,
        format_name=format_name,
        duration_ms=duration_ms,
        bit_rate=bit_rate,
        sample_rate=sample_rate,
        channels=channels,
        raw_probe=raw_probe,
    )


def probe_audio_file(
    path: Path, *, timeout_seconds: float = FFPROBE_TIMEOUT_SECONDS
) -> AudioProbeResult:
    """Validate file size > 0, run `ffprobe`, and validate the resulting audio metadata."""
    if not path.is_file() or path.stat().st_size <= 0:
        raise AudioValidationError("Uploaded file is empty.")
    payload = run_ffprobe(path, timeout_seconds=timeout_seconds)
    return validate_probe_output(payload)


def _parse_positive_float(value: object) -> float | None:
    if value is None:
        return None
    try:
        parsed = float(str(value))
    except ValueError:
        return None
    if not math.isfinite(parsed) or parsed <= 0:
        return None
    return parsed


def _parse_positive_int(value: object) -> int | None:
    if value is None:
        return None
    try:
        parsed = int(str(value))
    except ValueError:
        return None
    return parsed if parsed > 0 else None
