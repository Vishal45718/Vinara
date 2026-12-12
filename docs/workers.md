# Background Workers (`app.worker`)

Sonara runs asynchronous audio validation and FFmpeg HLS transcoding in Celery workers backed by Redis (`CELERY_BROKER_URL` / `CELERY_RESULT_BACKEND`).

## Queues and Routing (`app/worker/queues.py`)
- **`default`**: lightweight operational/maintenance tasks (e.g. `system.ping`).
- **`transcode`**: CPU- and disk-intensive audio probing and FFmpeg transcoding tasks (e.g. `uploads.process_upload`).
- Routing is configured declaratively via `TASK_ROUTES` on `celery_app`.

## Reliability and Resource Controls (`app/worker/celery_app.py`)
- **`task_acks_late=True`** and **`task_reject_on_worker_lost=True`**: if a worker crashes mid-transcode, the message is redelivered rather than lost.
- **`worker_prefetch_multiplier=1`**: workers pull one task at a time so long FFmpeg jobs do not starve sibling workers.
- **Time limits**: default `task_soft_time_limit=600` (10 min) and `task_time_limit=660` (11 min).
- **Retries/backoff**: `uploads.process_upload` retries transient errors (`ConnectionError`, `TimeoutError`, `StorageError`) with exponential backoff (`retry_backoff=True`, `retry_backoff_max=60`, `retry_jitter=True`, `max_retries=3`).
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
