# 15 — Architecture decision records

Format: ID, status (Accepted | Superseded | Proposed), context, decision, consequences. Add new records at the end. When superseding, mark the old record `Superseded by ADR-xxx` and explain why.

### ADR-001 — Modular monolith (Accepted)
**Context:** ~500 k users, one team, AI-assisted incremental development; microservices would add operational cost and consistency risks.
**Decision:** One FastAPI application with strict module boundaries plus a Celery worker from the same codebase.
**Consequences:** Simple deployment and transactions; boundaries rely on discipline (rule set in `04`); extraction possible later via service interfaces.

### ADR-002 — Single backend stack (Accepted)
FastAPI + Pydantic v2 + SQLAlchemy 2 + Alembic + PostgreSQL; Celery + Redis; no competing frameworks. Changes require a new ADR.

### ADR-003 — Next.js App Router + Tailwind with semantic tokens (Accepted)
Server Components by default, client components for the player and forms. Tailwind 3.4 maps utilities to CSS variables, so theming and consistency live in one place. No third-party UI kit.

### ADR-004 — Synchronous SQLAlchemy and sync endpoints (Accepted)
**Context:** Workers (Celery) are synchronous; sharing services between API and workers is simpler with one sync data layer. Endpoint work is short DB I/O; FastAPI runs `def` endpoints in a thread pool.
**Decision:** `psycopg` 3 with sync SQLAlchemy sessions; endpoints are `def`.
**Consequences:** Pool size bounds concurrency (tune thread pool and pool_size together). If load tests (T45) show thread-pool saturation, evaluate async SQLAlchemy for the read paths in a new ADR.

### ADR-005 — Object storage for all audio; PostgreSQL stores metadata only (Accepted)
Originals and renditions live in S3-compatible storage under immutable keys; DB rows hold keys, sizes, checksums and probe metadata.

### ADR-006 — S3-compatible storage behind an interface; MinIO locally (Accepted)
**Decision:** `ObjectStorage` Protocol; boto3 implementation with endpoint override; MinIO for development; AWS S3 (or another S3-compatible service) for production.
**Consequences:** MinIO's community distribution has changed over time; production should not depend on it unless operated deliberately. Presigned URL host must be the client-reachable endpoint (`S3_PUBLIC_ENDPOINT_URL`).

### ADR-007 — Immutable, versioned object keys (Accepted)
Keys contain `song_id` and `v{version}`; objects are never overwritten. Playlists use short cache lifetimes; segments and init files are `immutable` with one-year cache. Re-upload creates a new version; the active version pointer (`songs.active_asset_id`) switches only after the new version is READY.

### ADR-008 — PostgreSQL search first, OpenSearch later (Accepted)
`SearchBackend` Protocol; FTS + `pg_trgm` initially. Triggers to move: p95 search latency over target, relevance needs (typo tolerance beyond trigram, multilingual analyzers), or index maintenance cost. Feeding OpenSearch will use an outbox table.

### ADR-009 — Path-prefix tokens for segment authorisation (Accepted; implemented in T18)
**Context:** HLS clients fetch many relative URLs; per-object presigned URLs cannot authorise them without rewriting manifests per request, and proxying segments through FastAPI is forbidden.
**Decision:** The API (`GET /songs/{id}/stream`) issues a short-lived HMAC-SHA256 token bound to `media/{song_id}/v{version}/aac/`, expiry, and `max_quality_kbps`. Production: CloudFront signed cookies/wildcard policy with private S3 OAC (see `infra/edge/README.md`). Local: `infra/edge` validation proxy (`edge` service in `docker-compose.yml`) that checks HMAC + expiry + bitrate cap, filters `master.m3u8` tiers above `max_quality_kbps`, and signs origin fetches to private MinIO with SigV4. Behind the `StreamSigner` Protocol.
**Consequences:** Adds the local `edge` service in `docker-compose.yml` (`CDN_BASE_URL`, `STREAM_SIGNING_SECRET`); FastAPI carries zero audio bytes while media buckets remain private.

### ADR-010 — HLS with fMP4/AAC-LC as the adaptive format; Opus optional (Accepted)
Ogg is not HLS. AAC-LC has universal decode support; fMP4 reduces overhead. Opus ladder deferred (cost: doubles rendition storage; support uneven). See `07`.

### ADR-011 — Playback events: batched ingest into partitioned PostgreSQL; analytics store later (Accepted)
Record start/complete/skip events only; monthly range partitions; idempotent `client_event_id`; `EventSink` interface for a future Kafka → ClickHouse pipeline. Heartbeats are excluded until the pipeline exists.

### ADR-012 — Stream authorisation and playback events are separate endpoints (Accepted)
`POST /playback/events` replaces `POST /songs/{id}/playback`. Reasons: batching, idempotency, independent rate limits, and no coupling of playback start latency to analytics writes.

### ADR-013 — Argon2id passwords, short JWTs, rotating hashed refresh tokens (Accepted; implemented T04/T05)
See `08`. JWT HS256 initially; asymmetric signing considered when other services need to verify tokens.

### ADR-014 — UUIDv4 primary keys; bigint identity for events (Accepted)
UUIDs avoid enumeration and allow client-side ID generation; time-ordered UUIDs are not native to PostgreSQL 16. Events use a sequential bigint for insert locality.

### ADR-015 — Local infrastructure via Compose; apps run on the host by default (Accepted)
`docker compose up` starts PostgreSQL, Redis, MinIO and bucket bootstrap. API/worker containers exist under the `app` profile for parity. Host-run development gives faster reload and easier debugging.

### ADR-016 — Frontend uses the system font stack (Accepted)
Avoids build-time network access and external font loading; typography can be upgraded later by self-hosting fonts.

### ADR-017 — Capacity model is code (Accepted)
`scripts/capacity_model.py` is the single source for numbers in `03`; documents are updated from its output, never the reverse.

### ADR-018 — PostgreSQL test harness design (Accepted; implemented in T02)
**Context:** Models rely on PostgreSQL features (partial/expression indexes, CHECK, partitioning), so SQLite is not an acceptable test database (`09`).
**Decision:** (1) One throwaway database per test session, created from `TEST_DATABASE_URL` or the dev URL with a `_test` suffix, migrated with Alembic `upgrade head`, dropped afterwards. The harness refuses to create or drop any database whose name does not end in `_test`. (2) Per-test isolation uses an outer transaction plus SAVEPOINTs (`join_transaction_mode="create_savepoint"`), so code under test may `commit()` without persisting anything. (3) Tests using `db_engine`/`db_session` are auto-marked `db`. If PostgreSQL is unreachable they **skip with an explicit reason**; `REQUIRE_DB=1` (used by `make test-db` and intended for CI) turns that into a failure. (4) `alembic/env.py` honours a URL set programmatically, so tests never touch the dev database. (5) A drift test runs `alembic check`, so a model change without a migration fails the suite.
**Consequences:** Tests that need DDL beyond transactional DDL (e.g. `CREATE INDEX CONCURRENTLY`) must use a dedicated database; no parallel (xdist) support yet, add per-worker database names when needed.

### ADR-019 — Core schema conventions (Accepted; implemented in T03)
**Context:** Every later task builds on these tables, so the conventions must be uniform.
**Decision:** (1) Enums are non-native `VARCHAR` columns with named CHECK constraints (`ck_<table>_<name>`) and `StrEnum` mappings that persist **values**; adding a value is an Alembic CHECK change, not `ALTER TYPE`. (2) Primary keys are UUIDs with both a Python default and `gen_random_uuid()` server default (PostgreSQL 13+ built-in, no extension). (3) `id` sorts first and timestamps last in every table (`sort_order`) for readable `\d` output. (4) SQLAlchemy `relationship()` is used **only within a module**; cross-module links are foreign keys plus service calls (rule 2 in `04`). Core models currently declare no relationships; later tasks add them where a module needs eager loading. (5) User-owned data that must not vanish silently (`artists.owner_user_id`, `songs.uploader_user_id`) uses `ON DELETE RESTRICT`; purely dependent rows (`refresh_tokens`, `song_artists.song_id`) cascade; `songs.album_id` is `SET NULL` so deleting an album keeps songs as singles. (6) `app/db/registry.py` imports every models module; adding a module with tables requires one line there.
**Consequences:** Account deletion (post-MVP) needs an explicit workflow for artist owners and uploaders. Mapping changes to enums require a migration that rewrites the CHECK constraint.

### ADR-020 — Registration and login input policy (Accepted; implemented in T04)
**Context:** `08` calls for argon2id, a common-password check and no account enumeration, but not for specific mechanics.
**Decision:** (1) argon2-cffi defaults (RFC 9106 low-memory profile) with transparent rehash on login when parameters change. (2) Passwords: 10–128 characters, no composition rules, a ~55-entry deny-list of the most common passwords; passwords are never trimmed or altered. Login applies no password policy. (3) Emails: trimmed, lowercased, pragmatic regex (`x@y.z`, max 320); no `email-validator` dependency because deliverability is not verified without email sending. (4) Request schemas forbid unknown fields, so `role` or `is_active` can never be mass-assigned; the service sets `listener` itself. (5) Login failures (unknown email, wrong password, disabled account) return an identical 401 `invalid_credentials`; unknown emails verify against a dummy hash to equalise timing. Registration necessarily reveals that an email is taken (409), the usual usability trade-off; T41 rate limits blunt enumeration. (6) The users module owns user persistence; auth calls `UserService` only.
**Consequences:** The deny-list is a stopgap; replace with a breached-password check when feasible. Each login/registration costs ~64 MiB and ~50-100 ms CPU, so strict per-IP limits (T41) are required before public exposure. Argon2 makes the DB test suite ~8 s; tests that do not need real hashing can monkeypatch `security`.

---

## ADR-021 — Frontend token storage and silent refresh (2026-12-17)
**Status:** Accepted  
**Context:** The backend issues a 15-minute JWT `access_token` and a rotating 30-day opaque `refresh_token` in JSON response bodies (`POST /auth/login`, `POST /auth/register`, `POST /auth/refresh`), rather than `HttpOnly` cookies.  
**Decision:** Store the short-lived `access_token` in module memory (with `sessionStorage` fallback across tab reloads) and the `refresh_token` in `localStorage` under `sonara_refresh_token`. `apiFetch` injects `Authorization: Bearer <access_token>` and performs a single-flight `POST /api/v1/auth/refresh` retry on `401`, clearing both tokens on refresh failure or logout.  
**Consequences:** Avoids CORS cookie/CSRF complexity across separate API/UI origins in local and CDN deployments. Trade-off: tokens in Web Storage are readable by same-origin scripts, so strict XSS hygiene and CSP headers (T43) are mandatory; migrating to `HttpOnly` refresh cookies later only requires updating `frontend/src/lib/api/tokens.ts` and `client.ts`.
