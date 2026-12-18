"""Unit tests for T45 load-testing and FFmpeg benchmark helpers."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from scripts.load.benchmark_api import percentile, summarize_latencies  # noqa: E402
from scripts.load.benchmark_ffmpeg import run_ffmpeg_benchmark  # noqa: E402


def test_percentile_and_summarize_latencies() -> None:
    assert percentile([], 95.0) == 0.0
    assert percentile([42.0], 95.0) == 42.0
    assert percentile([10.0, 20.0, 30.0, 40.0], 50.0) == 25.0

    summary = summarize_latencies(
        name="sample",
        latencies_ms=[10.0, 20.0, 30.0, 40.0],
        errors=1,
        elapsed_seconds=2.0,
        concurrency=4,
    )
    assert summary.requests == 5
    assert summary.errors == 1
    assert summary.error_rate_pct == pytest.approx(20.0)
    assert summary.rps == pytest.approx(2.5)
    assert summary.p50_ms == pytest.approx(25.0)
    assert summary.max_ms == pytest.approx(40.0)


def test_ffmpeg_benchmark_smoke() -> None:
    if shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None:
        pytest.skip("ffmpeg/ffprobe not installed")
    res = run_ffmpeg_benchmark(duration_seconds=2.0, bitrates_kbps=(64,))
    assert res.duration_seconds == 2.0
    assert res.total_encode_seconds > 0.0
    assert res.aggregate_speedup_x > 1.0
    assert res.total_output_bytes > 0
