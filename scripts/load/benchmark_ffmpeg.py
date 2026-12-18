#!/usr/bin/env python3
"""Benchmark FFmpeg AAC fMP4 HLS transcoding speed vs the 75x real-time assumption."""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
_BACKEND_DIR = _REPO_ROOT / "backend"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from app.modules.uploads.probe import probe_audio_file  # noqa: E402
from app.modules.uploads.transcode import transcode_hls_aac  # noqa: E402


@dataclass(frozen=True)
class FfmpegBenchmarkResult:
    duration_seconds: float
    total_encode_seconds: float
    aggregate_speedup_x: float
    per_bitrate_seconds: dict[int, float]
    per_bitrate_speedup_x: dict[int, float]
    total_output_bytes: int


def run_ffmpeg_benchmark(
    *,
    duration_seconds: float = 30.0,
    bitrates_kbps: tuple[int, ...] = (64, 128, 320),
) -> FfmpegBenchmarkResult:
    ffmpeg_bin = shutil.which("ffmpeg")
    if ffmpeg_bin is None:
        raise RuntimeError("ffmpeg binary is not installed or not on PATH.")

    with tempfile.TemporaryDirectory(prefix="sonara-ffmpeg-bench-") as tmp:
        tmp_path = Path(tmp)
        source_wav = tmp_path / "bench_source.wav"
        subprocess.run(  # noqa: S603
            [
                ffmpeg_bin,
                "-y",
                "-f",
                "lavfi",
                "-i",
                f"sine=frequency=440:duration={duration_seconds}",
                "-ar",
                "44100",
                "-ac",
                "2",
                str(source_wav),
            ],
            check=True,
            capture_output=True,
            timeout=60,
        )
        probe = probe_audio_file(source_wav)
        per_bitrate_seconds: dict[int, float] = {}
        per_bitrate_speedup_x: dict[int, float] = {}
        total_bytes = 0

        for bitrate in bitrates_kbps:
            out_dir = tmp_path / f"out_{bitrate}"
            started = time.perf_counter()
            renditions = transcode_hls_aac(
                source_wav,
                out_dir,
                probe,
                configured_bitrates=[bitrate],
                timeout_seconds=120.0,
            )
            elapsed = max(time.perf_counter() - started, 1e-6)
            per_bitrate_seconds[bitrate] = elapsed
            per_bitrate_speedup_x[bitrate] = duration_seconds / elapsed
            total_bytes += sum(r.size_bytes for r in renditions)

        total_encode_seconds = sum(per_bitrate_seconds.values())
        aggregate_speedup_x = (duration_seconds * len(bitrates_kbps)) / max(
            total_encode_seconds, 1e-6
        )
        return FfmpegBenchmarkResult(
            duration_seconds=duration_seconds,
            total_encode_seconds=total_encode_seconds,
            aggregate_speedup_x=aggregate_speedup_x,
            per_bitrate_seconds=per_bitrate_seconds,
            per_bitrate_speedup_x=per_bitrate_speedup_x,
            total_output_bytes=total_bytes,
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark FFmpeg AAC fMP4 HLS transcode speed.")
    parser.add_argument("--duration-seconds", type=float, default=30.0)
    args = parser.parse_args()

    res = run_ffmpeg_benchmark(duration_seconds=args.duration_seconds)
    print(
        f"Source duration: {res.duration_seconds:.1f}s | "
        f"Total encode (3 renditions): {res.total_encode_seconds:.3f}s | "
        f"Aggregate speed: {res.aggregate_speedup_x:.1f}x real-time | "
        f"Output bytes: {res.total_output_bytes:,}"
    )
    for kbps, sec in res.per_bitrate_seconds.items():
        print(f"  {kbps:>3} kbps: {sec:.3f}s ({res.per_bitrate_speedup_x[kbps]:.1f}x real-time)")


if __name__ == "__main__":
    main()
