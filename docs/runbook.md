# Sonara Incident Runbook

## 1. Probes & Dashboards

- **Liveness:** `GET /health` (`200` if process is up; never touches dependencies).
- **Readiness:** `GET /ready` (`200` if PostgreSQL, Redis, both S3 buckets, and Celery worker ping succeed within `HEALTHCHECK_TIMEOUT_SECONDS`; `503` with per-check `ok`/`fail` otherwise; `Cache-Control: no-store`).
- **Metrics:** `GET /metrics` (protected by `METRICS_BEARER_TOKEN` or private/loopback IP allow-list; see `context/11-observability.md`).

### Starter Alerts (`context/11-observability.md`)
| Alert | Condition | First Action |
|---|---|---|
| Readiness degraded | `/ready` returning `503` > 2 min | Inspect `checks` JSON (`postgres`, `redis`, `storage`, `worker`) |
| Elevated 5xx | `http_requests_total{status_class="5xx"}` > 2% | Correlate `X-Request-ID` in JSON logs and Sentry/GlitchTip |
| High latency | `http_request_duration_seconds` p95 > 300 ms (10 min) | Check DB connection pool saturation & slow queries |
| Transcode backlog | `celery_queue_depth{queue="transcode"}` age > 15 min | Scale `transcode` workers; verify Redis & S3 reachability |
| Processing failures | `processing_jobs_total{outcome="failed"}` > 5% | Check worker logs for `ffprobe`/`ffmpeg` or S3 errors |

## 2. Common Incident Procedures

### A. `/ready` returns `503` (`worker: fail`)
1. Verify worker process is running and connected to `CELERY_BROKER_URL`.
2. Run `cd backend && .venv311/bin/celery -A app.worker.celery_app:celery_app inspect --timeout=2 ping`.
3. Restart worker service if broker connection dropped; verify `celery_queue_depth` drains.

### B. Redis Outage
- **Expected behavior (`context/08-security.md`):**
  - `/auth/*` and `POST /api/v1/songs/upload-init` quotas **fail closed** (`503 service_unavailable`) to prevent brute-force/quota bypass.
  - Authenticated user read/write/search/event limits **fail open** so playback and browsing stay up.
  - `GET /trending` falls back to PostgreSQL rollup queries when Redis cache is unavailable.
- Restore Redis connectivity and verify `/ready` returns `200`.

### C. Secret Rotation (`JWT_SECRET_KEY` or `STREAM_SIGNING_SECRET`)
Zero-downtime rotation is supported via dual-key verification (`docs/security-review.md`):
1. Move the current active key into `JWT_PREVIOUS_SECRET_KEYS` (or `STREAM_PREVIOUS_SIGNING_SECRETS`).
2. Set the new key (`>= 32` random bytes) in `JWT_SECRET_KEY` (or `STREAM_SIGNING_SECRET`).
3. Roll API, worker, and edge (`infra/edge/edge_proxy.py`) containers.
4. Wait longer than token TTL (15 min for JWT access tokens; 5 min for stream URLs), then remove the old key from `*_PREVIOUS_*` and re-roll.

### D. Failed Song Upload / Stuck `PROCESSING`
1. Check `songs.status` and `songs.status_reason` via `GET /api/v1/artists/me/songs`.
2. If transient S3/network error left the song `FAILED`, the owning artist or admin can re-trigger via `POST /api/v1/songs/{song_id}/retry`.
3. Abandoned `UPLOADING` assets (`> ABANDONED_UPLOAD_TTL_HOURS`, default 24 h) are cleaned automatically by the hourly `uploads.cleanup_abandoned` Celery beat task.
