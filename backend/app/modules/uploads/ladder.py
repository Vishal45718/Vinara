"""Bitrate ladder selection for adaptive HLS renditions (never upscale lossy sources)."""

from __future__ import annotations

from collections.abc import Sequence

DEFAULT_AAC_BITRATES_KBPS: tuple[int, ...] = (64, 128, 320)
_BITRATE_TOLERANCE_KBPS = 8.0
_UNKNOWN_LOSSY_MAX_KBPS = 128

LOSSLESS_AUDIO_CODECS: frozenset[str] = frozenset(
    {
        "flac",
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


def normalize_bitrate_ladder(bitrates: Sequence[int] | None) -> tuple[int, ...]:
    """Return a sorted, deduplicated tuple of positive bitrate rungs in kbps."""
    source = DEFAULT_AAC_BITRATES_KBPS if bitrates is None else bitrates
    cleaned = sorted({int(rate) for rate in source})
    if not cleaned or any(rate <= 0 for rate in cleaned):
        raise ValueError("Configured bitrate ladder must contain positive integers.")
    return tuple(cleaned)


def select_aac_ladder(
    codec_name: str,
    source_bit_rate_bps: int | None,
    configured_bitrates: Sequence[int] | None = None,
) -> tuple[int, ...]:
    """Select AAC rendition bitrates capped by source quality.

    Lossless sources receive the full configured ladder. Lossy sources omit any rung
    above their source bitrate (with a small framing tolerance), always keeping at least
    the lowest configured rung.
    """
    ladder = normalize_bitrate_ladder(configured_bitrates)
    if codec_name.strip().lower() in LOSSLESS_AUDIO_CODECS:
        return ladder

    if source_bit_rate_bps is None or source_bit_rate_bps <= 0:
        capped = tuple(rate for rate in ladder if rate <= _UNKNOWN_LOSSY_MAX_KBPS)
        return capped or (ladder[0],)

    source_kbps = source_bit_rate_bps / 1000.0
    capped = tuple(rate for rate in ladder if rate <= source_kbps + _BITRATE_TOLERANCE_KBPS)
    return capped or (ladder[0],)
