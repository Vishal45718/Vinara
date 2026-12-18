# 12 — Library and dependency notes

Rules: pin exact versions; add a dependency only when a task needs it; record every addition here with its reason; prefer the standard library. Versions below were installed together and verified (T01) unless marked *planned*.

## Backend (`backend/requirements*.txt`)
| Package | Version | Why |
|---|---|---|
| fastapi | 0.115.6 | HTTP framework (Pydantic v2 native). |
| uvicorn[standard] | 0.34.0 | ASGI server. |
| pydantic | 2.10.4 | Validation/schemas. |
| pydantic-settings | 2.7.0 | Environment-based settings. |
| SQLAlchemy | 2.0.36 | ORM/Core, 2.0 typed API. |
| alembic | 1.14.0 | Migrations. |
| psycopg[binary] | 3.2.3 | PostgreSQL driver (psycopg 3). `binary` extra avoids needing libpq headers; consider source build in production images. |
| redis | 6.1.0 | Redis client for readiness checks, Celery broker (`kombu 5.7.0` requires `redis>=6.1.0`), and later rate limiting. |
| celery | 5.4.0 | Background jobs. |
| argon2-cffi | 23.1.0 | argon2id password hashing (T04). Defaults = RFC 9106 low-memory profile (t=3, m=64 MiB, p=4). Pulls in `argon2-cffi-bindings`. |
| PyJWT | 2.15.1 | HS256 access JWTs with required claims and signature/expiry validation (T05); pinned after checking the current PyPI release. |
| boto3 | 1.44.23 | S3/MinIO object storage client (`S3ObjectStorage`, SigV4 presigned URLs, bucket bootstrap) added in T11. |
| prometheus-client | 0.27.0 | Prometheus metrics registry, counters/histograms/gauges, and `/metrics` text exposition (T39). |
| sentry-sdk | 3.1.0 | Optional Sentry-protocol error reporting for the API and Celery worker, disabled unless `SENTRY_DSN` is configured (T40). |
| pytest | 8.3.4 | Tests. |
| httpx | 0.28.1 | Required by FastAPI `TestClient`. |
| ruff | 0.8.4 | Lint + format. |
| mypy | 1.14.0 | Static types. |

**Planned additions (add in the task that needs them):** `slowapi` or a small Redis-based limiter (T41; decide in the task); `pip-audit` (T43); `locust` or `k6` for load tests (T45; k6 is a separate binary, so it is not a Python dependency).
FFmpeg/ffprobe: system binary (installed in the backend Docker image; developers install locally). Required version ≥ 6.0.

## Frontend (`frontend/package.json`)
| Package | Version | Why |
|---|---|---|
| next | 15.1.3 | App Router framework. |
| react / react-dom | 19.0.0 | UI (Next 15 supports React 19). |
| typescript | 5.7.2 | Types. |
| tailwindcss | 3.4.17 | Styling. Tailwind 3 chosen over 4 for stable token mapping via `tailwind.config.ts` and mature Next integration. |
| postcss / autoprefixer | 8.4.49 / 10.4.20 | Tailwind pipeline. |
| eslint / eslint-config-next | 8.57.1 / 15.1.3 | Lint (`next lint`, classic `.eslintrc`). ESLint 9 flat config is a later migration. |
| @playwright/test | 1.49.1 | E2E tests. |
| hls.js | 1.7.3 | Browser HLS playback through Media Source Extensions in T19; native HLS is feature-detected first. Pinned to the official upstream release. |
| @types/* | see lockfile | Types. |
| tsx | 4.23.16 | TypeScript unit-test runner for frontend `node:test` suites in T37. |
| @sentry/nextjs | 9.47.2 | Optional Sentry-compatible client, Next.js server, and edge error reporting (T40); pinned to a stable release whose peer range supports Next.js 15. |
**Planned:** a small state store such as `zustand` for the player/queue if React context proves insufficient (T20, decide in the task); no UI kit, to avoid hidden styling dependencies.
Fonts: system stack; no `next/font/google` (avoids build-time network).

## Infrastructure images (`docker-compose.yml`)
| Image | Tag | Note |
|---|---|---|
| postgres | 16.6-alpine | |
| redis | 7.4-alpine | AOF enabled for broker durability. |
| minio/minio | RELEASE.2024-12-18T13-15-44Z | T11 pull check failed (`pull access denied` / repository requires auth on Docker Hub); evaluate an unauthenticated mirror/tag or RustFS/S3-compatible alternative before `make up`. |
| minio/mc | RELEASE.2024-11-21T17-21-54Z | Same caveat. |
MinIO's community edition has changed licensing/feature scope over time; production should prefer AWS S3 or a managed S3-compatible service (ADR-006).

## Evaluated and rejected (for now)
- FastAPI async + `asyncpg`: faster under high concurrency but complicates Celery/service sharing; revisit with load-test evidence (ADR-004).
- OpenSearch/Elasticsearch now: operational cost without need at this stage (ADR-008).
- Kafka/ClickHouse now: premature (see `03`, `05`).
- Prisma/Drizzle/ORM on the frontend: all data access is via the API.
- Component kits (MUI, Chakra, shadcn): can be reconsidered; the token system must remain the source of truth.

## Update policy
Upgrade deliberately, one dependency family at a time, running the full check suite. Security patches are applied promptly. Record notable upgrades in the progress tracker.
