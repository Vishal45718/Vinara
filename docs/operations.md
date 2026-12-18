# Operations

## Liveness and readiness

Use `GET /health` as the process liveness probe. It performs no dependency calls and
returns `200` while the API process is serving requests.

Use `GET /ready` before routing traffic. It checks PostgreSQL, Redis, the originals
and media object-storage buckets, and whether a Celery worker responds to a ping.
All checks must pass for `200`; otherwise it returns `503` with each dependency
reported as `ok` or `fail`. The response deliberately omits exception details and
is not cached. The routes are public operational endpoints and include the normal
`X-Request-ID` response header.

`HEALTHCHECK_TIMEOUT_SECONDS` bounds each probe and defaults to 2 seconds; accepted
values are 1–30 seconds. The API and worker Compose services define healthchecks
when started with the `app` profile. A worker that has not connected to the broker
will keep readiness degraded even if the API's database and Redis checks succeed.
