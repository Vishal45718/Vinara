# 11 — Observability

## Principles
Every request and background job is traceable by an ID; logs are structured; metrics answer "is it healthy and fast?"; errors reach a tracker with context but without secrets.

## Health and readiness (T42)
- `GET /health`: liveness. Returns 200 if the process is running. Never touches dependencies.
- `GET /ready`: readiness. `READINESS_CHECKS` probes PostgreSQL (`SELECT 1` with connection, pool, and statement timeouts), Redis (`PING` with connect/read timeouts), both private S3 buckets (`HEAD Bucket` via a dedicated short-timeout client), and a Celery worker ping. Each check has a configurable `HEALTHCHECK_TIMEOUT_SECONDS` bound (1–30 seconds, default 2). Any failed or timed-out check gives 503 and a generic `fail`; exception messages and endpoints are not returned or logged. Both endpoints use `Cache-Control: no-store`, remain unauthenticated, and pass through request-ID and metrics middleware.
- Docker/Kubernetes: liveness → `/health`, readiness → `/ready`; the optional API and worker Compose services also have healthchecks.

## Logging (T38)
- Format: `console` locally; **JSON lines** elsewhere (`LOG_FORMAT=json`) to stdout. The platform ships logs; the app does not write files.
- Fields: `ts, level, logger, message, request_id, user_id (when known), method, path, status, duration_ms, task_id, task_name`. Non-applicable or unset context fields are omitted; `path` never includes query strings.
- `X-Request-ID` accepted (validated against `^[A-Za-z0-9._:-]{1,128}$`) or generated as UUIDv4 per request via `RequestContextMiddleware`, returned in every response header and JSON error envelope, and propagated into Celery task headers (`x-request-id`) by `CeleryProcessingQueue` and bound in `SonaraTask`.
- Never log: passwords, tokens (`Bearer`/`Basic`, JWTs), presigned S3 query params (`X-Amz-*`), signed stream tokens/URLs (path/redacted token only), secret key-value pairs, or full emails (local part truncated to `u***@domain`).
- Levels: INFO for lifecycle and requests, WARNING for retried/degraded situations (429/503, task retries), ERROR for failures needing attention (500s, unhandled errors, task failures).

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
Use route templates, never raw paths or IDs, to avoid cardinality explosions. Unmatched routes use the fixed `"unmatched"` label, and all outcome/stage/queue labels are validated against fixed allow-lists (`app/modules/observability/metrics.py`).

### `/metrics` access control & worker metrics path
- **Access control:** `GET /metrics` is unversioned and excluded from OpenAPI. It is disabled when `METRICS_ENABLED=false` (`404`). When `METRICS_BEARER_TOKEN` is set, requests must supply `Authorization: Bearer <token>`. Outside `local`/`test`, if no bearer token is configured and `METRICS_ALLOW_PUBLIC=false`, only loopback/private-network scraper IPs are permitted (`403` otherwise).
- **Worker metrics:** Celery workers run in separate processes from the API, so in-process worker metrics (`processing_jobs_total`, `processing_duration_seconds`) are not visible on the API `/metrics` endpoint unless scraped separately. Production deployments either expose a dedicated worker Prometheus HTTP endpoint on an internal port or configure `prometheus_client` multiprocess mode (`PROMETHEUS_MULTIPROC_DIR`) across API/worker containers; `celery_queue_depth` is sampled from Redis on `/metrics` scrape.

## Error tracking (T40)
The pinned Sentry-protocol SDKs (`sentry-sdk==3.1.0`, `@sentry/nextjs==9.47.2`) report unhandled API exceptions, exhausted Celery task failures, Next.js request failures, and frontend global errors to Sentry or a self-hosted GlitchTip endpoint. Reporting is inactive by default; configure `SENTRY_DSN` and leave `ERROR_TRACKING_ENABLED=true` to enable server reporting. Set `NEXT_PUBLIC_ERROR_TRACKING_ENABLED=true` and `NEXT_PUBLIC_SENTRY_DSN` to enable frontend reporting. The public DSN is a Sentry ingest identifier, never an auth token; Sentry organization/project auth tokens are not used by app runtime or build.

Reports carry the environment and release version; server reports also carry request ID, task name, and opaque user ID where available. SDK default PII and local variables are disabled, request bodies and breadcrumbs are never attached, query strings and fragments are removed from request URLs, headers and sensitive fields are removed or scrubbed, and textual values are redacted. Disabled or unconfigured reporting makes no network calls. Source map upload and telemetry are disabled in the frontend build integration.

## Rate limits and quotas (T41)
Redis-backed fixed-window counters limit auth requests by a SHA-256 hash of the ASGI peer IP, writes/search/playback events by user ID (anonymous search uses the peer IP hash), and upload-init count/bytes per artist per UTC day. Limits and windows are environment-configurable; `RATE_LIMITS_ENABLED=false` disables them. They are enabled by default outside tests; `APP_ENV=test` defaults them off to isolate unrelated tests, and limiter tests opt in explicitly. Auth and quota checks fail closed with 503 if Redis is unavailable; authenticated user limits fail open. Rejections return the standard `rate_limited` 429 envelope and `Retry-After`. Do not trust `X-Forwarded-For` from arbitrary clients; deploy behind a proxy that normalizes peer addresses before enabling IP-based limits.

## Dashboards and alerts (documented in T46)
Dashboards: API latency/error rate, processing queue depth and job duration, upload→READY time, playback event ingestion rate, DB connections/slow queries, CDN hit ratio/egress.
Starter alerts: `/ready` failing > 2 min; 5xx rate > 2%; p95 latency over target for 10 min; transcode queue age > 15 min; DB connections > 80%; processing failure ratio > 5%.

## Local tooling
No required observability stack locally. An optional Prometheus + Grafana compose profile may be added in T39/T46 without changing application code.
