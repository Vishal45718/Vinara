"""HLS master playlist rendering and cache/content-type constants (RFC 8216)."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from app.modules.uploads.transcode import TranscodedRendition
from app.platform.storage.keys import validate_storage_key

AAC_LC_CODECS = "mp4a.40.2"
PLAYLIST_CONTENT_TYPE = "application/vnd.apple.mpegurl"
FMP4_MEDIA_CONTENT_TYPE = "audio/mp4"
PLAYLIST_CACHE_CONTROL = "public, max-age=300"
IMMUTABLE_MEDIA_CACHE_CONTROL = "public, max-age=31536000, immutable"

_EXTINF_RE = re.compile(r"^#EXTINF:([0-9]+(?:\.[0-9]+)?),")


@dataclass(frozen=True)
class ManifestVariant:
    """Metadata describing one rendition entry inside an HLS master playlist."""

    bitrate_kbps: int
    playlist_uri: str
    bandwidth_bps: int
    average_bandwidth_bps: int
    codecs: str = AAC_LC_CODECS


def _extract_segment_bitrates(rendition: TranscodedRendition) -> list[int]:
    """Compute per-segment bitrates (bits/sec) from `#EXTINF` durations and `.m4s` sizes."""
    lines = [
        line.strip() for line in rendition.playlist_path.read_text(encoding="utf-8").splitlines()
    ]
    bitrates: list[int] = []
    pending_duration_s: float | None = None
    for line in lines:
        if not line:
            continue
        match = _EXTINF_RE.match(line)
        if match:
            pending_duration_s = float(match.group(1))
            continue
        if line.startswith("#") or pending_duration_s is None:
            continue
        duration_s = pending_duration_s
        pending_duration_s = None
        if duration_s <= 0:
            continue
        seg_name = Path(line).name
        if seg_name != line:
            continue
        seg_path = rendition.output_dir / seg_name
        if seg_path.is_file():
            bitrates.append(round((seg_path.stat().st_size * 8) / duration_s))
    return bitrates


def build_manifest_variant(rendition: TranscodedRendition) -> ManifestVariant:
    """Compute RFC 8216 peak and average bandwidth attributes for a transcoded AAC rendition."""
    if rendition.duration_ms <= 0:
        raise ValueError("Rendition duration_ms must be positive.")
    total_segment_bytes = sum(path.stat().st_size for path in rendition.segment_paths)
    avg_bps = max(1, round((total_segment_bytes * 8) / (rendition.duration_ms / 1000.0)))
    target_bps = rendition.bitrate_kbps * 1000
    segment_bitrates = _extract_segment_bitrates(rendition)
    peak_bps = (
        max(avg_bps, target_bps, *segment_bitrates)
        if segment_bitrates
        else max(avg_bps, target_bps)
    )
    return ManifestVariant(
        bitrate_kbps=rendition.bitrate_kbps,
        playlist_uri=validate_storage_key(
            f"{rendition.bitrate_kbps}k/{rendition.playlist_path.name}"
        ),
        bandwidth_bps=peak_bps,
        average_bandwidth_bps=avg_bps,
        codecs=AAC_LC_CODECS,
    )


def render_master_playlist(variants: Sequence[ManifestVariant]) -> str:
    """Render an HLS v7 master playlist referencing relative variant playlists."""
    if not variants:
        raise ValueError("At least one rendition is required to render a master playlist.")

    seen_uris: set[str] = set()
    lines = [
        "#EXTM3U",
        "#EXT-X-VERSION:7",
        "#EXT-X-INDEPENDENT-SEGMENTS",
    ]
    for variant in sorted(variants, key=lambda item: item.bitrate_kbps):
        if variant.bitrate_kbps <= 0:
            raise ValueError("Variant bitrate_kbps must be positive.")
        if (
            variant.average_bandwidth_bps <= 0
            or variant.bandwidth_bps < variant.average_bandwidth_bps
        ):
            raise ValueError("Variant BANDWIDTH must be >= AVERAGE-BANDWIDTH > 0.")
        uri = validate_storage_key(variant.playlist_uri)
        if uri in seen_uris:
            raise ValueError(f"Duplicate variant playlist URI in master playlist: {uri}")
        seen_uris.add(uri)

        codecs = variant.codecs.strip()
        if not codecs or '"' in codecs or any(ord(ch) < 32 for ch in codecs):
            raise ValueError("Invalid CODECS attribute for master playlist variant.")

        lines.append(
            f"#EXT-X-STREAM-INF:BANDWIDTH={variant.bandwidth_bps},"
            f"AVERAGE-BANDWIDTH={variant.average_bandwidth_bps},"
            f'CODECS="{codecs}"'
        )
        lines.append(uri)
    return "\n".join(lines) + "\n"


def write_master_playlist(output_root: Path, renditions: Sequence[TranscodedRendition]) -> Path:
    """Write `master.m3u8` under `output_root` for `renditions` and return its path."""
    variants = [build_manifest_variant(rendition) for rendition in renditions]
    content = render_master_playlist(variants)
    output_root.mkdir(parents=True, exist_ok=True)
    master_path = output_root / "master.m3u8"
    master_path.write_text(content, encoding="utf-8")
    return master_path
