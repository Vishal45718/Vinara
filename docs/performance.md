# Performance and Load Testing Report (T45)

Date: 2026-12-18
Environment: Linux host, Python `3.11.18` (`backend/.venv311`), PostgreSQL `16.6` (`localhost:5433`), Redis/Valkey (`localhost:6379`), FFmpeg `n9.1`, Uvicorn (`2` workers, `APP_ENV=test`, `RATE_LIMITS_ENABLED=false`, SQLAlchemy pool `pool_size=10, max_overflow=10`).

## 1. Benchmark Suite & How to Run

- **API & rollup load runner:** `scripts/load/benchmark_api.py`
  - Provisions an isolated `_test` PostgreSQL database, runs Alembic migrations (`head`), seeds 20 artists, 40 albums, 200 `READY` songs (with `song_assets`, `song_variants` at 64/128/320 kbps, `song_artists`), 20 listeners, and 7 days of `song_play_daily` rollups via `scripts/load/seed_catalogue.py`, launches `uvicorn`, runs concurrent HTTP scenarios, runs `run_daily_rollup`, and drops the temporary database.
  - Run: `backend/.venv311/bin/python scripts/load/benchmark_api.py --concurrency 16 --requests 200 --workers 2`
- **FFmpeg transcode benchmark:** `scripts/load/benchmark_ffmpeg.py`
  - Generates a 30s stereo 44.1 kHz WAV sine input and runs `transcode_hls_aac` sequentially across `64`, `128`, and `320` kbps.
  - Run: `backend/.venv311/bin/python scripts/load/benchmark_ffmpeg.py --duration-seconds 30`

## 2. Measured API & Rollup Results (`concurrency=16`, `200 req/scenario`, `2` uvicorn workers)

| Scenario | Reqs | Errors | RPS | p50 (ms) | p95 (ms) | p99 (ms) | max (ms) | Target (`02`) |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| Catalogue song read (`GET /api/v1/songs/{id}`) | 200 | 0 (0.0%) | 239.9 | 43.5 | 157.6 | 210.2 | 219.1 | p95 < 300 ms (**met**) |
| New releases (`GET /api/v1/discover/new-releases`) | 200 | 0 (0.0%) | 364.1 | 41.1 | 53.4 | 69.1 | 79.1 | p95 < 300 ms (**met**) |
| Trending 7d (`GET /api/v1/trending`) | 200 | 0 (0.0%) | 645.4 | 14.6 | 60.2 | 67.7 | 69.5 | p95 < 300 ms (**met**) |
| Search (`GET /api/v1/search`) | 200 | 0 (0.0%) | 217.8 | 61.2 | 85.8 | 93.7 | 97.0 | p95 < 300 ms (**met**) |
| Stream auth (`GET /api/v1/songs/{id}/stream`) | 200 | 0 (0.0%) | 236.3 | 47.9 | 97.7 | 135.6 | 159.9 | p95 < 200 ms (**met**) |
| Playback events (`POST /api/v1/playback/events`, 10/batch) | 200 | 0 (0.0%) | 202.2 (2,022 events/s) | 65.5 | 93.8 | 109.5 | 115.3 | — |

- **Daily rollup (`run_daily_rollup` on 2,000 ingested events):** **25.2 ms**

## 3. Measured FFmpeg Transcoding Benchmark (30s stereo 44.1 kHz WAV → AAC fMP4 HLS)

| Bitrate | Encode time (s) | Speedup vs real-time |
|---|---:|---:|
| 64 kbps | 0.346 s | 86.6× |
| 128 kbps | 0.340 s | 88.3× |
| 320 kbps | 0.435 s | 68.9× |
| **Aggregate (3 renditions)** | **1.122 s** | **80.2×** |

Total output size: `1,930,135` bytes. This measured `80.2×` rate replaces the initial `75×` assumption in `scripts/capacity_model.py` and `context/03-capacity-planning.md` (`65,625` core-hours for a 30M-song backfill).

## 4. Bottlenecks & Tuning Notes

- **Connection pooling (`backend/app/db/session.py`):** Each Uvicorn worker maintains `pool_size=10, max_overflow=10` (up to 20 DB connections/worker). Under `concurrency=16` across 2 workers, 0 pool exhaustion errors occurred; size `workers × (pool_size + max_overflow)` below PostgreSQL `max_connections` (or deploy PgBouncer in transaction mode at scale).
- **Trending cache:** Redis 5-minute TTL caching pushed `GET /trending` to `645.4 RPS` (`p50=14.6 ms`).
- **Playback ingestion:** Batching 10 events/request achieved `~2,022 events/sec` on 2 workers with `0%` errors, well above the `149–446 events/s` peak modelled in `context/03-capacity-planning.md`.
- **Search scale-out:** PostgreSQL FTS + `pg_trgm` meets `p95=85.8 ms` on the seeded dataset; at 30M songs, plan read-replica routing or OpenSearch migration via `SearchBackend` (ADR-008).
