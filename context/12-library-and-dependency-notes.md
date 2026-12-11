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
| redis | 5.2.1 | Redis client for readiness checks and later rate limiting. |
| celery | 5.4.0 | Background jobs. |
| argon2-cffi | 23.1.0 | argon2id password hashing (T04). Defaults = RFC 9106 low-memory profile (t=3, m=64 MiB, p=4). Pulls in `argon2-cffi-bindings`. |
| PyJWT | 2.15.1 | HS256 access JWTs with required claims and signature/expiry validation (T05); pinned after checking the current PyPI release. |
| pytest | 8.3.4 | Tests. |
| httpx | 0.28.1 | Required by FastAPI `TestClient`. |
| ruff | 0.8.4 | Lint + format. |
| mypy | 1.14.0 | Static types. |

**Planned additions (add in the task that needs them):** `boto3` (T11; S3 client with endpoint override for MinIO; ADR-006 allows `aioboto3`/`minio` as alternatives, but boto3 is the S3 reference implementation); `prometheus-client` (T39); `sentry-sdk` (T40); `slowapi` or a small Redis-based limiter (T41; decide in the task); `pip-audit` (T43); `locust` or `k6` for load tests (T45; k6 is a separate binary, so it is not a Python dependency).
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
| @types/* | see lockfile | Types. |
**Planned:** `hls.js` (T19); a small state store such as `zustand` for the player/queue if React context proves insufficient (T20, decide in the task); no UI kit, to avoid hidden styling dependencies.
Fonts: system stack; no `next/font/google` (avoids build-time network).

## Infrastructure images (`docker-compose.yml`)
| Image | Tag | Note |
|---|---|---|
| postgres | 16.6-alpine | |
| redis | 7.4-alpine | AOF enabled for broker durability. |
| minio/minio | RELEASE.2024-12-18T13-15-44Z | **Not pulled or run in the T01 environment (no Docker available).** Verify the tag on first `make up`; if unavailable, pick the nearest published release and record it here. |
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
