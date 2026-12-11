# 11 — Observability

## Principles
Every request and background job is traceable by an ID; logs are structured; metrics answer "is it healthy and fast?"; errors reach a tracker with context but without secrets.

## Health and readiness (implemented in T01)
- `GET /health`: liveness. Returns 200 if the process is running. Never touches dependencies.
- `GET /ready`: readiness. Checks PostgreSQL (`SELECT 1`) and Redis (`PING`), each with a 2 s timeout. 503 with per-check results when any fails. Object storage and worker queue depth checks are added in T42 through the `READINESS_CHECKS` registry.
- Docker/Kubernetes: liveness → `/health`, readiness → `/ready`.

## Logging (T38)
- Format: `console` locally; **JSON lines** elsewhere (`LOG_FORMAT=json`) to stdout. The platform ships logs; the app does not write files.
- Fields: `ts, level, logger, message, request_id, user_id (when known), method, path, status, duration_ms, task_id, task_name`.
- `X-Request-ID` accepted/generated per request, returned in responses and error envelopes, propagated into Celery task headers.
- Never log: passwords, tokens, presigned URLs, signed stream URLs (log path only), full emails (hash or truncate).
- Levels: INFO for lifecycle and requests, WARNING for retried/degraded situations, ERROR for failures needing attention.

## Metrics (T39)
Prometheus text at `/metrics` (not publicly routed). Initial metrics:
| Metric | Type | Labels |
|---|---|---|
| `http_requests_total` | counter | method, route template, status class |
| `http_request_duration_seconds` | histogram | method, route template |
| `uploads_total` | counter | outcome (`init`,`complete`,`rejected`) |
| `processing_jobs_total` | counter | outcome (`ready`,`failed`,`retried`) |
| `processing_duration_seconds` | histogram | stage (`probe`,`transcode`,`package`,`upload`) |
| `celery_queue_depth` | gauge | queue |
| `playback_events_ingested_total` | counter | outcome (`accepted`,`duplicate`,`rejected`) |
| `stream_authorizations_total` | counter | outcome |
Use route templates, never raw paths or IDs, to avoid cardinality explosions.

## Error tracking (T40)
Sentry-protocol SDK (works with Sentry or self-hosted GlitchTip) enabled only when `SENTRY_DSN` is set; scrub auth headers and bodies; attach `request_id`, `user_id` (opaque), release version. Frontend: same, via env var, off by default. No account needed to run locally.

## Dashboards and alerts (documented in T46)
Dashboards: API latency/error rate, processing queue depth and job duration, upload→READY time, playback event ingestion rate, DB connections/slow queries, CDN hit ratio/egress.
Starter alerts: `/ready` failing > 2 min; 5xx rate > 2%; p95 latency over target for 10 min; transcode queue age > 15 min; DB connections > 80%; processing failure ratio > 5%.

## Local tooling
No required observability stack locally. An optional Prometheus + Grafana compose profile may be added in T39/T46 without changing application code.
