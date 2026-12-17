# 13 — Build plan

Rules: agents implement the **next unchecked task** only (see `AGENTS.md`). A task is checked only after its acceptance criteria were verified by running the listed commands. Tasks are ordered; dependencies are listed explicitly. Paths are relative to the repo root; `B` = `backend/app`, `F` = `frontend/src`.

Tasks only depend on lower-numbered tasks, so numeric order is always a valid execution order.

Standard verification shorthand: **BE** = `make backend-check` (ruff, mypy, pytest). **FE** = `make frontend-check && make frontend-build`. **DB** = tests that need `make up` and `make migrate`.

## Index
| ID | Task | Phase | Status |
|---|---|---|---|
| T01 | Repository scaffold and local infrastructure | 1 | [x] |
| T02 | Database test harness and migration workflow | 1 | [x] |
| T03 | Core schema: users, refresh tokens, artists, albums, songs | 1 | [x] |
| T04 | Password hashing, register and login | 1 | [x] |
| T05 | JWT access/refresh, logout, `GET /users/me`, RBAC | 1 | [x] |
| T06 | Artist profile management | 2 | [x] |
| T07 | Album management | 2 | [x] |
| T08 | Song metadata management | 2 | [x] |
| T09 | Public catalogue read APIs | 2 | [x] |
| T10 | Artist catalogue dashboard APIs | 2 | [x] |
| T11 | Object storage adapter and bucket bootstrap | 3 | [x] |
| T12 | Presigned upload init | 3 | [x] |
| T13 | Upload completion and processing state machine | 3 | [x] |
| T14 | Celery worker foundation | 3 | [x] |
| T15 | Audio probing and validation task | 3 | [x] |
| T16 | FFmpeg AAC renditions as HLS (fMP4) | 3 | [x] |
| T17 | Manifests, rendition persistence, failure handling, cleanup | 3 | [x] |
| T18 | Authorised streaming: signed manifest URLs | 4 | [x] |
| T19 | Web HLS playback engine | 4 | [ ] |
| T20 | Playback controls and queue state | 4 | [ ] |
| T21 | Playback event ingestion | 4 | [ ] |
| T22 | Play rollups and artist royalty analytics | 4 | [ ] |
| T23 | Search abstraction and PostgreSQL search | 5 | [ ] |
| T24 | Trending songs | 5 | [ ] |
| T25 | Artist and album discovery | 5 | [x] |
| T26 | Playlist CRUD | 6 | [x] |
| T27 | Playlist song management | 6 | [x] |
| T28 | Liked songs | 6 | [ ] |
| T29 | Followed artists | 6 | [ ] |
| T30 | Profile and preferences | 6 | [ ] |
| T31 | Frontend design system and responsive layout | 7 | [ ] |
| T32 | API client and authentication pages | 7 | [ ] |
| T33 | Home and discovery pages | 7 | [ ] |
| T34 | Search page | 7 | [ ] |
| T35 | Artist, album and playlist pages | 7 | [ ] |
| T36 | Persistent audio player UI | 7 | [ ] |
| T37 | Artist upload dashboard | 7 | [ ] |
| T38 | Structured logging and error handling | 8 | [ ] |
| T39 | Metrics | 8 | [ ] |
| T40 | Error tracking | 8 | [ ] |
| T41 | Rate limiting and quotas | 8 | [ ] |
| T42 | Health and readiness hardening | 8 | [ ] |
| T43 | Security review | 8 | [ ] |
| T44 | Integration and end-to-end test suite | 8 | [ ] |
| T45 | Performance and load testing | 8 | [ ] |
| T46 | Deployment documentation | 8 | [ ] |

---
# Phase 1 — Project foundation

### T01 — Repository scaffold and local infrastructure  [x]
- **Objective:** Monorepo, documentation, runnable backend/frontend skeletons, compose infrastructure.
- **Files:** everything created in the first session (root docs, `context/`, `backend/`, `frontend/`, `docker-compose.yml`, `Makefile`, `scripts/`).
- **Depends on:** none.
- **Requirements:** per the initial brief (health/ready, worker config, Alembic config, UI shell, compose with PostgreSQL/Redis/MinIO).
- **Verify:** `make backend-check`; `make frontend-check`; `make frontend-build`; `make compose-config` (needs Docker); `make up` (needs Docker).
- **Acceptance:** backend lint/types/tests pass; frontend lint/types/build pass; compose file is valid. See progress tracker for what was and was not executed.

### T02 — Database test harness and migration workflow  [x]
- **Objective:** Reliable PostgreSQL-backed tests and a working Alembic loop before any models exist.
- **Files:** `backend/tests/conftest.py`, `backend/tests/support/database.py`, `backend/tests/db/*`, `backend/alembic/env.py`, `backend/pyproject.toml`, `Makefile`, `docs/local-development.md`.
- **Depends on:** T01.
- **Requirements:** (1) pytest fixture creating an isolated test database (name from env `TEST_DATABASE_URL`, default derived from `DATABASE_URL` with `_test` suffix), applying migrations via Alembic, dropping it afterwards; (2) per-test transactional session with rollback; (3) a `db` marker so DB tests can be skipped when Postgres is unavailable, with a clear skip message (never a silent pass); (4) `make db-reset` target; (5) test that `alembic upgrade head` then `downgrade base` succeeds on the (still empty) history.
- **Verify:** `make up && make backend-check`; `cd backend && .venv/bin/pytest -m db`.
- **Acceptance:** DB tests run against real PostgreSQL; skipping without Postgres is explicit; migrations round-trip.

### T03 — Core schema: users, refresh tokens, artists, albums, songs  [x]
- **Objective:** First migration and models for identity and catalogue core.
- **Files:** `B/modules/{users,auth,artists,catalogue}/models.py`, `B/db/{enums,types,mixins,registry}.py`, `backend/alembic/env.py`, `backend/alembic/versions/0001_core_schema.py`, `backend/tests/db/test_core_schema.py`, `backend/tests/support/factories.py`.
- **Depends on:** T02.
- **Requirements:** tables `users`, `refresh_tokens`, `artists`, `albums`, `songs`, `song_artists` as in `05-database-design.md` (constraints, indexes, FKs, naming convention, `StrEnum` + CHECK constraints). No relationships across modules (IDs only). `song_assets`/`song_variants` come in T12/T17. Two `songs` columns that reference not-yet-existing tables are deferred: `active_asset_id` (added by the T12 migration) and `search_vector` (T23).
- **Verify:** `make migrate && make backend-check && pytest -m db`; run `alembic check` (no pending autogenerate diff).
- **Acceptance:** upgrade and downgrade work; constraint tests prove unique email (case-insensitive), single primary artist per song, track-number uniqueness, FK behaviour; `alembic check` clean.

### T04 — Password hashing, register and login  [x]
- **Objective:** Registration and login endpoints with secure password storage.
- **Files:** `B/modules/auth/{schemas,service,router,security,common_passwords}.py`, `B/modules/users/{repository,service}.py`, `B/core/errors.py`, `B/api/{error_handlers,router}.py`, `B/main.py`, `backend/requirements.txt`, `backend/tests/{auth,users}/*`, `backend/tests/conftest.py` (`db_client`), `context/12-…`.
- **Depends on:** T03.
- **Requirements:** `argon2-cffi` (pinned); `POST /auth/register`, `POST /auth/login` per `06`; normalised lowercase email; password ≥ 10 chars; generic login failure; domain-error → JSON envelope mapping (minimal; full handling in T38). Tokens are issued in T05; this task returns a placeholder-free response: respond with the user object only and document that tokens arrive in T05 (contract updated in the same PR if shape changes).
- **Verify:** `make backend-check`; `pytest -m db tests/auth`.
- **Acceptance:** duplicate email → 409; weak password → 422; wrong password and unknown email are indistinguishable; stored hash is argon2id; no password in logs or responses.

### T05 — JWT access/refresh, logout, `GET /users/me`, RBAC  [x]
- **Objective:** Complete session lifecycle and authorization dependencies.
- **Files:** `B/modules/auth/{tokens,deps,router,service}.py`, `B/modules/users/router.py`, `B/api/deps.py`, `B/core/config.py` (secret validation), tests, `backend/requirements.txt` (`PyJWT`).
- **Depends on:** T04.
- **Requirements:** per `06` and `08`: 15-min JWT, rotating opaque refresh tokens stored hashed, family revocation on reuse, `POST /auth/refresh`, `POST /auth/logout`, `GET /users/me`, `get_current_user` and `require_role(...)` dependencies; production start-up fails on placeholder secret.
- **Verify:** `make backend-check`; `pytest -m db tests/auth`.
- **Acceptance:** expired/invalid token → 401; refresh rotates; reuse of an old refresh token revokes the family; role guard returns 403; register/login now return tokens per contract.

---
# Phase 2 — Music catalogue

### T06 — Artist profile management  [x]
- **Objective:** Users can become artists and manage their profile.
- **Files:** `B/modules/artists/{schemas,repository,service,router}.py`, tests, `context/06` if the contract is refined.
- **Depends on:** T05.
- **Requirements:** `POST /artists/me` (creates profile, sets role to `artist`), `GET/PATCH /artists/me`, `GET /artists/{artist_id}`; unique slug generation; one profile per user; avatar upload deferred (key field only).
- **Verify:** `make backend-check`.
- **Acceptance:** duplicate profile → 409; non-owner cannot edit; slug collisions resolved deterministically; public GET hides private fields.

### T07 — Album management  [x]
- **Objective:** Artists manage albums; public album reads for READY content.
- **Files:** `B/modules/artists/{schemas,repository,service,router}.py` (albums live with artists), `B/api/router.py`, tests, `context/06`.
- **Depends on:** T06.
- **Requirements:** `POST /albums`, `PATCH /albums/{id}`, `DELETE /albums/{id}` (only when it has no songs), `GET /albums/{id}` (ordered songs list stubbed until T09); ownership enforced.
- **Verify:** `ruff format --check .`; `ruff check .`; `mypy app`; `REQUIRE_DB=1 pytest` with `TEST_DATABASE_URL` on PostgreSQL 16.
- **Acceptance:** only the owning artist mutates; unique `(artist_id,title,release_date)` produces 409; deleting a non-empty album is refused.

### T08 — Song metadata management  [x]
- **Objective:** Create and edit song metadata with credits.
- **Files:** `B/modules/catalogue/{schemas,repository,service,router}.py`, `B/api/router.py`, tests, `context/06`.
- **Depends on:** T06, T07.
- **Requirements:** service API to create draft songs (used by T12), `PATCH /songs/{song_id}`, `DELETE /songs/{song_id}` (soft delete), credits via `song_artists` (exactly one primary, featured artists must exist), track/disc validation; owner and admin rules from `05`.
- **Verify:** `ruff format --check .`; `ruff check .`; `mypy app`; `REQUIRE_DB=1 pytest` with `TEST_DATABASE_URL` on PostgreSQL 16.
- **Acceptance:** non-owner → 403/404 per contract; second primary artist rejected; soft-deleted songs disappear from reads.

### T09 — Public catalogue read APIs  [x]
- **Objective:** Read endpoints for songs, artists, albums and artist songs.
- **Files:** `B/modules/catalogue/{router,service,repository,schemas}.py`, `B/common/pagination.py`, tests.
- **Depends on:** T08.
- **Requirements:** `GET /songs/{id}`, `GET /artists/{id}/songs`, completed `GET /albums/{id}`; cursor pagination helper (opaque, stable ordering); only READY songs are public; DTOs avoid N+1 queries (assert query counts in a test).
- **Verify:** `make backend-check`.
- **Acceptance:** non-READY song → 404 for the public, visible to owner; pagination stable under inserts; query count bounded.

### T10 — Artist catalogue dashboard APIs  [x]
- **Objective:** `GET /artists/me/songs` and artist-side listing/filters.
- **Files:** `B/modules/catalogue/router.py` (+ service/repo), tests.
- **Depends on:** T09.
- **Requirements:** list own songs of all statuses with `status`, `status_reason`, filters `status`, `album_id`, pagination; route ordering so `/artists/me/*` precedes `/artists/{artist_id}`.
- **Verify:** `make backend-check`.
- **Acceptance:** only own songs returned; filters work; another artist's songs never leak.

---
# Phase 3 — Upload processing

### T11 — Object storage adapter and bucket bootstrap  [x]
- **Objective:** Concrete S3/MinIO implementation of `ObjectStorage`.
- **Files:** `B/platform/storage/s3.py`, `B/platform/storage/keys.py`, `B/platform/storage/__init__.py`, `B/api/deps.py`, `backend/requirements.txt` (`boto3`), tests, `docs/storage.md`.
- **Depends on:** T01 (T02 not required).
- **Requirements:** implement every method of the Protocol; presigned URLs use `S3_PUBLIC_ENDPOINT_URL`, SigV4, path-style for MinIO; key builders for `originals/…` and `media/…` (pure functions, unit-tested); an in-memory fake for tests; integration tests marked `storage` that use MinIO.
- **Verify:** `make up && make backend-check && pytest -m storage`.
- **Acceptance:** presigned PUT then GET round-trips against MinIO; key builders reject path traversal; buckets are private.

### T12 — Presigned upload init  [x]
- **Objective:** `POST /songs/upload-init` creating the draft song, asset and presigned PUT.
- **Files:** `B/modules/uploads/{models,schemas,repository,service,router}.py`, migration for `song_assets`, tests.
- **Depends on:** T08, T11.
- **Requirements:** per `06`/`07`: role `artist`; validate size ≤ 200 MB and allowed content type; sign `Content-Type` and `Content-Length`; version = max+1 when `song_id` given and owned; document multipart threshold and implement multipart only if size > single-PUT limit (otherwise record a follow-up in the tracker); no audio bytes pass through the API.
- **Verify:** `make backend-check && pytest -m "db or storage"`.
- **Acceptance:** returns a working presigned URL (integration test uploads a generated file); oversize/unsupported rejected; non-artist → 403; asset row `PENDING_UPLOAD`, song `UPLOADING`.

### T13 — Upload completion and processing state machine  [x]
- **Objective:** `POST /songs/{id}/upload-complete` and transition rules.
- **Files:** `B/modules/uploads/{service,router,state}.py`, tests.
- **Depends on:** T12. (Enqueueing goes through an injectable `ProcessingQueue` interface with a fake here; T14 supplies the Celery implementation.)
- **Requirements:** HEAD check of object and size; transition UPLOADING → PROCESSING; enqueue via interface; idempotent repeat; invalid transitions raise domain errors; enumerate the allowed transitions in one table-driven function.
- **Verify:** `make backend-check && pytest -m db`.
- **Acceptance:** missing object → 409 `upload_missing`; repeat call does not enqueue twice; illegal transitions rejected; ownership enforced.

### T14 — Celery worker foundation  [x]
- **Objective:** Production-shaped worker configuration.
- **Files:** `B/worker/{celery_app,tasks,queues}.py`, `B/modules/uploads/queue.py`, `docker-compose.yml` (worker already present under the `app` profile), tests, `docs/workers.md`.
- **Depends on:** T13.
- **Requirements:** queues `default` and `transcode` with routing; `acks_late`, retry/backoff defaults, time limits; task base class with logging context; DB session helper for tasks; Celery implementation of `ProcessingQueue`; a no-op `process_upload` stub task wired end to end.
- **Verify:** `make up && make backend-check`; run `make worker` and send the stub task; `pytest -m "db and redis"`.
- **Acceptance:** upload-complete enqueues on the `transcode` queue; the worker consumes it; failed tasks retry with backoff; worker survives Redis restart.

### T15 — Audio probing and validation task  [x]
- **Objective:** Validate uploads with ffprobe.
- **Files:** `B/modules/uploads/{probe,processing}.py`, `B/worker/tasks.py`, tests.
- **Depends on:** T14, T11.
- **Requirements:** download original to a temp dir; run `ffprobe` (arg list, timeout); validate audio stream, duration ≤ 20 min, codec allow-list; save `probe` JSON and `duration_ms`; set asset `VALIDATED` or `REJECTED` with safe `status_reason` (song `FAILED`).
- **Verify:** `make backend-check` (tests generate audio with `ffmpeg -f lavfi`; skip with explicit message if FFmpeg is missing).
- **Acceptance:** valid audio passes; text file renamed `.mp3` is rejected; silent/zero-length rejected; temp files removed.

### T16 — FFmpeg AAC renditions as HLS (fMP4)  [x]
- **Objective:** Generate 64/128/320 kbps AAC HLS renditions.
- **Files:** `B/modules/uploads/{transcode,ladder}.py`, tests.
- **Depends on:** T15.
- **Requirements:** the command from `07`; ladder selection capped by source bitrate; 6 s segments, `independent_segments`; per-variant output dir; configurable bitrate set; no shell; runs only inside Celery.
- **Verify:** `make backend-check` (real FFmpeg on generated sine input).
- **Acceptance:** output playlists and segments exist, durations sum to source ± 0.5 s, bitrates within tolerance, ladder omits renditions above source quality.

### T17 — Manifests, rendition persistence, failure handling, cleanup  [x]
- **Objective:** Finish the pipeline: master playlist, upload to media bucket, `song_variants`, READY/FAILED.
- **Files:** `B/modules/uploads/{manifest,publish,cleanup}.py`, migration for `song_variants`, tests, `docs/workers.md`.
- **Depends on:** T16.
- **Requirements:** master playlist with `BANDWIDTH`, `AVERAGE-BANDWIDTH`, `CODECS`; upload with immutable cache headers; single DB transaction to publish; idempotent re-run; transient vs permanent failure handling; periodic cleanup of abandoned uploads (> 24 h); retry endpoint for FAILED (artist/admin).
- **Verify:** `make up && make backend-check && pytest -m "db and storage and redis"`.
- **Acceptance:** an end-to-end test goes upload-init → upload → complete → READY with variants in the DB and objects in MinIO; re-running the task creates no duplicates; originals untouched; failures leave FAILED with a safe reason.

---
# Phase 4 — Playback

### T18 — Authorised streaming: signed manifest URLs  [x]
- **Objective:** `GET /songs/{id}/stream` plus edge token validation for local MinIO.
- **Files:** `B/modules/streaming/{signer,service,router,schemas}.py`, `infra/edge/*` (edge validation config), `docker-compose.yml` (edge service), `context/15-…` (ADR-009 status), tests.
- **Depends on:** T17, T05.
- **Requirements:** `StreamSigner` interface; HMAC prefix-token implementation; edge validates token + expiry and proxies to MinIO (local analogue of a CDN; document the CloudFront signed-cookie variant); quality cap by preference/entitlement; `Cache-Control: private, no-store`; tokens never fully logged.
- **Verify:** `make up && make backend-check`; curl the returned URL (works), tamper/expire (403).
- **Acceptance:** valid URL serves manifest and segments through the edge, not FastAPI; expired or modified tokens → 403; non-READY → 409; unauthorised quality not reachable.

### T19 — Web HLS playback engine  [x]
- **Objective:** Framework-agnostic playback engine using hls.js/native HLS.
- **Files:** `F/lib/player/{engine,hls}.ts`, `F/hooks/usePlayer.ts`, `frontend/package.json` (`hls.js`), e2e/unit tests.
- **Depends on:** T18. (Uses a minimal `fetch` of `/stream` in a dev harness page; the typed API client arrives in T32.)
- **Requirements:** feature-detect native HLS vs hls.js; load manifest URL, play/pause/seek/volume; quality cap from preferences; refresh manifest URL before expiry; error recovery and surfaced errors; no UI yet beyond a dev harness.
- **Verify:** FE; Playwright test with a generated tiny HLS fixture served locally.
- **Acceptance:** plays a READY song in Chromium; seeking works; switching cap changes the level; expired URL is refreshed.

### T20 — Playback controls and queue state  [x]
- **Objective:** Queue, next/previous, shuffle, repeat.
- **Files:** `F/lib/player/queue.ts`, `F/hooks/usePlayer.ts`, tests.
- **Depends on:** T19.
- **Requirements:** pure, unit-tested queue reducer; persistent across route changes (provider in `(app)` layout); preload next track metadata; state exposed via a typed hook.
- **Verify:** FE; unit tests for the reducer.
- **Acceptance:** queue operations are deterministic; navigation never interrupts playback.

### T21 — Playback event ingestion  [x]
- **Objective:** `POST /playback/events` with batching and idempotency.
- **Files:** `B/modules/analytics/{models,schemas,repository,service,router}.py`, migration (partitioned `playback_events`), `F/lib/player/events.ts`, tests.
- **Depends on:** T05, T17 (songs), T20 for the client part.
- **Requirements:** per `06`/`05`: bulk insert, ≤ 50 events, per-item rejection, clamp timestamps, dedupe on `(user_id, client_event_id)`; monthly partitions with a creation job; `EventSink` interface; client buffers and retries offline.
- **Verify:** `make backend-check && pytest -m db`.
- **Acceptance:** duplicates are reported not inserted; invalid items rejected without failing the batch; ingest does not block stream authorisation (separate router and tests).

### T22 — Play rollups and artist royalty analytics  [x]
- **Objective:** Daily rollups and artist analytics API.
- **Files:** `B/modules/analytics/{rollups,tasks,router}.py`, migration for rollup tables, tests.
- **Depends on:** T21.
- **Requirements:** nightly Celery job aggregating valid plays (≥ 30 s) per song/artist/day, idempotent re-runs; `GET /artists/me/analytics?from=&to=`; updates `songs.play_count`.
- **Verify:** `make backend-check && pytest -m db`.
- **Acceptance:** rollup totals equal hand-computed fixtures; re-run is idempotent; artists see only their data.

---
# Phase 5 — Search and discovery

### T23 — Search abstraction and PostgreSQL search  [x]
- **Objective:** `GET /search` via `SearchBackend`.
- **Files:** `B/modules/search/{service,router,schemas}.py`, `B/platform/search/postgres.py`, migrations (tsvector, `pg_trgm`, indexes), tests.
- **Depends on:** T09.
- **Requirements:** FTS for songs, trigram for artists/albums, weighted ranking, READY-only, pagination caps, query limits, `EXPLAIN` check in a test on seeded data; backend chosen via settings.
- **Verify:** `make backend-check && pytest -m db`.
- **Acceptance:** typo-tolerant artist search; results exclude non-READY; documented index usage; interface supports a future OpenSearch implementation (a contract test suite any backend must pass).

### T24 — Trending songs  [x]
- **Objective:** `GET /trending`.
- **Files:** `B/modules/analytics/trending.py`, router, tests.
- **Depends on:** T22.
- **Requirements:** windowed ranking from rollups (`1d|7d|30d`), cached in Redis for 5 min; deterministic ordering; falls back to newest releases when no data.
- **Verify:** `make backend-check`.
- **Acceptance:** ranking matches fixture data; cache hit path tested; empty-data fallback works.

### T25 — Artist and album discovery  [x]
- **Objective:** Discovery endpoints (new releases, artist top songs, related albums).
- **Files:** catalogue router/service, tests, `context/06` update.
- **Depends on:** T24.
- **Requirements:** `GET /discover/new-releases`, artist `top songs` via rollups; paginated; cacheable headers for public data.
- **Verify:** `make backend-check`.
- **Acceptance:** only READY/public content; stable pagination; contract doc updated.

---
# Phase 6 — User features

### T26 — Playlist CRUD  [x]
- **Objective:** Playlist create/list/get/update/delete.
- **Files:** `B/modules/playlists/*`, migration (`playlists`, `playlist_songs`), tests.
- **Depends on:** T09.
- **Requirements:** per `06`; ownership and visibility rules; 404 for private non-owner; pagination.
- **Verify:** `make backend-check && pytest -m db`.
- **Acceptance:** private playlists never leak; update replaces fields; delete cascades songs.

### T27 — Playlist song management  [x]
- **Objective:** Add, remove and reorder songs.
- **Files:** `B/modules/playlists/*`, tests.
- **Depends on:** T26.
- **Requirements:** add (optional position), remove, move; dense positions maintained transactionally; cap 10,000; only READY songs addable; concurrency-safe ordering.
- **Verify:** `make backend-check && pytest -m db`.
- **Acceptance:** positions stay contiguous after any sequence of operations (property-style test); duplicates → 409.

### T28 — Liked songs  [ ]
- **Objective:** Like/unlike and list.
- **Files:** `B/modules/playlists/{library_*}.py`, migration `liked_songs`, tests.
- **Depends on:** T09.
- **Requirements:** idempotent `POST/DELETE /songs/{id}/like`, `GET /users/me/liked-songs`, `liked` flag on song reads.
- **Verify:** `make backend-check && pytest -m db`.
- **Acceptance:** repeats are idempotent (204); list ordered by like time; unauthenticated → 401.

### T29 — Followed artists  [ ]
- **Objective:** Follow/unfollow and list.
- **Files:** same module as T28, migration `followed_artists`, tests.
- **Depends on:** T06.
- **Requirements:** idempotent follow endpoints; follower counts; `GET /users/me/following`; `is_followed` on artist reads.
- **Verify:** `make backend-check && pytest -m db`.
- **Acceptance:** counts consistent after concurrent follow/unfollow test; cannot follow nonexistent artist.

### T30 — Profile and preferences  [ ]
- **Objective:** `PATCH /users/me` and validated preferences.
- **Files:** `B/modules/users/*`, tests.
- **Depends on:** T05.
- **Requirements:** typed preferences schema (`audio_quality`, `explicit`, …), unknown keys rejected, 320 kbps entitlement stub documented, display name rules.
- **Verify:** `make backend-check`.
- **Acceptance:** invalid values → 422; preferences consumed by T18 quality selection (covered by a test).

---
# Phase 7 — Frontend

### T31 — Frontend design system and responsive layout  [ ]
- **Objective:** Production-quality primitives and mobile navigation.
- **Files:** `F/components/ui/*`, `F/components/layout/*`, `F/app/globals.css`, e2e tests.
- **Depends on:** T01.
- **Requirements:** mobile bottom tab bar, skeletons, toasts, menu/dialog primitives (accessible), tokens only; document components in `context/10`.
- **Verify:** FE; `make e2e`.
- **Acceptance:** no hardcoded colors (grep check in test); keyboard operable; layout verified at 375/768/1280 px.

### T32 — API client and authentication pages  [ ]
- **Objective:** Typed API client, login/register flows, session handling.
- **Files:** `F/lib/api/*`, `F/app/(auth)/*`, `F/hooks/useSession.ts`, e2e.
- **Depends on:** T05, T31.
- **Requirements:** typed client mirroring `06`; token storage decision recorded as ADR; refresh handling; form validation and error display; logout.
- **Verify:** FE; `make e2e` against a running backend.
- **Acceptance:** register → login → `/users/me` shown; failures show clear messages; refresh works silently.

### T33 — Home and discovery pages  [ ]
- **Objective:** Home with trending and new releases.
- **Files:** `F/app/(app)/page.tsx`, feature components, e2e.
- **Depends on:** T24, T25, T32.
- **Requirements:** server-rendered where possible; loading/empty/error states; song rows that start playback via the player hook.
- **Verify:** FE; `make e2e`.
- **Acceptance:** real data renders; empty states shown without data; clicking a song calls the player hook with the right queue (audible playback is verified in T36).

### T34 — Search page  [ ]
- **Objective:** Working search UI.
- **Files:** `F/app/(app)/search/page.tsx`, components, e2e.
- **Depends on:** T23, T32.
- **Requirements:** debounced input, URL-synced query, grouped results, keyboard navigation, empty/error states.
- **Verify:** FE; `make e2e`.
- **Acceptance:** results update with query; deep link works; no request on empty query.

### T35 — Artist, album and playlist pages  [ ]
- **Objective:** Detail pages with real data and actions.
- **Files:** `F/app/(app)/{artists,albums,playlists}/**`, components, e2e.
- **Depends on:** T27, T28, T29, T32.
- **Requirements:** follow/like buttons (optimistic with rollback), playlist editing UI, 404 pages.
- **Verify:** FE; `make e2e`.
- **Acceptance:** actions persist after reload; private playlist shows not-found to others.

### T36 — Persistent audio player UI  [ ]
- **Objective:** Fully wired bottom player.
- **Files:** `F/components/layout/PlayerBar.tsx`, `F/components/player/*`, e2e.
- **Depends on:** T20, T21, T31.
- **Requirements:** seek slider (accessible), volume, queue panel, quality selector, Media Session API, event emission via T21 client, error states.
- **Verify:** FE; `make e2e`.
- **Acceptance:** keyboard and media keys work; playback persists across navigation; events are emitted.

### T37 — Artist upload dashboard  [ ]
- **Objective:** UI for uploading and tracking songs.
- **Files:** `F/app/(app)/studio/**`, components, e2e.
- **Depends on:** T10, T13, T32.
- **Requirements:** metadata form, direct-to-storage upload with progress, polling/streaming of processing status, retry for FAILED, list of own songs.
- **Verify:** FE; `make e2e` with MinIO and worker running.
- **Acceptance:** a test audio file reaches READY in the UI; failures explain themselves.

---
# Phase 8 — Reliability and production readiness

### T38 — Structured logging and error handling  [ ]
- **Objective:** JSON logs with request IDs and a uniform error envelope.
- **Files:** `B/core/{logging,errors,middleware}.py`, tests.
- **Depends on:** T05.
- **Requirements:** per `11`: `X-Request-ID`, contextvars, Celery propagation, exception handlers mapping domain/validation/unhandled errors to the envelope in `06`, no sensitive data in logs.
- **Verify:** `make backend-check`.
- **Acceptance:** every response has a request ID; unhandled errors return 500 envelope with no stack trace; logs are valid JSON in `json` mode.

### T39 — Metrics  [ ]
- **Objective:** Prometheus metrics.
- **Files:** `B/modules/observability/*`, `backend/requirements.txt` (`prometheus-client`), tests.
- **Depends on:** T38.
- **Requirements:** metrics in `11` using route templates; `/metrics` protected by setting/network; worker metrics path documented.
- **Verify:** `make backend-check`.
- **Acceptance:** counters/histograms update in tests; no unbounded label values.

### T40 — Error tracking  [ ]
- **Objective:** Optional Sentry-compatible reporting (API, worker, frontend).
- **Files:** `B/core/errors_tracking.py`, `F/instrumentation*`, `.env.example`, tests.
- **Depends on:** T38.
- **Requirements:** enabled only with DSN; scrubbing of headers/body/tokens; release and environment tags.
- **Verify:** `make backend-check`; FE.
- **Acceptance:** disabled by default with no network calls; scrubber tests pass.

### T41 — Rate limiting and quotas  [ ]
- **Objective:** Redis-backed limits.
- **Files:** `B/core/ratelimit.py`, dependencies on routers, tests.
- **Depends on:** T05, T21.
- **Requirements:** per-IP limits on `/auth/*`, per-user on writes/search/events, upload quotas per artist/day; `Retry-After`; limits configurable; fails open or closed per endpoint class (documented).
- **Verify:** `make backend-check && pytest -m redis`.
- **Acceptance:** 429 envelope with `Retry-After`; limits independent per user; tests use fakeable clock.

### T42 — Health and readiness hardening  [ ]
- **Objective:** Complete dependency checks.
- **Files:** `B/api/health.py`, tests, `docs/operations.md`.
- **Depends on:** T14, T11.
- **Requirements:** add storage (HEAD bucket) and worker/queue checks through `READINESS_CHECKS`; per-check timeouts; do not leak internals in responses; Docker healthchecks for app containers.
- **Verify:** `make backend-check`; stop each dependency and observe 503.
- **Acceptance:** each failure mode produces the expected check result; `/health` unaffected.

### T43 — Security review  [ ]
- **Objective:** Systematic review against `08-security.md`.
- **Files:** `docs/security-review.md`, fixes in code, `context/08`, frontend security headers.
- **Depends on:** T37 (all features present).
- **Requirements:** walk the OWASP mapping; run `pip-audit` and `npm audit`; verify authorization tests exist for every endpoint; secrets scan; CSP/headers; key-rotation support; fix or ticket every finding.
- **Verify:** `make check`; audit tools output attached to the review doc.
- **Acceptance:** review document lists findings with status; no high/critical open items without an explicit accepted-risk record.

### T44 — Integration and end-to-end test suite  [ ]
- **Objective:** Full-flow tests in CI-friendly form.
- **Files:** `backend/tests/integration/*`, `frontend/e2e/*`, CI workflow, `Makefile`.
- **Depends on:** T37.
- **Requirements:** compose-backed run covering register → artist → upload → READY → search → play → event → rollup; browser compatibility checklist; optional import-boundary check between modules.
- **Verify:** `make up && make check && make e2e`.
- **Acceptance:** suite passes from a clean checkout following the README; flaky tests are fixed, not retried blindly.

### T45 — Performance and load testing  [ ]
- **Objective:** Measure against `03` assumptions.
- **Files:** `scripts/load/*`, `docs/performance.md`.
- **Depends on:** T44.
- **Requirements:** scripted scenarios (catalogue reads, search, stream authorisation, event ingestion, upload processing throughput) with stated concurrency; seed generator for large catalogues; report p50/p95/p99, error rate, DB/worker saturation; benchmark FFmpeg speed to replace the 75× assumption.
- **Verify:** run scripts; attach results.
- **Acceptance:** results recorded with environment description; targets in `02` met or bottlenecks documented with proposed fixes; `03` updated with measured numbers.

### T46 — Deployment documentation  [ ]
- **Objective:** Production deployment guide.
- **Files:** `docs/deployment.md`, `docs/runbook.md`, `docs/backup-and-restore.md`.
- **Depends on:** T45.
- **Requirements:** topology (API, workers, Postgres, Redis, S3, CDN), configuration reference, migration procedure, scaling guidance, backups and restore drill, monitoring dashboards and alerts from `11`, incident runbook, cost notes from `03`.
- **Verify:** peer review against a clean environment; restore drill executed.
- **Acceptance:** a new engineer can deploy staging from the docs alone; restore drill documented with timings.
