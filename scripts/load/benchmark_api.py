#!/usr/bin/env python3
"""Concurrent HTTP load runner and rollup benchmark for Sonara (T45)."""

from __future__ import annotations

import argparse
import os
import random
import secrets
import socket
import subprocess
import sys
import time
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import httpx

_REPO_ROOT = Path(__file__).resolve().parents[2]
_BACKEND_DIR = _REPO_ROOT / "backend"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from scripts.load.seed_catalogue import SeededDataset, seed_benchmark_catalogue  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from app.modules.analytics.rollups import run_daily_rollup  # noqa: E402
from tests.support.database import admin_url, create_database, drop_database  # noqa: E402


@dataclass(frozen=True)
class ScenarioStats:
    name: str
    requests: int
    concurrency: int
    errors: int
    error_rate_pct: float
    rps: float
    p50_ms: float
    p95_ms: float
    p99_ms: float
    max_ms: float


def percentile(sorted_values: list[float], pct: float) -> float:
    """Compute linear-interpolated percentile on a non-empty sorted list."""
    if not sorted_values:
        return 0.0
    if len(sorted_values) == 1:
        return sorted_values[0]
    rank = (pct / 100.0) * (len(sorted_values) - 1)
    lo = int(rank)
    hi = min(lo + 1, len(sorted_values) - 1)
    frac = rank - lo
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * frac


def summarize_latencies(
    *,
    name: str,
    latencies_ms: list[float],
    errors: int,
    elapsed_seconds: float,
    concurrency: int,
) -> ScenarioStats:
    ordered = sorted(latencies_ms)
    total = len(ordered) + errors
    rps = total / max(elapsed_seconds, 1e-6)
    err_pct = (errors / total * 100.0) if total else 0.0
    return ScenarioStats(
        name=name,
        requests=total,
        concurrency=concurrency,
        errors=errors,
        error_rate_pct=err_pct,
        rps=rps,
        p50_ms=percentile(ordered, 50.0),
        p95_ms=percentile(ordered, 95.0),
        p99_ms=percentile(ordered, 99.0),
        max_ms=ordered[-1] if ordered else 0.0,
    )


def run_scenario(
    *,
    name: str,
    base_url: str,
    total_requests: int,
    concurrency: int,
    request_fn: Callable[[httpx.Client, int], httpx.Response],
    expected_statuses: set[int],
) -> ScenarioStats:
    latencies_ms: list[float] = []
    errors = 0

    def _worker(indices: list[int]) -> tuple[list[float], int]:
        local_lats: list[float] = []
        local_errs = 0
        with httpx.Client(base_url=base_url, timeout=10.0, trust_env=False) as client:
            for idx in indices:
                t0 = time.perf_counter()
                try:
                    resp = request_fn(client, idx)
                    dt_ms = (time.perf_counter() - t0) * 1000.0
                    if resp.status_code in expected_statuses:
                        local_lats.append(dt_ms)
                    else:
                        local_errs += 1
                except httpx.HTTPError:
                    local_errs += 1
        return local_lats, local_errs

    buckets: list[list[int]] = [[] for _ in range(concurrency)]
    for i in range(total_requests):
        buckets[i % concurrency].append(i)

    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        for lats, errs in pool.map(_worker, buckets):
            latencies_ms.extend(lats)
            errors += errs
    elapsed = time.perf_counter() - started
    return summarize_latencies(
        name=name,
        latencies_ms=latencies_ms,
        errors=errors,
        elapsed_seconds=elapsed,
        concurrency=concurrency,
    )


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_for_health(base_url: str, timeout_s: float = 15.0) -> None:
    deadline = time.perf_counter() + timeout_s
    with httpx.Client(base_url=base_url, timeout=2.0, trust_env=False) as client:
        while time.perf_counter() < deadline:
            try:
                res = client.get("/health")
                if res.status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            time.sleep(0.15)
    raise RuntimeError(f"Uvicorn did not become healthy at {base_url} within {timeout_s}s.")


def run_benchmark_suite(
    *,
    base_db_url: str,
    redis_url: str,
    concurrency: int = 16,
    requests_per_scenario: int = 200,
    num_artists: int = 20,
    albums_per_artist: int = 2,
    songs_per_album: int = 5,
    uvicorn_workers: int = 1,
) -> tuple[list[ScenarioStats], float]:
    url = make_url(base_db_url)
    load_db_name = f"sonara_load_{uuid.uuid4().hex[:8]}_test"
    load_db_url = url.set(database=load_db_name)
    adm_url = admin_url(load_db_url)
    jwt_secret = secrets.token_urlsafe(32)

    create_database(adm_url, load_db_name)
    proc: subprocess.Popen[str] | None = None
    try:
        alembic_cfg = Config(str(_BACKEND_DIR / "alembic.ini"))
        alembic_cfg.set_main_option("script_location", str(_BACKEND_DIR / "alembic"))
        alembic_cfg.set_main_option(
            "sqlalchemy.url",
            load_db_url.render_as_string(hide_password=False),
        )
        command.upgrade(alembic_cfg, "head")

        engine = create_engine(load_db_url, pool_pre_ping=True)
        SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
        with SessionLocal() as db:
            dataset: SeededDataset = seed_benchmark_catalogue(
                db,
                jwt_secret=jwt_secret,
                num_artists=num_artists,
                albums_per_artist=albums_per_artist,
                songs_per_album=songs_per_album,
                num_listeners=max(concurrency, 20),
            )
        engine.dispose()

        port = _free_port()
        base_url = f"http://127.0.0.1:{port}"
        env = {
            **os.environ,
            "APP_ENV": "test",
            "DATABASE_URL": load_db_url.render_as_string(hide_password=False),
            "REDIS_URL": redis_url,
            "JWT_SECRET_KEY": jwt_secret,
            "RATE_LIMITS_ENABLED": "false",
            "LOG_LEVEL": "WARNING",
        }
        proc = subprocess.Popen(  # noqa: S603
            [
                sys.executable,
                "-m",
                "uvicorn",
                "app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--workers",
                str(uvicorn_workers),
                "--log-level",
                "warning",
            ],
            cwd=str(_BACKEND_DIR),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        _wait_for_health(base_url)

        rng = random.Random(42)  # noqa: S311
        stats: list[ScenarioStats] = []

        stats.append(
            run_scenario(
                name="Catalogue song read (GET /songs/{id})",
                base_url=base_url,
                total_requests=requests_per_scenario,
                concurrency=concurrency,
                expected_statuses={200},
                request_fn=lambda c, i: c.get(
                    f"/api/v1/songs/{dataset.song_ids[i % len(dataset.song_ids)]}"
                ),
            )
        )
        stats.append(
            run_scenario(
                name="New releases (GET /discover/new-releases)",
                base_url=base_url,
                total_requests=requests_per_scenario,
                concurrency=concurrency,
                expected_statuses={200},
                request_fn=lambda c, _i: c.get("/api/v1/discover/new-releases?limit=20"),
            )
        )
        stats.append(
            run_scenario(
                name="Trending 7d (GET /trending)",
                base_url=base_url,
                total_requests=requests_per_scenario,
                concurrency=concurrency,
                expected_statuses={200},
                request_fn=lambda c, _i: c.get("/api/v1/trending?window=7d&limit=20"),
            )
        )
        stats.append(
            run_scenario(
                name="Search (GET /search)",
                base_url=base_url,
                total_requests=requests_per_scenario,
                concurrency=concurrency,
                expected_statuses={200},
                request_fn=lambda c, i: c.get(
                    "/api/v1/search",
                    params={
                        "q": dataset.search_terms[i % len(dataset.search_terms)],
                        "type": "all",
                        "limit": 10,
                    },
                ),
            )
        )
        stats.append(
            run_scenario(
                name="Stream auth (GET /songs/{id}/stream)",
                base_url=base_url,
                total_requests=requests_per_scenario,
                concurrency=concurrency,
                expected_statuses={200},
                request_fn=lambda c, i: c.get(
                    f"/api/v1/songs/{dataset.song_ids[i % len(dataset.song_ids)]}/stream",
                    headers={
                        "Authorization": (
                            f"Bearer {dataset.listener_tokens[i % len(dataset.listener_tokens)]}"
                        )
                    },
                ),
            )
        )

        occurred_at = datetime.now(UTC).isoformat()
        stats.append(
            run_scenario(
                name="Playback events batch (POST /playback/events, 10/batch)",
                base_url=base_url,
                total_requests=requests_per_scenario,
                concurrency=concurrency,
                expected_statuses={202},
                request_fn=lambda c, i: c.post(
                    "/api/v1/playback/events",
                    headers={
                        "Authorization": (
                            f"Bearer {dataset.listener_tokens[i % len(dataset.listener_tokens)]}"
                        )
                    },
                    json={
                        "events": [
                            {
                                "client_event_id": str(uuid.uuid4()),
                                "song_id": dataset.song_ids[(i + j) % len(dataset.song_ids)],
                                "version": 1,
                                "event_type": "complete",
                                "position_ms": 35_000,
                                "played_ms": 35_000 + rng.randint(0, 5_000),
                                "bitrate_kbps": 128,
                                "session_id": str(uuid.uuid4()),
                                "occurred_at": occurred_at,
                            }
                            for j in range(10)
                        ]
                    },
                ),
            )
        )

        # Measure daily rollup on the ingested batch
        engine = create_engine(load_db_url, pool_pre_ping=True)
        SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
        t0 = time.perf_counter()
        with SessionLocal() as db:
            run_daily_rollup(db, target_day=datetime.now(UTC).date())
        rollup_ms = (time.perf_counter() - t0) * 1000.0
        engine.dispose()

        return stats, rollup_ms
    finally:
        if proc is not None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
        drop_database(adm_url, load_db_name)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Sonara HTTP load & rollup benchmark.")
    parser.add_argument(
        "--database-url",
        default=os.environ.get(
            "TEST_DATABASE_URL",
            "postgresql+psycopg://sonara:local-test-placeholder@localhost:5433/sonara_test",
        ),
    )
    parser.add_argument(
        "--redis-url", default=os.environ.get("REDIS_URL", "redis://localhost:6379/0")
    )
    parser.add_argument("--concurrency", type=int, default=16)
    parser.add_argument("--requests", type=int, default=200)
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args()

    stats, rollup_ms = run_benchmark_suite(
        base_db_url=args.database_url,
        redis_url=args.redis_url,
        concurrency=args.concurrency,
        requests_per_scenario=args.requests,
        uvicorn_workers=args.workers,
    )
    print(
        "| Scenario | Reqs | Concurrency | Errors | RPS | p50 (ms) "
        "| p95 (ms) | p99 (ms) | max (ms) |"
    )
    print("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for s in stats:
        print(
            f"| {s.name} | {s.requests} | {s.concurrency} | {s.errors} ({s.error_rate_pct:.1f}%) "
            f"| {s.rps:.1f} | {s.p50_ms:.1f} | {s.p95_ms:.1f} | {s.p99_ms:.1f} | {s.max_ms:.1f} |"
        )
    print(f"\nDaily rollup (2,000 ingested events): {rollup_ms:.1f} ms")


if __name__ == "__main__":
    main()
