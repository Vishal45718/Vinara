# Sonara Production Deployment Guide

This guide covers deploying Sonara from a clean checkout using the actual configuration in `backend/app/core/config.py`, `docker-compose.yml`, `infra/edge/`, and `frontend/`.

## 1. Topology

```
Clients ──► TLS / Reverse Proxy ──┬──► Next.js (frontend, port 3000)
                                  ├──► FastAPI API (uvicorn, port 8000)
                                  └──► CDN / Edge Proxy (CloudFront OAC or infra/edge, port 9080)
                                            │
         ┌──────────────────────────────────┴────────────────────────┐
         ▼                                                           ▼
  PostgreSQL 16 (+ read replica / PgBouncer)                  S3 / MinIO
  Redis / Valkey (cache, rate limits, Celery broker)          - sonara-originals (private)
         ▲                                                    - sonara-media (private, CDN OAC)
         └── Celery workers (-Q default,transcode) + Beat
```

- **Stateless API (`backend/app/main.py`):** Run behind a TLS-terminating reverse proxy that sets `X-Forwarded-For` / normalizes peer IPs. `APP_ENV=production` disables `/docs`, `/redoc`, and `/openapi.json`.
- **Celery Workers (`backend/app/worker/celery_app.py`):** Run separate worker pools for `transcode` (CPU/FFmpeg-bound, `concurrency` = vCPUs, non-root user) and `default` (cleanup/rollups), plus one Celery Beat scheduler for `uploads.cleanup_abandoned` (hourly) and `analytics.run_daily_rollups` (nightly).
- **Edge / CDN (`infra/edge/edge_proxy.py` or CloudFront):** Audio segments never pass through FastAPI (ADR-009). Production uses CloudFront + S3 Origin Access Control (see `infra/edge/README.md`).

## 2. Environment & Secrets Checklist

All backend settings are loaded via `Settings` (`backend/app/core/config.py`). Never commit `.env`.

### Required Outside `local` / `test`
`Settings.validate_security_settings()` refuses startup if any of these are missing or `< 32` bytes:
- `APP_ENV=production` (or `staging`)
- `JWT_SECRET_KEY` (`>= 32` random bytes)
- `STREAM_SIGNING_SECRET` (`>= 32` random bytes)
- `DATABASE_URL` (PostgreSQL 16 `postgresql+psycopg://...`)
- `REDIS_URL`, `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND`
- `S3_ENDPOINT_URL`, `S3_PUBLIC_ENDPOINT_URL`, `S3_REGION`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`, `S3_BUCKET_ORIGINALS`, `S3_BUCKET_MEDIA`, `S3_FORCE_PATH_STYLE` (`false` on AWS S3, `true` on MinIO)
- `CDN_BASE_URL` (public HTTPS CDN origin)
- `CORS_ORIGINS` (comma-separated explicit origins; never `*` with credentials)

### Optional Security, Observability & Limits
- **Key rotation:** `JWT_PREVIOUS_SECRET_KEYS`, `STREAM_PREVIOUS_SIGNING_SECRETS` (comma-separated; `>= 32` bytes each outside `local`/`test`).
- **Logging & metrics:** `LOG_FORMAT=json`, `LOG_LEVEL=INFO`, `METRICS_ENABLED=true`, `METRICS_BEARER_TOKEN` (recommended), `METRICS_ALLOW_PUBLIC=false`, `HEALTHCHECK_TIMEOUT_SECONDS=2`.
- **Error tracking:** `ERROR_TRACKING_ENABLED=true`, `SENTRY_DSN` (backend/worker), `NEXT_PUBLIC_ERROR_TRACKING_ENABLED`, `NEXT_PUBLIC_SENTRY_DSN` (frontend public DSN only).
- **Rate limits & quotas:** `RATE_LIMITS_ENABLED=true`, `AUTH_RATE_LIMIT_REQUESTS=10`, `AUTH_RATE_LIMIT_WINDOW_SECONDS=60`, `USER_WRITE_RATE_LIMIT_REQUESTS=60`, `SEARCH_RATE_LIMIT_REQUESTS=60`, `PLAYBACK_EVENT_RATE_LIMIT_REQUESTS=60`, `ARTIST_DAILY_UPLOAD_LIMIT=10`, `ARTIST_DAILY_UPLOAD_BYTES_LIMIT=1073741824`.
- **Frontend build/runtime:** `NEXT_PUBLIC_API_BASE_URL` (public API origin).

## 3. Database Migrations & Rollback

Migrations are run as a **release step** before rolling out new API/worker containers—never inside API startup.

```bash
# 1. Verify current schema state
cd backend && .venv311/bin/alembic current

# 2. Apply pending migrations (0001..0009)
cd backend && .venv311/bin/alembic upgrade head

# 3. Verify no pending model drift
cd backend && .venv311/bin/alembic check
```

**Rollback:**
```bash
# Roll back one revision (take a backup first if data-destructive)
cd backend && .venv311/bin/alembic downgrade -1
```

## 4. Docker Compose Reference (Staging / Local Verification)

```bash
# Start infra (PostgreSQL, Redis, MinIO, bucket init, edge proxy)
make up

# Optional: start containerized API + worker alongside infra
docker compose --profile app up -d --build
```

- API liveness: `GET /health` → `200 {"status": "ok"}`
- API readiness: `GET /ready` → `200` when PostgreSQL, Redis, both S3 buckets (`HEAD Bucket`), and a Celery worker ping succeed; `503` otherwise (`docs/operations.md`).
- Worker liveness: `celery -A app.worker.celery_app:celery_app inspect --timeout=2 ping`

## 5. Scaling & Cost Notes

- **API workers:** Each Uvicorn worker holds `pool_size=10, max_overflow=10` (`backend/app/db/session.py`). Keep `total_workers × 20 < PostgreSQL max_connections` or place PgBouncer in transaction mode in front of PostgreSQL.
- **Transcode workers:** Measured AAC fMP4 HLS encode speed is **80.2× real-time** per core (`docs/performance.md`). Scale `transcode` worker replicas horizontally on queue depth (`celery_queue_depth{queue="transcode"}`).
- **Storage & CDN:** Baseline 30M-song storage is **542 TB** logical (`context/03-capacity-planning.md`), or **272 TB** with lazy 320 kbps generation. Serve all HLS manifests/segments via CDN with immutable segment caching (`max-age=31536000, immutable`).
