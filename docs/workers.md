# Background Workers (`app.worker`)

Sonara runs asynchronous audio validation and FFmpeg HLS transcoding in Celery workers backed by Redis (`CELERY_BROKER_URL` / `CELERY_RESULT_BACKEND`).

## Queues and Routing (`app/worker/queues.py`)
- **`default`**: lightweight operational/maintenance tasks (e.g. `system.ping`, `uploads.cleanup_abandoned_uploads`).
- **`transcode`**: CPU- and disk-intensive audio probing and FFmpeg transcoding tasks (e.g. `uploads.process_upload`).
- Routing is configured declaratively via `TASK_ROUTES` on `celery_app`.

## Reliability and Resource Controls (`app/worker/celery_app.py`)
- **`task_acks_late=True`** and **`task_reject_on_worker_lost=True`**: if a worker crashes mid-transcode, the message is redelivered rather than lost.
- **`worker_prefetch_multiplier=1`**: workers pull one task at a time so long FFmpeg jobs do not starve sibling workers.
- **Time limits**: default `task_soft_time_limit=600` (10 min) and `task_time_limit=660` (11 min).
- **Retries/backoff & failure handling**:
  - `uploads.process_upload` (`ProcessUploadTask`) retries transient errors (`ConnectionError`, `TimeoutError`, `StorageError`) with exponential backoff (`retry_backoff=True`, `retry_backoff_max=60`, `retry_jitter=True`, `max_retries=3`).
  - Permanent audio probe/transcode errors mark the `song_assets` row `REJECTED` (preserving an active `READY` song when processing a re-upload) and set non-`READY` songs to `FAILED` with a safe `status_reason`.
  - When transient retries exhaust or `SoftTimeLimitExceeded` fires, `ProcessUploadTask.on_failure` marks a `PROCESSING` song `FAILED` with a sanitized `status_reason` while leaving `asset.status = UPLOADED` so artists/admins can retry via `POST /api/v1/songs/{song_id}/retry`.
  - All downloaded originals and generated HLS outputs live inside a per-job `TemporaryDirectory` cleaned on both success and failure; published artifacts are uploaded to `sonara-media` (`media/{song_id}/v{version}/aac/...`) with `Cache-Control: public, max-age=31536000, immutable` on `init.mp4`/`seg_*.m4s` and `public, max-age=300` on playlists, then committed in one DB transaction.
- **Periodic cleanup (`uploads.cleanup_abandoned_uploads`)**: scheduled hourly in `beat_schedule` (`crontab(minute=15)`), removing `PENDING_UPLOAD` assets older than `ABANDONED_UPLOAD_TTL_HOURS` (default `24`), their uncompleted objects in `sonara-originals`, and empty `UPLOADING` draft songs (`SKIP LOCKED`).
- **JSON-only serialization**: tasks accept UUID strings and primitive JSON arguments (never ORM objects).
- **DB session isolation**: tasks open a short-lived SQLAlchemy session per attempt via `task_session()` and never hold a session open across retries.
- **Logging context**: `SonaraTask` binds `task_id` and `task_name` to a `ContextVar` (`get_task_log_context()`) and emits start/finish/retry/failure logs.

## Running Locally
```bash
make worker
# or directly:
cd backend && .venv311/bin/celery -A app.worker.celery_app:celery_app worker --loglevel=INFO -Q default,transcode
```

## Queue Interface (`app/modules/uploads/queue.py`)
- FastAPI handlers enqueue through the `ProcessingQueue` Protocol (`get_processing_queue` DI):
  - `CeleryProcessingQueue` (default in production/runtime): dispatches `uploads.process_upload` to the `transcode` queue and maps broker failures to `QueueError` (`503 queue_unavailable`).
  - `InMemoryProcessingQueue`: test double used in unit and API tests.

## Worker Metrics Path
- Upload processing tasks record `processing_jobs_total` (`ready`, `failed`, `retried`) and `processing_duration_seconds` (`probe`, `transcode`, `package`, `upload`) inside the worker process (`app.modules.observability.service`).
- Because Celery workers run in separate OS processes from FastAPI, scrape worker metrics either via a dedicated internal worker Prometheus HTTP server or `prometheus_client` multiprocess mode (`PROMETHEUS_MULTIPROC_DIR`); `celery_queue_depth` (`default`, `transcode`) is sampled from Redis directly by `GET /metrics`.
