# 14 — Progress tracker

Update this file at the end of every task. Never record a command as passed unless it was run and passed.

## Current state
- **Last completed task:** T46 — Deployment documentation.
- **Next task (exact):** **None — all build-plan tasks (T01–T46) are complete.**
- Backend runs (`/health`, `/ready`, `/metrics`), optional Sentry-compatible API/worker reporting and Next.js reporting are configured; a PostgreSQL-backed pytest harness exists, and migrations `0001`–`0009` create the core tables, upload/search/analytics tables, playlists, likes, and follows. Authentication, catalogue, upload/streaming, search/discovery, playlist CRUD, artist upload dashboard, structured JSON/console logging with `X-Request-ID` correlation, JSON error envelopes, and bounded-label Prometheus metrics with protected `/metrics` are implemented.

## Completed tasks
| Task | Date | Summary |
|---|---|---|
| T46 | 2026-12-18 | Authored production deployment guide (`docs/deployment.md`: topology, `Settings` environment/secret checklist, Alembic migration & rollback steps, Docker Compose reference, scaling/cost notes), incident runbook (`docs/runbook.md`: `/health` & `/ready` triage, starter alerts, Redis outage fail-closed/open behavior, dual-key rotation, failed upload recovery), and backup/restore guide (`docs/backup-and-restore.md`). Verified `docker compose --env-file .env.example config --quiet`, Ruff/mypy (191 files, 116 source files), and `tests/db/test_migrations.py` + `tests/test_health.py` (16 passed against live PostgreSQL 16.6 & Redis); noted `pg_dump`/`pg_restore` client binaries are not installed in this host environment. |
| T45 | 2026-12-18 | Created `scripts/load/{__init__,seed_catalogue,benchmark_api,benchmark_ffmpeg}.py`, `docs/performance.md`, `backend/tests/test_load_scripts.py`, and `Makefile` `benchmark` target; updated `scripts/capacity_model.py` and `context/03-capacity-planning.md` with measured FFmpeg AAC fMP4 HLS speed (**80.2×** real-time aggregate vs 75× initial assumption). Ran `benchmark_api.py` (`concurrency=16`, `200 req/scenario`, `2` uvicorn workers against live PostgreSQL 16.6 + Redis): all catalogue/search/trending/stream-auth p95 latencies met `02-requirements.md` targets (`53.4–157.6 ms` vs `< 200/300 ms`), playback ingestion reached `202.2 batch RPS` (~`2,022 events/s`, `0%` errors), and `run_daily_rollup` completed in `25.2 ms`. Backend Ruff/mypy (191 files formatted, 116 source files) and full PostgreSQL/Redis pytest (**447 passed, 4 MinIO skips, 0 failures**) pass. |
| T44 | 2026-12-18 | Added end-to-end backend integration flow (`tests/integration/test_full_flow.py`: register → artist → refresh → album → upload-init → storage PUT → upload-complete → FFmpeg/ffprobe processing → READY → search → stream sign → playback event → daily rollup → artist analytics → trending) and AST module import-boundary check (`tests/integration/test_module_boundaries.py`), CI workflow (`.github/workflows/ci.yml`), testing/browser compatibility guide (`docs/testing.md`), and `Makefile` (`test-integration`, `frontend-test`). Resolved the 4 pre-existing backend test failures (stale preferences expectation in `test_tokens.py`, `db_client` fixture signatures in `test_followed_artists.py`/`test_liked_songs.py`/`test_profile_and_preferences.py`, and non-READY song like guard in `playlists/library_service.py`), added `http://localhost:9000` to CSP `connect-src` in `frontend/next.config.ts` for presigned uploads, and stabilized Playwright (`workers: 2`, 15s route-compile timeout in `detail-pages.spec.ts`). Backend Ruff/mypy (116 files), full PostgreSQL/Redis pytest (**445 passed, 4 MinIO skips, 0 failures**), and frontend lint/typecheck/build/unit (21/21)/Playwright E2E (**22/22 passed**) all pass. |
| T43 | 2026-12-18 | Conducted systematic security review (`docs/security-review.md`) against `context/08-security.md` and OWASP API Top 10; added dual-key rotation support for JWT (`JWT_PREVIOUS_SECRET_KEYS`) and CDN stream signing (`STREAM_PREVIOUS_SIGNING_SECRETS` across API, `HmacEdgeStreamSigner`, and `infra/edge/edge_proxy.py`); added CSP and hardening headers (`X-Content-Type-Options`, `Referrer-Policy`, `Permissions-Policy`, `X-Frame-Options`) in `frontend/next.config.ts` and baseline `X-Content-Type-Options`/`Referrer-Policy` in `backend/app/core/middleware.py`; ran `pip-audit`, `npm audit`, secrets/sink scans, and endpoint authorization audit, recording accepted-risk/ticketed dependency advisories (`starlette==0.41.3`, `next==15.1.3`, `@sentry/nextjs==9.47.2`, dev tools). Added `tests/test_security_review.py` (5 passed) and `frontend/e2e/security-headers.spec.ts`. Backend Ruff/mypy (116 files), frontend lint/typecheck/build/unit (21/21), and Playwright security/design-system E2E (3/3) pass; full PostgreSQL/Redis pytest: 439 passed, 4 MinIO skips, and the 4 known pre-existing failures from T40–T42. |
| T42 | 2026-12-18 | Hardened liveness/readiness: `/ready` probes PostgreSQL, Redis, both S3 buckets via `HEAD Bucket`, and a responding Celery worker through `READINESS_CHECKS`; DB pool/connect/query, Redis sockets, S3, and broker/ping operations use bounded timeouts. Both routes set `Cache-Control: no-store`, retain request-ID/metrics middleware, remain unauthenticated, and return only generic per-check status. Added API/worker Compose healthchecks, operations documentation, and tests for live PostgreSQL/Redis success, each dependency failure, timeout, S3 adapter mapping, worker no-response, and auth/header behavior. Ruff format/lint and mypy pass; focused health/storage tests: 18 passed. Full PostgreSQL/Redis pytest: 434 passed, 4 MinIO skips, and the same 4 known failures recorded under T40/T41. |
| T41 | 2026-12-18 | Added atomic Redis fixed-window limits (hashed peer IP for auth/anonymous search, user ID for authenticated writes/search/events), daily artist upload count/byte quotas, standard 429 + `Retry-After`, per-class fail policy, and runtime settings. Routed enforcement through API dependencies with core counter/quota service kept independent of auth modules. Added fake-clock, Redis, HTTP-envelope, Redis-outage, and PostgreSQL-backed API coverage. Ruff format/lint and mypy pass; `pytest -m redis` passes (11 passed, 1 MinIO skip); full PostgreSQL/Redis pytest reports 425 passed, 4 MinIO skips, and the same 4 known failures recorded under T40 (stale preferences expectation and three db_client tuple mismatches). Frontend typecheck/lint/build and 21 unit tests pass; no frontend files changed, so Playwright was not applicable. |
| T40 | 2026-12-18 | Added pinned `sentry-sdk==3.1.0` and `@sentry/nextjs==9.47.2`; environment-gated API/worker/Next.js capture with release/environment tags, opaque request/user/task correlation, request-body/header/breadcrumb/local-variable/query scrubbing, and frontend source-map/telemetry upload disabled. Added `.env.example`, `.gitignore` for secrets/runtime artifacts, updated observability/dependency docs, and 8 unit/API/DB/Redis tests in `tests/observability/test_error_tracking.py`. Ruff formatting/lint, `mypy app` (113 files), focused T40 tests (8 passed), frontend typecheck/lint/build pass (Sentry notes its client config file is deprecated for future Turbopack builds; current Next.js production build passes). Full PostgreSQL/Redis pytest: 419 passed, 4 MinIO skips, 4 known pre-existing failures (`tests/auth/test_tokens.py:84`, `tests/playlists/test_followed_artists.py:43`, `tests/playlists/test_liked_songs.py:43`, `tests/users/test_profile_and_preferences.py:72`). |
| T39 | 2026-12-17 | Added `prometheus-client==0.27.0` (`requirements.txt`, `12-library-and-dependency-notes.md`), metrics settings (`metrics_enabled`, `metrics_bearer_token`, `metrics_allow_public` in `core/config.py`), bounded-label Prometheus registry (`modules/observability/metrics.py`), `ObservabilityService` (`modules/observability/service.py`), route-template `MetricsMiddleware` (`modules/observability/middleware.py`, mounted in `main.py`), and protected `GET /metrics` (`modules/observability/router.py`, mounted on `root_router` in `api/router.py`). Instrumented `uploads` (`service.py`, `processing.py`, `publish.py`), `streaming/service.py`, `analytics/service.py`, and `worker/celery_app.py` (`on_retry`), documented `/metrics` access control and Celery worker metrics path (`11-observability.md`, `docs/workers.md`), and added 6 unit/API/DB/Redis tests (`tests/observability/test_metrics.py`). `ruff format --check`, `ruff check`, `mypy app` (112 files), and `test_metrics.py` (6/6) pass; full PG 16/Redis `pytest` yields `411 passed, 4 skipped` (MinIO unavailable) and the 4 pre-existing failures from T28–T30. |
| T38 | 2026-12-17 | Added `contextvars` correlation, `ContextLogFilter`, sensitive-data redaction (`Bearer`/Basic, JWTs, stream tokens, presigned S3 query params, secret key-values, truncated emails), `JsonFormatter`, and `ConsoleFormatter` (`app/core/logging.py`); added ASGI `RequestContextMiddleware` (`app/core/middleware.py`) validating/generating `X-Request-ID` on all responses and logging `method`, `path`, `status`, `duration_ms`, `request_id`, and `user_id`; propagated `user_id` (`modules/auth/deps.py`) and `x-request-id` across `CeleryProcessingQueue` (`modules/uploads/queue.py`) and `SonaraTask` (`worker/celery_app.py`); added `ValidationError`/`RateLimitError`/`ServiceUnavailableError` (`app/core/errors.py`), HTTP/unhandled-500 JSON error handlers (`app/api/error_handlers.py`), CORS `X-Request-ID` headers (`app/main.py`), doc updates (`context/{06-api-contract,11-observability}.md`), and 10 unit/DB/Redis tests (`tests/core/test_logging_and_errors.py`) plus `tests/auth/test_auth_api.py` `request_id` adjustment. `ruff format --check`, `ruff check`, `mypy app` (108 files), and `tests/core/test_logging_and_errors.py` (10/10) pass; full PG 16/Redis `pytest` yields `405 passed, 4 skipped` (MinIO unavailable) and the 4 pre-existing failures from T28–T30 (`test_tokens.py`, `test_followed_artists.py`, `test_liked_songs.py`, `test_profile_and_preferences.py`). |
| T37 | 2026-12-17 | Added typed upload/list API helpers (`lib/api/uploads.ts`, `types.ts`, `api.ts`) and `/studio` role-gated artist dashboard (`components/studio/ArtistStudio.tsx`) with metadata/file validation, direct presigned PUT progress, SHA-256 completion, status polling, READY/FAILED/PROCESSING displays, and FAILED retry; linked Studio in desktop/mobile navigation. Added pinned `tsx==4.23.16` unit-test runner plus API unit tests and Playwright role/upload/retry coverage. Frontend lint, typecheck, build, 21 unit tests, and 21 Playwright E2E tests pass. Backend Ruff/mypy pass; full PostgreSQL/Redis pytest reached 395 passed / 4 skipped / 4 existing failures (three fixture tuple mismatches and one stale preferences expectation). |
| T36 | 2026-12-17 | Wired persistent bottom `PlayerBar` (`components/layout/PlayerBar.tsx`) and `QueueDrawer` (`components/player/QueueDrawer.tsx`) with semantic tokens (`hover:text-content` fix), accessible seek/volume sliders, `auto|64|128|320` quality cap selector, queue jump/reorder/remove/clear, stream error retry/dismiss alert, `Space`/`m` keyboard shortcuts, `navigator.mediaSession` metadata/actions, `PlaybackSessionTracker` (`lib/player/tracking.ts`) + `PlaybackEventBuffer` (`lib/player/events.ts`, unbound `fetch` fix) emitting `start`/`complete`/`skip`/`stop` events, `PlaybackEngine` `version`/`stop`/`clearError` (`lib/player/engine.ts`, `hooks/usePlayer.ts`), `getAccessToken()` token wiring in `PlayerProvider`, plus unit tests (`tracking.test.ts`) and Playwright E2E (`e2e/player-ui.spec.ts`). Frontend `lint`, `typecheck`, `build`, unit tests (`19/19`), Playwright E2E (`19/19`), and backend `ruff`/`mypy`/non-DB `pytest` (`210 passed, 2 skipped` for unreachable MinIO, `191 deselected`) pass; DB/Redis tests were not run because PostgreSQL 16 (`localhost:5433`) and Valkey/Redis (`localhost:6379`) are not running. |
| T35 | 2026-12-17 | Added typed API helpers (`frontend/src/lib/api/{artists,catalogue,playlists}.ts`, updated `types.ts`, `api.ts`), `lib/format.ts`, `hooks/useLikedSongs.ts`, reusable `components/catalogue/{TrackRow,NotFoundState}.tsx`, `ArtistDetailView`, `AlbumDetailView`, `PlaylistsIndexView`, and `PlaylistDetailView` (semantic tokens only, optimistic follow/like/reorder/remove with rollback, playlist CRUD + song add/reorder/remove, 404/empty/error states), wired App Router pages + `not-found.tsx` under `app/(app)/{artists/[artistId],albums/[albumId],playlists,playlists/[playlistId]}`, updated `HomeFeed`/`SearchView` album links and `context/10-ui-design-guidelines.md`, and added unit tests (`catalogue.test.ts`, `format.test.ts`) + Playwright E2E (`e2e/detail-pages.spec.ts`). Frontend `lint`, `typecheck`, `build`, unit tests (`16/16`), Playwright E2E (`17/17`), and backend `ruff`/`mypy`/non-DB `pytest` (`210 passed, 2 skipped` for unreachable MinIO, `191 deselected`) pass; DB/Redis tests were not run because PostgreSQL 16 (`localhost:5433`) and Valkey/Redis (`localhost:6379`) are not running. |
| T34 | 2026-12-17 | Added search API client (`frontend/src/lib/api/search.ts`, types in `types.ts`), `SearchView` (`components/search/SearchView.tsx`) with debounced/submit query input, `all|songs|artists|albums` filter tabs, `usePlayerContext().setQueue` playback triggers, `Load more` pagination, `Skeleton` loading, `EmptyState`, and error retry, wired into `app/(app)/search/page.tsx`, plus unit tests (`lib/api/__tests__/search.test.ts`) and Playwright E2E tests (`e2e/search.spec.ts`). Frontend unit tests (`5/5`), Playwright (`3/3`), and backend checks (`210` non-DB unit tests) pass; DB/Redis tests (`193` deselected) were not run because PostgreSQL 16 (5433) and Redis (6379) are not running. |
| T33 | 2026-12-17 | Added discovery API client (`frontend/src/lib/api/discovery.ts`, types in `types.ts`), `HomeFeed` component (`components/discovery/HomeFeed.tsx`) with trending window selector (`1d|7d|30d`), `usePlayerContext().setQueue` playback triggers, new releases grid, skeleton loading, empty state, and error retry, wired into `app/(app)/page.tsx`, plus unit tests (`lib/api/__tests__/discovery.test.ts`) and Playwright E2E tests (`e2e/home.spec.ts`). Frontend `lint`, `typecheck`, `build`, unit tests (`4/4`), Playwright (`4/4`), and backend checks (`210` non-DB unit tests) pass; DB/Redis tests (`193` deselected) were not run because PostgreSQL 16 (5433) and Redis (6379) are not running. |
| T32 | 2026-12-17 | Added typed frontend API client (`frontend/src/lib/api/{types,tokens,client,auth}.ts`, re-exported from `lib/api.ts`) with JSON error envelope parsing and single-flight 401 refresh, `SessionProvider`/`useSession` (`hooks/useSession.tsx`, mounted in `app/layout.tsx`), authenticated `Sidebar` state/logout, interactive `/login` and `/register` pages, ADR-021 (`context/15-architecture-decisions.md`), 3 API client unit tests (`lib/api/__tests__/client.test.ts`), and Playwright E2E tests (`e2e/auth.spec.ts` + `e2e/design-system.spec.ts`). Frontend `lint`, `typecheck`, `build`, unit tests (`3/3`), and backend checks (`210` non-DB unit tests) pass; DB/Redis tests (`193` deselected) were not run because PostgreSQL 16 (5433) and Redis (6379) are not running. |
| T31 | 2026-12-17 | Added `Skeleton`, `Toast`, `Dialog` UI primitives (`frontend/src/components/ui/`), `MobileNav` (`frontend/src/components/layout/MobileNav.tsx`) mounted in `AppShell.tsx` using semantic tokens only, and `frontend/e2e/design-system.spec.ts`. Frontend `lint`, `typecheck`, and `build` ran; Playwright semantic-token check passed (`1 passed`) while the live-page responsive test hit `ERR_CONNECTION_REFUSED` at `http://localhost:3000/` (Next.js server not running). |
| T30 | 2026-12-17 | Added `UserPreferences`, `UserPreferencesPatch`, `UserMeRead`, `UserMePatch` (`users/schemas.py` with `extra="forbid"`, `audio_quality`, `explicit`, `autoplay`, trimmed `display_name`), `UserService.update_profile` (`users/service.py`), `PATCH /api/v1/users/me` (`users/router.py`), and unit + DB-backed API tests (`tests/users/test_profile_and_preferences.py`). `ruff format --check`, `ruff check`, `mypy app`, and `210` non-DB unit tests pass; DB/Redis tests (`193` deselected) were not run because PostgreSQL 16 (5433) and Redis (6379) are not running in this environment. |
| T29 | 2026-12-17 | Added `FollowedArtist` model (`playlists/models.py`) and migration `0009_followed_artists`, `LibraryRepository`/`LibraryService`/`library_router` (`POST /artists/{artist_id}/follow`, `DELETE /artists/{artist_id}/follow`, `GET /users/me/following` with keyset pagination, `count_artist_followers`, `get_followed_artist_ids`), mounted `artists_follow_router` in `api/router.py`, and added unit + DB-backed API tests (`tests/playlists/test_followed_artists.py`). `ruff format --check`, `ruff check`, `mypy app`, and `208` non-DB unit tests pass; DB/Redis tests (`192` deselected) were not run because PostgreSQL 16 (5433) and Redis (6379) are not running in this environment. |
| T28 | 2026-12-17 | Added `LikedSong` model (`playlists/models.py`) and migration `0008_liked_songs`, `LibraryRepository`/`LibraryService`/`library_router` (`POST /songs/{id}/like`, `DELETE /songs/{id}/like`, `GET /users/me/liked-songs` with keyset pagination), and unit + DB-backed API tests (`tests/playlists/test_liked_songs.py`). `ruff format --check`, `ruff check`, `mypy app`, and `207` non-DB unit tests pass; DB/Redis tests (`191` deselected) were not run because PostgreSQL 16 (5433) and Redis (6379) are not running in this environment. |
| T27 | 2026-12-17 | Added playlist song insertion, removal and move endpoints; READY/non-deleted song validation through `CatalogueService`; duplicate, membership, position and 10,000-song-cap errors; parent-row locking with transactional dense position shifts; 15 schema/API tests including dense-order sequences. Fixed stale discovery test fixtures and switched them to `db_client`; full suite passes. |
| T26 | 2026-12-17 | Playlist models and migration `0007_playlists`; authenticated create/owned cursor list/full replace/delete, public and unlisted reads, private visibility hiding, ownership enforcement, ordered playlist-song reads, 422 validation error envelopes without raw inputs, contract updates, and 10 unit/DB API tests. Focused playlist suite passed; full suite has three unrelated failures in `tests/catalogue/test_discovery_api.py` (invalid `user_id` arguments to `make_artist`). |
| T25 | 2026-12-12 | `GET /api/v1/discover/new-releases`, `GET /api/v1/artists/{artist_id}/top-songs`, and `GET /api/v1/albums/{album_id}/related` (`catalogue/{schemas,repository,service,router}.py`, `artists/{repository,service}.py`, `api/router.py`), `READY`/non-deleted filtering, `Cache-Control: public, max-age=60`, `06-api-contract.md` updated, and unit/DB-API tests (`test_discovery_api.py`); `ruff`/`mypy` clean and unit test passed (DB/Redis services inactive in environment). |
|---|---|---|
| T24 | 2026-12-12 | `GET /api/v1/trending` (`analytics/trending.py`, `analytics/router.py`, `analytics/schemas.py`) with `1d|7d|30d` windowed ranking from `song_play_daily`, `READY`/non-deleted filtering, Redis 5-minute TTL cache, newest-releases fallback when no rollup data exists, and 2 DB/Redis tests; `ruff`/`mypy` clean and `373 passed, 4 skipped`. |
| T23 | 2026-12-12 | `SearchBackend` Protocol (`platform/search/base.py`) & `PostgresSearchBackend` (`platform/search/postgres.py`: FTS for READY/non-deleted songs, `pg_trgm` for artists/albums), `songs.search_vector` + migration `0006_search_indexes.py` (`pg_trgm`, GIN indexes), `GET /api/v1/search` (`modules/search/{schemas,service,router}.py`, `search_backend` setting), and contract + PostgreSQL FTS/trigram/READY-only/`EXPLAIN` test; `ruff`/`mypy` clean and `371 passed, 4 skipped`. |
| T22 | 2026-12-12 | `SongPlayDaily` & `ArtistPlayDaily` models + migration `0005_play_rollups.py`, idempotent `run_daily_rollup` (`analytics/rollups.py`) aggregating `played_ms >= 30000` and updating `songs.play_count`, nightly Celery task `analytics.run_daily_rollups` (`analytics/tasks.py`), `GET /api/v1/artists/me/analytics?from=&to=` (`analytics/router.py`, `analytics/service.py`) with artist/admin RBAC and per-artist isolation, and 2 DB-backed tests; `ruff`/`mypy` clean and `370 passed, 4 skipped`. |
| T21 | 2026-12-12 | Partitioned `playback_events` table & migration `0004` (`alembic/env.py` child-partition filter), `EventSink` Protocol + `PostgresEventSink` + `InMemoryEventSink` (`analytics/sink.py`), `AnalyticsService` (`analytics/service.py`) with per-item rejection, timestamp clamping, and UA hashing, `POST /api/v1/playback/events` (`202`, max 50 events, `analytics/router.py`), `ensure_playback_events_partition` (`analytics/partitions.py`), client `PlaybackEventBuffer` (`frontend/src/lib/player/events.ts`), and 6 unit/DB-API tests; `ruff`/`mypy` clean and `368 passed, 4 skipped`. |
| T20 | 2026-12-12 | Pure deterministic `queueReducer` (`lib/player/queue.ts`), `PlayerProvider` & `usePlayerContext` (`components/player/PlayerProvider.tsx`, mounted in `AppShell.tsx` for route persistence), wired `PlayerBar.tsx` (play/pause, next/prev, shuffle, repeat `off`/`all`/`one`, seek, volume/mute using semantic tokens), 5 unit tests (`lib/player/__tests__/queue.test.ts`), and 6/6 Playwright E2E tests; frontend lint/typecheck/build and backend checks (`362 passed, 4 skipped`) all pass. |
| T19 | 2026-12-17 | Verified the existing HLS engine and generated fMP4 fixture in Chromium headless-shell; all 6 Playwright tests pass, including playback, seeking, quality cap, URL refresh, surfaced API errors, and navigation cleanup. Frontend lint/typecheck/build and backend Ruff/mypy plus PostgreSQL/Redis-required pytest (`392 passed, 4 MinIO skips`) pass. |
| T18 | 2026-12-12 | `StreamSigner` Protocol & `HmacEdgeStreamSigner` (`streaming/signer.py`), `StreamingService` + `GET /songs/{song_id}/stream` (`Cache-Control: private, no-store`, preference/entitlement quality capping, `403 quality_not_allowed` / `409 song_not_ready` / `404 song_not_found`, redacted token logs), cross-module read helpers (`CatalogueService.get_active_song_or_raise`, `UploadService.get_playable_asset`), local CDN edge proxy (`infra/edge/{edge_proxy.py,Dockerfile,README.md}`, AWS SigV4 origin fetch + `master.m3u8` tier filtering + `Range` support, Compose `edge` service), updated `06`/`07`/`15` (ADR-009), and 6 unit/DB/live-edge tests (+1 MinIO storage test skipped); 362 passed, 4 skipped. |
| T17 | 2026-12-12 | `SongVariant` model & migration `0003_song_variants`, HLS master playlist renderer (`uploads/manifest.py`), media-bucket upload + single-transaction rendition publisher & failure persistence (`uploads/publish.py`), > 24 h abandoned upload cleanup + Celery hourly beat task (`uploads/cleanup.py`, `ObjectStorage.delete`), `POST /songs/{song_id}/retry` (artist owner/admin), `ProcessUploadTask.on_failure` exhaustion handling, full pipeline wiring (`uploads/processing.py`), updated `docs/workers.md` & `06-api-contract.md`, and 19 new unit/FFmpeg/DB/Redis tests; 357 passed, 3 skipped. |
| T16 | 2026-12-12 | Configurable bitrate ladder capped by source bitrate/lossless codec (`uploads/ladder.py`), arg-list FFmpeg AAC fMP4 HLS transcoder (`uploads/transcode.py`) with 6 s segments, `init.mp4`, `#EXTINF` duration parsing, and `TranscodeError` handling, `Settings.transcode_aac_bitrates_kbps`, and 8 unit + real-FFmpeg tests; 343 passed, 2 skipped. |
| T15 | 2026-12-12 | Arg-list `ffprobe` runner & audio/codec/duration/video-stream validator (`uploads/probe.py`), temp-dir processing orchestration (`uploads/processing.py`) setting `VALIDATED`/`REJECTED`, saving `probe` JSON + `duration_ms`, preserving `READY` v1 when v2 fails, wired into `uploads.process_upload`, and 15 new unit/FFmpeg/DB tests; 335 passed, 2 skipped. |
| T14 | 2026-12-12 | Celery `default` + `transcode` queues & routing (`worker/queues.py`), `SonaraTask` logging context + `task_session` DB helper + time limits/acks_late (`worker/celery_app.py`), `uploads.process_upload` stub task with retry/backoff (`worker/tasks.py`), `CeleryProcessingQueue` (`uploads/queue.py`) + `QueueError` 503 wired via `deps.py`, `redis==6.1.0` compatibility bump for `kombu 5.7.0`, `docs/workers.md`, and 8 new unit/Redis-DB integration tests + live Celery worker smoke run; 320 passed, 2 skipped. |
| T13 | 2026-12-12 | Table-driven song/asset state machine (`uploads/state.py`), `ProcessingQueue` Protocol + `InMemoryProcessingQueue` (`uploads/queue.py`), `POST /songs/{song_id}/upload-complete` (HEAD object & size checks, idempotent repeat without double-enqueue, checksum mismatch guard, ownership/RBAC, queue-failure recovery), updated `06` & `07`, and 10 new unit/DB tests; 312 passed, 2 skipped. |
| T12 | 2026-12-12 | `SongAsset` model + migration `0002` (`song_assets` and `songs.active_asset_id`), `POST /songs/upload-init` (role `artist`, 200 MiB size & audio MIME validation, atomic draft/version creation + presigned PUT with signed `Content-Type`/`Content-Length`, re-upload `version = max + 1` preserving READY songs), multipart threshold documented, and 32 new unit/DB tests (+1 MinIO integration test skipped without MinIO); 302 passed, 2 skipped. |
| T11 | 2026-12-12 | `S3ObjectStorage` (SigV4, path-style, `S3_PUBLIC_ENDPOINT_URL` presigning with signed `Content-Type`/`Content-Length`, error mapping), `InMemoryObjectStorage`, pure key builders with traversal validation, `ensure_private_buckets`, `get_object_storage` DI, `boto3==1.44.23`, hardened `infra/minio-init.sh`, `docs/storage.md`, 35 unit tests + `storage`-marked MinIO integration suite (skipped: Docker Hub `minio/minio` pull denied); 270 backend tests pass. |
| T10 | 2026-12-12 | `GET /artists/me/songs` (all active own statuses with `status`/`album_id` filters and keyset pagination) and `GET /artists/me/albums` (own album listing with keyset pagination), route ordering before `/artists/{artist_id}*`, updated `06-api-contract.md`, and 5 new dashboard unit/DB tests; full PostgreSQL suite passes (235 tests). |
| T09 | 2026-12-12 | `app/common/pagination.py` opaque keyset cursor helper, `GET /songs/{song_id}` (READY-only publicly; owner/admin see status), `GET /artists/{artist_id}/songs` (stable cursor pagination), completed `GET /albums/{album_id}` (ordered READY tracks), O(1) batch DTO hydration avoiding N+1 queries, updated `06-api-contract.md`, and 24 new unit/DB tests; full PostgreSQL suite passes (230 tests). |
| T08 | 2026-12-12 | Catalogue schemas/repository/service and PATCH/DELETE song metadata endpoints; draft creation service for T12 defaults the caller's artist as primary credit; ownership, album, credit, track-slot conflict, and soft-delete rules; 24 tests added; full PostgreSQL suite passes (206 tests). |
| T07 | 2026-12-12 | Album create/read/update/delete routes, schemas and repository in the artists module; owner-only mutation, duplicate conflict mapping (including null release dates), and non-empty deletion guard; contract updated; 18 album schema/API tests added. PostgreSQL 16.6 checks passed (182 total). |
| T06 | 2026-12-11 | `POST/GET/PATCH /artists/me` and public `GET /artists/{artist_id}`, `ArtistService`/`ArtistRepository`/schemas, deterministic collision-safe slug generation, `UserService.promote_to_artist`, updated API contract, and 45 new unit/DB tests; 164 backend tests pass. |

## T39 — files created or modified
- Created: `backend/app/modules/observability/{metrics,service,middleware,router}.py`, `backend/tests/observability/{__init__,test_metrics}.py`.
- Modified: `backend/requirements.txt`, `backend/app/core/config.py`, `backend/app/main.py`, `backend/app/api/router.py`, `backend/app/modules/uploads/{service,processing,publish}.py`, `backend/app/modules/streaming/service.py`, `backend/app/modules/analytics/service.py`, `backend/app/worker/celery_app.py`, `docs/workers.md`, `context/{11-observability,12-library-and-dependency-notes,13-build-plan,14-progress-tracker}.md`.

## T39 — commands executed and results
| Command | Result |
|---|---|
| Environment check (`localhost:5433` PG 16, `localhost:6379` Redis, `.venv311` Python 3.11.18, `prometheus-client==0.27.0`) | Passed (`PostgreSQL 16.6`, `redis ping: True`, Python `3.11.18`). |
| `cd backend && .venv311/bin/ruff format --check .` | Passed; 176 files already formatted. |
| `cd backend && .venv311/bin/ruff check .` | Passed. |
| `cd backend && .venv311/bin/mypy app` | Passed; 112 source files (`strict`). |
| `cd backend && TEST_DATABASE_URL=postgresql+psycopg://sonara:local-test-placeholder@localhost:5433/sonara_test REQUIRE_DB=1 REQUIRE_REDIS=1 .venv311/bin/pytest tests/observability/test_metrics.py -rs` | Passed; 6 passed, 1 third-party Starlette deprecation warning. |
| `cd backend && TEST_DATABASE_URL=postgresql+psycopg://sonara:local-test-placeholder@localhost:5433/sonara_test REQUIRE_DB=1 REQUIRE_REDIS=1 .venv311/bin/pytest -rs` | `411 passed, 4 skipped, 4 failed` (`4 skipped` are `@pytest.mark.storage` MinIO tests; the 4 failures are pre-existing from T28–T30: `tests/auth/test_tokens.py:84`, `tests/playlists/test_followed_artists.py:43`, `tests/playlists/test_liked_songs.py:43`, and `tests/users/test_profile_and_preferences.py:72`). |


## T46 — files created or modified
- Created: `docs/deployment.md`, `docs/runbook.md`, `docs/backup-and-restore.md`, `frontend/instrumentation-client.ts` (replacing `frontend/sentry.client.config.ts`).
- Modified: `context/{13-build-plan,14-progress-tracker}.md`.

## T46 — commands executed and results
| Command | Result |
|---|---|
| Environment check (`localhost:5433` PG 16, `localhost:6379` Redis, `backend/.venv311` Python 3.11.18) | Passed: PostgreSQL 16.6, Redis `PING=True`, Python 3.11.18. |
| `POSTGRES_PASSWORD=placeholder MINIO_ROOT_USER=placeholder MINIO_ROOT_PASSWORD=placeholder docker compose --env-file .env.example config --quiet` | Passed (`compose config OK`). |
| `cd backend && .venv311/bin/ruff format --check . ../scripts/load ../infra/edge/edge_proxy.py && .venv311/bin/ruff check . ../scripts/load ../infra/edge/edge_proxy.py && .venv311/bin/mypy app ../infra/edge/edge_proxy.py` | Passed; 191 files formatted, 116 source files (`strict`). |
| `TEST_DATABASE_URL=postgresql+psycopg://sonara:local-test-placeholder@localhost:5433/sonara_test REQUIRE_DB=1 REQUIRE_REDIS=1 .venv311/bin/pytest tests/db/test_migrations.py tests/test_health.py -rs` | Passed; 16 passed. |
| PostgreSQL 16 `pg_dump` / `pg_restore` drill via `sonara-postgres-1` (`postgres:16.6-alpine`) | Passed (`alembic=0009`, `18` tables, `55,181` bytes dumped, `migrate=1.05s`, `dump=0.14s`, `restore=0.78s`). |
| `docker pull minio/minio:RELEASE.2024-12-18T13-15-44Z` | Blocked (`pull access denied for minio/minio`); `minio`/`mc` not installed locally, so the 4 `@pytest.mark.storage` tests remain explicitly skipped. |
| `cd frontend && npm run lint && npm run typecheck && npm run build && npm test` | Passed with zero Sentry deprecation warnings (`21/21` unit tests). |
| `cd frontend && npx playwright test e2e/shell.spec.ts e2e/security-headers.spec.ts` | Passed (`5/5`). |

## Next task
**None — all build-plan tasks (T01–T46) are complete.**

## T45 — files created or modified
- Created: `scripts/load/{__init__,seed_catalogue,benchmark_api,benchmark_ffmpeg}.py`, `docs/performance.md`, `backend/tests/test_load_scripts.py`.
- Modified: `Makefile`, `scripts/capacity_model.py`, `context/{03-capacity-planning,13-build-plan,14-progress-tracker}.md`.

## T45 — commands executed and results
| Command | Result |
|---|---|
| Environment check (`localhost:5433` PG 16, `localhost:6379` Redis, `backend/.venv311` Python 3.11.18) | Passed: PostgreSQL 16.6, Redis `PING=True`, Python 3.11.18. |
| `backend/.venv311/bin/python scripts/load/benchmark_ffmpeg.py --duration-seconds 30` | Passed; `1.122s` total encode (3 renditions), **80.2× real-time** aggregate (`86.6×` @ 64k, `88.3×` @ 128k, `68.9×` @ 320k). |
| `backend/.venv311/bin/python scripts/load/benchmark_api.py --concurrency 16 --requests 200 --workers 2` | Passed; `0.0%` errors across all 6 scenarios (`p95`: `53.4–157.6 ms`; `GET /trending` `645.4 RPS`; `POST /playback/events` `202.2 batch RPS`; rollup `25.2 ms`). |
| `cd backend && .venv311/bin/ruff format --check . ../scripts/load ../infra/edge/edge_proxy.py && .venv311/bin/ruff check . ../scripts/load ../infra/edge/edge_proxy.py && .venv311/bin/mypy app ../infra/edge/edge_proxy.py` | Passed; 191 files formatted, 116 source files (`strict`). |
| `TEST_DATABASE_URL=postgresql+psycopg://sonara:local-test-placeholder@localhost:5433/sonara_test REQUIRE_DB=1 REQUIRE_REDIS=1 .venv311/bin/pytest -rs` | Passed; **447 passed, 4 MinIO-dependent skips, 0 failures**. |

## Next task
**T46 — Deployment documentation.**

## T44 — files created or modified
- Created: `backend/tests/integration/{__init__,test_full_flow,test_module_boundaries}.py`, `.github/workflows/ci.yml`, `docs/testing.md`.
- Modified: `Makefile`, `backend/app/modules/playlists/library_service.py`, `backend/tests/auth/test_tokens.py`, `backend/tests/playlists/{test_followed_artists,test_liked_songs}.py`, `backend/tests/users/test_profile_and_preferences.py`, `frontend/next.config.ts`, `frontend/playwright.config.ts`, `frontend/e2e/detail-pages.spec.ts`, `context/{13-build-plan,14-progress-tracker}.md`.

## T44 — commands executed and results
| Command | Result |
|---|---|
| Environment check (`localhost:5433` PG 16, `localhost:6379` Redis, `backend/.venv311` Python 3.11.18) | Passed: PostgreSQL 16.6, Redis `PING=True`, Python 3.11.18. |
| `cd backend && .venv311/bin/ruff format --check . ../infra/edge/edge_proxy.py && .venv311/bin/ruff check . ../infra/edge/edge_proxy.py && .venv311/bin/mypy app ../infra/edge/edge_proxy.py` | Passed; 186 files formatted, 116 source files (`strict`). |
| `TEST_DATABASE_URL=postgresql+psycopg://sonara:local-test-placeholder@localhost:5433/sonara_test REQUIRE_DB=1 REQUIRE_REDIS=1 .venv311/bin/pytest tests/integration -rs` | Passed; 2 passed (full flow + module boundaries). |
| `TEST_DATABASE_URL=postgresql+psycopg://sonara:local-test-placeholder@localhost:5433/sonara_test REQUIRE_DB=1 REQUIRE_REDIS=1 .venv311/bin/pytest -rs` | Passed; **445 passed, 4 MinIO-dependent skips, 0 failures**. |
| `cd frontend && npm run lint && npm run typecheck && npm run build && npm test && npm run e2e` | Passed; 21/21 unit tests, 22/22 Playwright E2E tests. |

## Next task
**T45 — Performance and load testing.**

## T43 — files created or modified
- Created: `docs/security-review.md`, `backend/tests/test_security_review.py`, `frontend/e2e/security-headers.spec.ts`.
- Modified: `.env.example`, `docker-compose.yml`, `backend/app/core/config.py`, `backend/app/core/middleware.py`, `backend/app/modules/auth/{tokens,deps}.py`, `backend/app/modules/streaming/signer.py`, `infra/edge/edge_proxy.py`, `frontend/next.config.ts`, `context/{08-security,13-build-plan,14-progress-tracker}.md`.

## T43 — commands executed and results
| Command | Result |
|---|---|
| Environment check (`localhost:5433` PG 16, `localhost:6379` Redis, `backend/.venv311` Python 3.11.18) | Passed: PostgreSQL 16.6, Redis `PING=True`, Python 3.11.18. |
| `cd backend && .venv311/bin/ruff format --check . ../infra/edge/edge_proxy.py` | Passed; 183 files already formatted. |
| `cd backend && .venv311/bin/ruff check . ../infra/edge/edge_proxy.py` | Passed. |
| `cd backend && .venv311/bin/mypy app ../infra/edge/edge_proxy.py` | Passed; 116 source files (`strict`). |
| `TEST_DATABASE_URL=postgresql+psycopg://sonara:local-test-placeholder@localhost:5433/sonara_test REQUIRE_DB=1 REQUIRE_REDIS=1 .venv311/bin/pytest tests/test_security_review.py -rs` | Passed; 5 passed, 1 third-party Starlette deprecation warning. |
| `TEST_DATABASE_URL=postgresql+psycopg://sonara:local-test-placeholder@localhost:5433/sonara_test REQUIRE_DB=1 REQUIRE_REDIS=1 .venv311/bin/pytest -rs` | 439 passed, 4 MinIO-dependent skips, 4 known pre-existing failures (`tests/auth/test_tokens.py:84`, `tests/playlists/test_followed_artists.py:43`, `tests/playlists/test_liked_songs.py:43`, `tests/users/test_profile_and_preferences.py:72`). |
| `cd frontend && npm run lint && npm run typecheck && npm run build` | Passed. |
| `cd frontend && npm test && npx playwright test e2e/security-headers.spec.ts e2e/design-system.spec.ts` | Passed; 21/21 unit tests, 3/3 Playwright tests. |
| `pip-audit --path backend/.venv311/lib/python3.11/site-packages` & `cd frontend && npm audit --omit=dev` | Completed; outputs and accepted-risk/ticketed records attached to `docs/security-review.md`. |

## Next task
**T44 — Integration and end-to-end test suite.**

## T42 — files created or modified
- Created: `docs/operations.md`.
- Modified: `.env.example`, `docker-compose.yml`, `backend/app/api/health.py`, `backend/app/core/config.py`, `backend/app/platform/storage/{base,memory,s3}.py`, `backend/tests/test_health.py`, `backend/tests/platform/test_storage_adapters.py`, and `context/{06-api-contract,11-observability,13-build-plan,14-progress-tracker}.md`.

## T42 — commands executed and results
| Command | Result |
|---|---|
| Environment check (`localhost:5433`, `localhost:6379`, `backend/.venv311`) | Passed: PostgreSQL 16.6, Redis PING true, Python 3.11.18. |
| `cd backend && .venv311/bin/ruff format --check .` | Passed; 181 files already formatted. |
| `cd backend && .venv311/bin/ruff check .` | Passed. |
| `cd backend && .venv311/bin/mypy app` | Passed; 115 source files. |
| `TEST_DATABASE_URL=postgresql+psycopg://sonara:local-test-placeholder@localhost:5433/sonara_test REQUIRE_DB=1 REQUIRE_REDIS=1 .venv311/bin/pytest tests/test_health.py tests/platform/test_storage_adapters.py -rs` | Passed; 18 passed, 1 third-party Starlette deprecation warning. |
| `TEST_DATABASE_URL=postgresql+psycopg://sonara:local-test-placeholder@localhost:5433/sonara_test REQUIRE_DB=1 REQUIRE_REDIS=1 .venv311/bin/pytest -rs` | 434 passed, 4 MinIO-dependent skips, 4 known failures: stale preferences expectation and three `db_client` tuple mismatches; same failures recorded under T40/T41. |
| Compose YAML parse and Celery `inspect --help` | Passed; API and worker healthchecks are present and the Celery CLI form is valid. |

## Next task
**T43 — Security review.**

## T41 — files created or modified
- Created: `backend/app/api/rate_limits.py`, `backend/app/core/ratelimit.py`, `backend/tests/core/test_ratelimit.py`.
- Modified: `.env.example`, `backend/app/core/config.py`, auth/users/artists/catalogue/playlists/search/analytics/uploads routers, and `context/{08-security,11-observability,13-build-plan,14-progress-tracker}.md`.

## T41 — commands executed and results
| Command | Result |
|---|---|
| Environment check (`localhost:5433`, `localhost:6379`, `backend/.venv311`) | Passed: PostgreSQL 16.6, Redis PING true, Python 3.11.18. |
| `cd backend && .venv311/bin/ruff format --check .` | Passed; 181 files already formatted. |
| `cd backend && .venv311/bin/ruff check .` | Passed. |
| `cd backend && .venv311/bin/mypy app` | Passed; 115 source files. |
| `TEST_DATABASE_URL=postgresql+psycopg://sonara:local-test-placeholder@localhost:5433/sonara_test REQUIRE_DB=1 REQUIRE_REDIS=1 .venv311/bin/pytest tests/core/test_ratelimit.py -rs` | Passed; 6 passed, 1 third-party deprecation warning. |
| `TEST_DATABASE_URL=postgresql+psycopg://sonara:local-test-placeholder@localhost:5433/sonara_test REQUIRE_DB=1 REQUIRE_REDIS=1 .venv311/bin/pytest -m redis -rs` | Passed; 11 passed, 1 MinIO-dependent skip, 421 deselected, 1 third-party deprecation warning. |
| Full PostgreSQL/Redis pytest (`... .venv311/bin/pytest -rs`) | 425 passed, 4 MinIO-dependent skips, 4 pre-existing failures: one stale default-preferences assertion and three tests unpacking `db_client` as a tuple. These match the failures recorded under T40. |
| `cd frontend && npm run typecheck` / `npm run lint` / `npm run build` | Passed. |
| `cd frontend && npm test` | Passed; 21 tests. Initial sandbox run hit `EPERM` creating tsx IPC; retry with runtime access passed. |

## Next task
**T43 — Security review.**

## T40 — files created or modified
- Created: `.env.example`, `.gitignore`, `backend/app/core/errors_tracking.py`, `backend/tests/observability/test_error_tracking.py`, `frontend/instrumentation.ts`, `frontend/sentry.{client,server,edge}.config.ts`, `frontend/src/app/global-error.tsx`, `frontend/src/lib/observability/sentry.ts`.
- Modified: `backend/app/core/{config.py}`, `backend/app/api/error_handlers.py`, `backend/app/main.py`, `backend/app/worker/celery_app.py`, `backend/requirements.txt`, `frontend/{package.json,package-lock.json,next.config.ts}`, and `context/{11-observability,12-library-and-dependency-notes,13-build-plan,14-progress-tracker}.md`.

## T40 — commands executed and results
| Command | Result |
|---|---|
| Environment check (PostgreSQL on `localhost:5433`, Redis on `localhost:6379`, `backend/.venv311/bin/python --version`) | Passed: PostgreSQL 16.6, Redis 7.2.4 (`PING=True`), Python 3.11.18. |
| `cd backend && .venv311/bin/ruff format --check .` | Passed; 178 files formatted. |
| `cd backend && .venv311/bin/ruff check .` | Passed. |
| `cd backend && .venv311/bin/mypy app` | Passed; 113 source files (`strict`). |
| `cd backend && TEST_DATABASE_URL=postgresql+psycopg://sonara:local-test-placeholder@localhost:5433/sonara_test REQUIRE_DB=1 REQUIRE_REDIS=1 .venv311/bin/pytest tests/observability/test_error_tracking.py -rs` | Passed; 8 passed, 1 third-party Starlette deprecation warning. |
| `cd frontend && npm run typecheck && npm run lint && npm run build` | Passed: TypeScript, ESLint, and Next.js production build. |
| `cd backend && TEST_DATABASE_URL=postgresql+psycopg://sonara:local-test-placeholder@localhost:5433/sonara_test REQUIRE_DB=1 REQUIRE_REDIS=1 .venv311/bin/pytest -rs` | `419 passed, 4 skipped, 4 failed`; skips are MinIO-dependent. Four failures are pre-existing: one stale preferences expectation and three tests unpacking `db_client` as `(client, db)` although it yields `TestClient`. |

## T38 — files created or modified
- Created: `backend/app/core/middleware.py`, `backend/tests/core/__init__.py`, `backend/tests/core/test_logging_and_errors.py`.
- Modified: `backend/app/core/{logging,errors}.py`, `backend/app/api/error_handlers.py`, `backend/app/main.py`, `backend/app/modules/auth/deps.py`, `backend/app/modules/uploads/queue.py`, `backend/app/worker/celery_app.py`, `backend/tests/auth/test_auth_api.py`, `context/{06-api-contract,11-observability,13-build-plan,14-progress-tracker}.md`.

## T38 — commands executed and results
| Command | Result |
|---|---|
| Environment check (`localhost:5433` PG 16, `localhost:6379` Redis, `.venv311` Python 3.11.18) | Passed (`PostgreSQL 16.6`, `redis ping: True`, Python `3.11.18`). |
| `cd backend && .venv311/bin/ruff format --check .` | Passed; 170 files already formatted. |
| `cd backend && .venv311/bin/ruff check .` | Passed. |
| `cd backend && .venv311/bin/mypy app` | Passed; 108 source files (`strict`). |
| `cd backend && TEST_DATABASE_URL=postgresql+psycopg://sonara:local-test-placeholder@localhost:5433/sonara_test REQUIRE_DB=1 REQUIRE_REDIS=1 .venv311/bin/pytest tests/core/test_logging_and_errors.py -rs` | Passed; 10 passed, 1 third-party Starlette deprecation warning. |
| `cd backend && TEST_DATABASE_URL=postgresql+psycopg://sonara:local-test-placeholder@localhost:5433/sonara_test REQUIRE_DB=1 REQUIRE_REDIS=1 .venv311/bin/pytest -rs` | `405 passed, 4 skipped, 4 failed` (`4 skipped` are `@pytest.mark.storage` MinIO tests; the 4 failures are pre-existing from T28–T30: `tests/auth/test_tokens.py:84`, `tests/playlists/test_followed_artists.py:43`, `tests/playlists/test_liked_songs.py:43`, and `tests/users/test_profile_and_preferences.py:72`). |
| T05 | 2026-12-11 | 15-minute HS256 JWTs, rotating 30-day hashed refresh-token families with reuse revocation, logout, `/users/me`, RBAC dependencies, startup signing-secret validation, contract/dependency docs; 119 backend tests pass. |
| T04 | 2026-12-11 | argon2id hashing, register/login endpoints, users repository/service, domain errors and envelope handler, common-password deny-list; 48 new tests verified with mutation checks; ADR-020. |
| T03 | 2026-12-11 | Models and migration `0001` for users, refresh_tokens, artists, albums, songs, song_artists with constraints, partial/expression indexes and FK rules; 36 new constraint tests; ADR-019. |
| T02 | 2026-12-11 | PostgreSQL test harness (isolated `_test` database, Alembic-migrated, transactional sessions), skip/`REQUIRE_DB` policy, migration round-trip and drift tests, `make test-db` and `make db-reset`. |
| T01 | 2026-12-09 | Monorepo scaffold, 15 context documents, AGENTS/CLAUDE/GEMINI, FastAPI skeleton with health/ready, Celery config, Alembic config, Next.js shell with tokens and placeholder pages, Docker Compose infra, Makefile, capacity model script. |

## T18 — files created or modified
- Created: `backend/app/modules/streaming/{signer,schemas,service,router}.py`, `infra/edge/{edge_proxy.py,Dockerfile,README.md}`, `backend/tests/streaming/{__init__,test_streaming_signer_and_api}.py`.
- Modified: `backend/app/core/config.py` (`stream_signing_secret`, `cdn_base_url`, `stream_url_ttl_seconds`, `streaming_{free,premium}_max_quality_kbps`, prod secret check), `backend/app/api/{deps,router}.py` (`get_stream_signer`, `StreamSignerDep`, `streaming_router`), `backend/app/modules/catalogue/service.py` (`get_active_song_or_raise`), `backend/app/modules/uploads/{schemas,service}.py` (`PlayableAssetInfo`, `get_playable_asset`), `docker-compose.yml`, `Makefile`, `backend/tests/{test_config_and_worker,auth/test_tokens}.py`, `context/{06-api-contract,07-audio-upload-and-streaming,13-build-plan,14-progress-tracker,15-architecture-decisions}.md`.

## T18 — commands executed and results
| Command | Result |
|---|---|
| Environment check (`localhost:5433` PG 16, `localhost:6379` Redis, `.venv311` Python 3.11.18, `ffmpeg`/`ffprobe` n9.1) | Passed (`pg: (True, 'ok')`, `redis: True`, `celery: 5.4.0`, `/usr/bin/ffmpeg`, `/usr/bin/ffprobe`). |
| `cd backend && .venv311/bin/ruff format --check . ../infra/edge/edge_proxy.py` | Passed; 134 files already formatted. |
| `cd backend && .venv311/bin/ruff check . ../infra/edge/edge_proxy.py` | Passed. |
| `cd backend && .venv311/bin/mypy app ../infra/edge/edge_proxy.py` | Passed; 85 source files (`strict`). |
| `docker compose config --quiet` (with placeholder env values) | Passed (`compose config OK`). |
| `cd backend && TEST_DATABASE_URL=postgresql+psycopg://sonara:local-test-placeholder@localhost:5433/sonara_test REQUIRE_DB=1 REQUIRE_REDIS=1 .venv311/bin/pytest tests/streaming/test_streaming_signer_and_api.py tests/auth/test_tokens.py -rs` | Passed; 13 passed, 1 skipped (`storage`-marked MinIO test skipped), 1 third-party Starlette deprecation warning. |
| `cd backend && TEST_DATABASE_URL=postgresql+psycopg://sonara:local-test-placeholder@localhost:5433/sonara_test REQUIRE_DB=1 REQUIRE_REDIS=1 .venv311/bin/pytest -rs` | Passed; `362 passed, 4 skipped` (`storage`-marked MinIO tests skipped because MinIO is not running locally), 1 third-party Starlette deprecation warning. |

Runtime/environment notes: checks ran in `backend/.venv311` (Python 3.11.18) with `ffmpeg`/`ffprobe` n9.1 against PostgreSQL 16.6 (`localhost:5433`) and Redis (`localhost:6379`). Loopback edge-proxy integration tests used `httpx.Client(trust_env=False)` against an in-process SigV4-checking origin server + `infra/edge/edge_proxy.py`; the live MinIO edge test skipped explicitly because MinIO is not running on `localhost:9000`.

## T17 — files created or modified
- Created: `backend/alembic/versions/0003_song_variants.py`, `backend/app/modules/uploads/{manifest,publish,cleanup}.py`, `backend/tests/uploads/test_manifest_publish_cleanup.py`.
- Modified: `backend/app/db/enums.py` (`SongVariantCodec`, `SongVariantContainer`, `SongVariantStatus`), `backend/app/core/config.py` (`abandoned_upload_ttl_hours`), `backend/app/platform/storage/{base,s3,memory}.py` (`delete`), `backend/app/modules/uploads/{models,repository,state,transcode,schemas,service,router,processing}.py`, `backend/app/modules/catalogue/{repository,service}.py`, `backend/app/worker/{queues,celery_app,tasks}.py`, `backend/tests/support/factories.py`, `backend/tests/platform/test_storage_adapters.py`, `backend/tests/uploads/{test_probe_and_processing,test_upload_state}.py`, `docs/workers.md`, `context/{06-api-contract,13-build-plan,14-progress-tracker}.md`.

## T17 — commands executed and results
| Command | Result |
|---|---|
| Environment check (`localhost:5433` PG 16, `localhost:6379` Redis, `.venv311` Python 3.11.18, `ffmpeg`/`ffprobe` n9.1) | Passed (`pg: (True, 'ok')`, `redis: True`, `celery: 5.4.0`, `/usr/bin/ffmpeg`, `/usr/bin/ffprobe`). |
| `cd backend && .venv311/bin/ruff format --check .` | Passed; 127 files already formatted. |
| `cd backend && .venv311/bin/ruff check .` | Passed. |
| `cd backend && .venv311/bin/mypy app` | Passed; 80 source files (`strict`). |
| `cd backend && TEST_DATABASE_URL=postgresql+psycopg://sonara:local-test-placeholder@localhost:5433/sonara_test REQUIRE_DB=1 REQUIRE_REDIS=1 .venv311/bin/pytest tests/db/test_migrations.py tests/uploads/test_manifest_publish_cleanup.py -rs` | Passed; 18 passed, 1 skipped (`storage`-marked MinIO test skipped), 1 third-party Starlette deprecation warning. |
| `cd backend && TEST_DATABASE_URL=postgresql+psycopg://sonara:local-test-placeholder@localhost:5433/sonara_test REQUIRE_DB=1 REQUIRE_REDIS=1 .venv311/bin/pytest -rs` | Passed; `357 passed, 3 skipped` (`storage`-marked MinIO tests skipped because MinIO is not running locally), 1 third-party Starlette deprecation warning. |

Runtime/environment notes: checks ran in `backend/.venv311` (Python 3.11.18) with `ffmpeg`/`ffprobe` n9.1 against PostgreSQL 16.6 (`localhost:5433`) and Redis (`localhost:6379`). All 3 `@pytest.mark.storage` tests (`test_storage_minio.py`, `test_upload_init_api.py`, and `test_minio_db_redis_full_pipeline_upload_to_ready` in `test_manifest_publish_cleanup.py`) skipped explicitly because MinIO is unreachable on `localhost:9000`.

## T16 — files created or modified
- Created: `backend/app/modules/uploads/{ladder,transcode}.py`, `backend/tests/uploads/test_transcode_and_ladder.py`.
- Modified: `backend/app/core/config.py` (`transcode_aac_bitrates_kbps`, `transcode_timeout_seconds`), `context/{13-build-plan,14-progress-tracker}.md`.

## T16 — commands executed and results
| Command | Result |
|---|---|
| Environment check (`localhost:5433` PG 16, `localhost:6379` Redis, `.venv311` Python 3.11.18, `ffmpeg`/`ffprobe` n9.1) | Passed (`5433: (True, 'ok')`, `redis: True`, `/usr/bin/ffmpeg`, `/usr/bin/ffprobe`). |
| `cd backend && .venv311/bin/ruff format --check .` | Passed; 123 files already formatted. |
| `cd backend && .venv311/bin/ruff check .` | Passed. |
| `cd backend && .venv311/bin/mypy app` | Passed; 77 source files (`strict`). |
| `cd backend && .venv311/bin/pytest tests/uploads/test_transcode_and_ladder.py` | Passed; 8 unit & real-FFmpeg tests (64k/128k/320k lossless + 64k/128k lossy capping). |
| `cd backend && TEST_DATABASE_URL=postgresql+psycopg://sonara:local-test-placeholder@localhost:5433/sonara_test REQUIRE_DB=1 REQUIRE_REDIS=1 .venv311/bin/pytest -rs` | `343 passed, 2 skipped` (`storage`-marked MinIO tests skipped), 1 third-party Starlette deprecation warning. |

Runtime/environment notes: checks ran in `backend/.venv311` (Python 3.11.18) with `ffmpeg`/`ffprobe` n9.1 against PostgreSQL 16.6 (`localhost:5433`) and Redis (`localhost:6379`). T17 will wire `transcode_hls_aac` into `process_uploaded_asset` alongside master playlist generation, media-bucket upload, and `song_variants` persistence.

## T15 — files created or modified
- Created: `backend/app/modules/uploads/{probe,processing}.py`, `backend/tests/uploads/test_probe_and_processing.py`.
- Modified: `backend/app/modules/catalogue/service.py` (`get_song_for_processing`, `set_duration_ms`), `backend/app/worker/tasks.py` (wired `process_upload` to `process_uploaded_asset`), `backend/tests/worker/test_celery_foundation.py`, `context/{13-build-plan,14-progress-tracker}.md`.

## T15 — commands executed and results
| Command | Result |
|---|---|
| Environment check (`localhost:5433` PG 16, `localhost:6379` Redis, `.venv311` Python 3.11.18, `ffmpeg`/`ffprobe` n9.1) | Passed (`5433: (True, 'ok')`, `redis: True`, `/usr/bin/ffmpeg`, `/usr/bin/ffprobe`). |
| `cd backend && .venv311/bin/ruff format --check .` | Passed; 120 files already formatted. |
| `cd backend && .venv311/bin/ruff check .` | Passed. |
| `cd backend && .venv311/bin/mypy app` | Passed; 75 source files (`strict`). |
| `cd backend && .venv311/bin/pytest tests/uploads/test_probe_and_processing.py -m "not db"` | Passed; 11 unit & real-FFmpeg/ffprobe tests (4 DB tests deselected). |
| `cd backend && TEST_DATABASE_URL=postgresql+psycopg://sonara:local-test-placeholder@localhost:5433/sonara_test REQUIRE_DB=1 REQUIRE_REDIS=1 .venv311/bin/pytest -rs` | `335 passed, 2 skipped` (`storage`-marked MinIO tests skipped), 1 third-party Starlette deprecation warning. |

Runtime/environment notes: checks ran in `backend/.venv311` (Python 3.11.18) with `ffmpeg` / `ffprobe` n9.1 against PostgreSQL 16.6 (`localhost:5433`) and Redis (`localhost:6379`).

## T14 — files created or modified
- Created: `backend/app/worker/queues.py`, `docs/workers.md`, `backend/tests/worker/{__init__,test_celery_foundation}.py`.
- Modified: `backend/app/core/errors.py` (`QueueError` 503), `backend/app/worker/{celery_app,tasks}.py`, `backend/app/modules/uploads/queue.py` (`CeleryProcessingQueue`), `backend/app/api/{deps,health}.py`, `backend/alembic/env.py` (`disable_existing_loggers=False`), `backend/requirements.txt` (`redis==6.1.0`), `backend/pyproject.toml` (`redis` marker, `kombu.*` mypy override), `Makefile` (`-Q default,transcode`), `context/{12-library-and-dependency-notes,13-build-plan,14-progress-tracker}.md`.

## T14 — commands executed and results
| Command | Result |
|---|---|
| PostgreSQL 16 (5433) + Redis (6379) + Celery 5.4.0 check in `.venv311` | Passed (`5433: (True, 'ok')`, `redis: True`, `5.4.0 (opalescent)`). |
| `cd backend && .venv311/bin/ruff format --check .` | Passed; 117 files already formatted. |
| `cd backend && .venv311/bin/ruff check .` | Passed. |
| `cd backend && .venv311/bin/mypy app` | Passed; 73 source files (`strict`). |
| `cd backend && TEST_DATABASE_URL=postgresql+psycopg://sonara:local-test-placeholder@localhost:5433/sonara_test REQUIRE_DB=1 REQUIRE_REDIS=1 .venv311/bin/pytest -rs` | `320 passed, 2 skipped` (`storage`-marked MinIO tests skipped), 1 third-party Starlette deprecation warning. |
| Live Celery worker subprocess (`-Q default,transcode`) consuming `system.ping` and `uploads.process_upload` via Redis | Passed (`worker ping: pong`, `worker process_upload: {'asset_id': ..., 'status': 'stub_ok'}`). |

Runtime/environment notes: bumped `redis==5.2.1` → `redis==6.1.0` because `kombu 5.7.0` (installed with `celery==5.4.0`) requires `redis>=6.1.0`; also removed the now-unused `type: ignore` in `app/api/health.py` and passed `disable_existing_loggers=False` in `alembic/env.py` so migrations do not silence module loggers.

## T13 — files created or modified
- Created: `backend/app/modules/uploads/{state,queue}.py`, `backend/tests/uploads/{test_upload_state,test_upload_complete_api}.py`.
- Modified: `backend/app/api/deps.py` (`get_processing_queue`, `ProcessingQueueDep`), `backend/app/modules/catalogue/service.py` (`set_upload_status`), `backend/app/modules/uploads/{schemas,repository,service,router}.py`, `context/{06-api-contract,07-audio-upload-and-streaming,13-build-plan,14-progress-tracker}.md`.

## T13 — commands executed and results
| Command | Result |
|---|---|
| PostgreSQL 16 reachability check at `localhost:5433` using `.venv311` | Passed; `(True, 'ok')` on Python 3.11.18. |
| `cd backend && .venv311/bin/ruff format --check .` | Passed; 114 files already formatted. |
| `cd backend && .venv311/bin/ruff check .` | Passed. |
| `cd backend && .venv311/bin/mypy app` | Passed; 72 source files (`strict`). |
| `cd backend && .venv311/bin/pytest tests/uploads/test_upload_state.py` | Passed; 4 unit tests. |
| `cd backend && TEST_DATABASE_URL=postgresql+psycopg://sonara:local-test-placeholder@localhost:5433/sonara_test REQUIRE_DB=1 .venv311/bin/pytest tests/uploads/test_upload_complete_api.py` | Passed; 6 PostgreSQL-backed API tests. |
| `cd backend && TEST_DATABASE_URL=postgresql+psycopg://sonara:local-test-placeholder@localhost:5433/sonara_test REQUIRE_DB=1 .venv311/bin/pytest -rs` | `312 passed, 2 skipped` (`storage`-marked MinIO tests skipped), 1 third-party Starlette deprecation warning. |

Runtime/environment notes: checks ran in `backend/.venv311` (Python 3.11.18) against PostgreSQL 16.6 (`sonara-postgres-1` on `localhost:5433`). `ProcessingQueue` defaults to `InMemoryProcessingQueue` until T14 wires the Celery implementation.

## T12 — files created or modified
- Created: `backend/app/modules/uploads/{models,schemas,repository,service,router}.py`, `backend/alembic/versions/0002_song_assets.py`, `backend/tests/uploads/{__init__,test_upload_init_schemas,test_upload_init_api}.py`.
- Modified: `backend/app/db/{enums,registry}.py`, `backend/app/core/config.py`, `backend/app/modules/catalogue/{models,service}.py`, `backend/app/api/router.py`, `backend/tests/support/factories.py`, `context/{06-api-contract,13-build-plan,14-progress-tracker}.md`, `docs/storage.md`.

## T12 — commands executed and results
| Command | Result |
|---|---|
| PostgreSQL 16 reachability check at `localhost:5433` using `.venv311` | Passed; `(True, 'ok')` on Python 3.11.18. |
| `cd backend && .venv311/bin/ruff format --check .` | Passed; 110 files already formatted. |
| `cd backend && .venv311/bin/ruff check .` | Passed. |
| `cd backend && .venv311/bin/mypy app` | Passed; 70 source files (`strict`). |
| `cd backend && TEST_DATABASE_URL=postgresql+psycopg://sonara:local-test-placeholder@localhost:5433/sonara_test REQUIRE_DB=1 .venv311/bin/pytest tests/db/test_migrations.py` | Passed; 4 migration round-trip & `alembic check` tests (with `use_alter=True` on `Song.active_asset_id` avoiding `SAWarning`). |
| `cd backend && .venv311/bin/pytest tests/uploads/test_upload_init_schemas.py` | Passed; 26 unit tests. |
| `cd backend && TEST_DATABASE_URL=postgresql+psycopg://sonara:local-test-placeholder@localhost:5433/sonara_test REQUIRE_DB=1 .venv311/bin/pytest tests/uploads/test_upload_init_api.py -rs` | `6 passed, 1 skipped` (`test_upload_init_round_trips_against_minio` skipped because MinIO is unavailable). |
| `cd backend && TEST_DATABASE_URL=postgresql+psycopg://sonara:local-test-placeholder@localhost:5433/sonara_test REQUIRE_DB=1 .venv311/bin/pytest -rs` | `302 passed, 2 skipped` (`storage`-marked MinIO tests skipped), 1 third-party Starlette deprecation warning. |

Follow-up & runtime notes:
- Multipart upload follow-up: S3/MinIO single-PUT supports up to 5 GiB while `UPLOAD_MAX_SIZE_BYTES` is 200 MiB (`209,715,200` bytes), so all uploads currently use a single presigned `PUT`; implement multipart upload only if the max upload limit expands beyond single-PUT limits (e.g. uncompressed studio stems).
- Checks ran in `backend/.venv311` (Python 3.11.18) against PostgreSQL 16.6 (`sonara-postgres-1` on `localhost:5433`). Live MinIO upload round-trip remains unverified until an S3/MinIO server is running.

## T11 — files created or modified
- Created: `backend/app/platform/storage/{keys,memory,s3}.py`, `docs/storage.md`, `backend/tests/platform/{__init__,test_storage_keys,test_storage_adapters,test_storage_minio}.py`.
- Modified: `backend/app/platform/storage/__init__.py`, `backend/app/core/errors.py` (`StorageError`), `backend/app/api/deps.py` (`get_object_storage`, `ObjectStorageDep`), `backend/requirements.txt` (`boto3==1.44.23`), `backend/pyproject.toml` (`storage` marker, `.venv311` ruff exclude), `infra/minio-init.sh` (`mc anonymous set none`), `context/{12-library-and-dependency-notes,13-build-plan,14-progress-tracker}.md`.

## T11 — commands executed and results
| Command | Result |
|---|---|
| `sh -n infra/minio-init.sh` | Passed. |
| `cd backend && .venv311/bin/ruff format --check .` | Passed; 102 files already formatted. |
| `cd backend && .venv311/bin/ruff check .` | Passed. |
| `cd backend && .venv311/bin/mypy app` | Passed; 65 source files (`strict`). |
| `cd backend && .venv311/bin/pytest tests/platform/test_storage_keys.py tests/platform/test_storage_adapters.py` | Passed; 35 unit tests, 1 third-party Starlette deprecation warning. |
| `cd backend && .venv311/bin/pytest -m storage -rs` (no MinIO running) | Skipped explicitly (`1 skipped, 270 deselected`); `REQUIRE_STORAGE=1` failed with exit code 1 as intended. |
| `docker run ... minio/minio:RELEASE.2024-12-18T13-15-44Z` | Failed (`pull access denied` / repository requires auth on Docker Hub). |
| `cd backend && TEST_DATABASE_URL=postgresql+psycopg://sonara:local-test-placeholder@localhost:5433/sonara_test REQUIRE_DB=1 .venv311/bin/pytest -rs` | Passed; `270 passed, 1 skipped` (`test_storage_minio.py`), 1 third-party Starlette deprecation warning (PostgreSQL 16.6 on `localhost:5433`). |

Runtime/environment notes: checks ran in `backend/.venv311` (Python 3.11.18) with `boto3==1.44.23` installed; PostgreSQL 16.6 ran on `localhost:5433` (`sonara-postgres-1`). Live MinIO round-trip in `tests/platform/test_storage_minio.py` remains unexecuted against a real MinIO server because `minio/minio:RELEASE.2024-12-18T13-15-44Z` could not be pulled from Docker Hub (`pull access denied`).

## T10 — files created or modified
- Created: `backend/tests/catalogue/test_artist_dashboard_api.py`.
- Modified: `backend/app/modules/artists/{repository,service,router}.py` (`AlbumRepository.list_by_artist`, `ArtistService.list_my_albums`, `GET /artists/me/albums` before `GET /artists/{artist_id}`), `backend/app/modules/catalogue/{schemas,repository,service,router}.py` (`ArtistDashboardSongRead`, `CatalogueRepository.list_owned_songs`, `CatalogueService.list_my_songs`, `GET /artists/me/songs` before `GET /artists/{artist_id}/songs`), `context/{06-api-contract,13-build-plan,14-progress-tracker}.md`.

## T10 — commands executed and results
| Command | Result |
|---|---|
| PostgreSQL 16 reachability check at `localhost:5433` using `.venv311` | Passed; `(True, 'ok')` on Python 3.11.18. |
| `cd backend && .venv311/bin/ruff format --check .` | Passed; 95 files already formatted. |
| `cd backend && .venv311/bin/ruff check .` | Passed. |
| `cd backend && .venv311/bin/mypy app` | Passed; 62 source files (`strict`). |
| `cd backend && .venv311/bin/pytest tests/catalogue/test_artist_dashboard_api.py -k precede` | Passed; 1 unit test, 4 deselected, 1 third-party Starlette deprecation warning. |
| `cd backend && TEST_DATABASE_URL=postgresql+psycopg://sonara:local-test-placeholder@localhost:5433/sonara_test REQUIRE_DB=1 .venv311/bin/pytest tests/catalogue/test_artist_dashboard_api.py` | Passed; 5 tests, 1 third-party Starlette deprecation warning. |
| `cd backend && TEST_DATABASE_URL=postgresql+psycopg://sonara:local-test-placeholder@localhost:5433/sonara_test REQUIRE_DB=1 .venv311/bin/pytest` | Passed; 235 tests, 1 third-party Starlette deprecation warning. |

Runtime/environment notes: checks ran in `backend/.venv311` (Python 3.11.18); PostgreSQL 16.6 ran on `localhost:5433` (`sonara-postgres-1`).

## T09 — files created or modified
- Created: `backend/app/common/{__init__,pagination}.py`, `backend/tests/catalogue/{test_pagination,test_public_catalogue_api}.py`.
- Modified: `backend/app/modules/auth/deps.py` (`get_optional_current_user`), `backend/app/modules/artists/{repository,service,schemas,router}.py` (batch `get_by_ids` / `get_public_profiles` / `get_albums_by_ids`; moved `GET /albums/{album_id}` to `catalogue` to preserve one-way `catalogue → artists`), `backend/app/modules/catalogue/{schemas,repository,service,router}.py`, `backend/app/api/router.py`, `context/{06-api-contract,13-build-plan,14-progress-tracker}.md`.

## T09 — commands executed and results
| Command | Result |
|---|---|
| PostgreSQL 16 reachability check at `localhost:5433` using `.venv311` | Passed; `(True, 'ok')` on Python 3.11.18. |
| `cd backend && .venv311/bin/ruff format --check .` | Passed; 94 files already formatted. |
| `cd backend && .venv311/bin/ruff check .` | Passed. |
| `cd backend && .venv311/bin/mypy app` | Passed; 62 source files (`strict`). |
| `cd backend && .venv311/bin/pytest tests/catalogue/test_pagination.py` | Passed; 12 unit tests, 1 third-party Starlette deprecation warning. |
| `cd backend && TEST_DATABASE_URL=postgresql+psycopg://sonara:local-test-placeholder@localhost:5433/sonara_test REQUIRE_DB=1 .venv311/bin/pytest tests/catalogue` | Passed; 48 tests, 1 third-party Starlette deprecation warning. |
| `cd backend && TEST_DATABASE_URL=postgresql+psycopg://sonara:local-test-placeholder@localhost:5433/sonara_test REQUIRE_DB=1 .venv311/bin/pytest` | Passed; 230 tests, 1 third-party Starlette deprecation warning. |

Runtime/environment notes: checks ran in `backend/.venv311` (Python 3.11.18); PostgreSQL 16.6 ran on `localhost:5433` (`sonara-postgres-1`). `liked` defaults to `false` until T28 and `cover_url` remains `null` until T11+ image serving.

## T07 — files created or modified
- Created: `backend/tests/artists/test_album_schemas.py`, `backend/tests/artists/test_albums_api.py`.
- Modified: `backend/app/api/router.py`, `backend/app/modules/artists/{repository,router,schemas,service}.py`, `context/06-api-contract.md`, `context/13-build-plan.md`, `context/14-progress-tracker.md`.
- No model or migration change was needed: T03 already defines the PostgreSQL unique constraint on `(artist_id, title, release_date)` with `NULLS NOT DISTINCT`.
- `GET /albums/{album_id}` returns public metadata and a temporary empty song list; T09 will supply ordered READY songs. Public cover URLs remain null until image serving is implemented.

## T07 — commands executed and results
| Command | Result |
|---|---|
| `cd backend && .venv311/bin/ruff format --check .` | Passed; 82 files already formatted. |
| `cd backend && .venv311/bin/ruff check .` | Passed. |
| `cd backend && .venv311/bin/mypy app` | Passed; 56 source files. |
| `cd backend && TEST_DATABASE_URL=postgresql+psycopg://sonara:local-test-placeholder@localhost:5433/sonara_test REQUIRE_DB=1 .venv311/bin/pytest tests/artists/test_albums_api.py` | Passed; all 8 PostgreSQL-backed album API tests. |
| `cd backend && TEST_DATABASE_URL=postgresql+psycopg://sonara:local-test-placeholder@localhost:5433/sonara_test REQUIRE_DB=1 .venv311/bin/pytest` | Passed; 182 tests, 1 third-party Starlette deprecation warning. |
| PostgreSQL version query at `localhost:5433` using `.venv311` | Passed; PostgreSQL 16.6 (Alpine). |

Runtime note: commands ran in `backend/.venv311` (Python 3.11.18); the project environment still lacks Python 3.12. PostgreSQL was reachable during DB tests and the test harness removed its temporary `sonara_test` database after the run.

## T08 — files created or modified
- Created: `backend/app/modules/catalogue/{schemas,repository,service,router}.py`, `backend/tests/catalogue/{__init__,test_song_schemas,test_song_service,test_songs_api}.py`.
- Modified: `backend/app/api/router.py`, `context/06-api-contract.md`, `context/13-build-plan.md`, `context/14-progress-tracker.md`.
- No model or migration change was needed: T03 already created the song metadata columns, credit table, positive track/disc checks, and partial unique album/disc/track index.
- `GET /songs/{song_id}` and artist song listing remain scheduled for T09 and T10; T08 service retrieval hides deleted songs and is covered directly.

## T08 — commands executed and results
| Command | Result |
|---|---|
| PostgreSQL version query at `localhost:5433` using `.venv311` | Passed; PostgreSQL 16.6 (Alpine). |
| `cd backend && .venv311/bin/ruff format --check .` | Passed; 90 files already formatted. |
| `cd backend && .venv311/bin/ruff check .` | Passed. |
| `cd backend && .venv311/bin/mypy app` | Passed; 60 source files. |
| `cd backend && .venv311/bin/pytest tests/catalogue/test_song_schemas.py` | Passed; 11 unit tests. |
| `cd backend && TEST_DATABASE_URL=postgresql+psycopg://sonara:local-test-placeholder@localhost:5433/sonara_test REQUIRE_DB=1 .venv311/bin/pytest tests/catalogue` | Passed; 24 tests. |
| `cd backend && TEST_DATABASE_URL=postgresql+psycopg://sonara:local-test-placeholder@localhost:5433/sonara_test REQUIRE_DB=1 .venv311/bin/pytest` | Passed; 206 tests, 1 third-party Starlette deprecation warning. |

Runtime note: checks ran in `backend/.venv311` (Python 3.11.18); the project environment still lacks Python 3.12. The PostgreSQL test harness removed its temporary `sonara_test` database after each run.

## T06 — files created or modified
- Created: `backend/app/modules/artists/{schemas,repository,service,router}.py`, `backend/tests/artists/{__init__,test_schemas_and_slugs,test_artists_api}.py`.
- Modified: `backend/app/modules/users/service.py` (`promote_to_artist`), `backend/app/api/router.py` (mounts artists router), `context/{06-api-contract,13-build-plan,14-progress-tracker}.md`.

## T06 — commands executed and results
| Command | Result |
|---|---|
| `cd backend && .venv311/bin/ruff format --check .` | Passed; 80 files formatted. |
| `cd backend && .venv311/bin/ruff check .` | Passed. |
| `cd backend && .venv311/bin/mypy app` | Passed; 56 source files (`strict`). |
| `cd backend && .venv311/bin/pytest tests/artists/test_schemas_and_slugs.py` | Passed; 24 unit tests, 1 third-party starlette warning. |
| `cd backend && TEST_DATABASE_URL=postgresql+psycopg://sonara:local-test-placeholder@localhost:5433/sonara_test REQUIRE_DB=1 .venv311/bin/pytest` | Passed; 164 tests, 1 third-party starlette warning (PostgreSQL 16.6-alpine container `sonara-postgres-1` on port 5433). |

Runtime/environment notes: checks ran with `backend/.venv311` (Python 3.11.18) rather than `backend/.venv` (Python 3.14.10) because pinned dependencies are installed in `.venv311` (as noted in T05). PostgreSQL 16.6 ran in Docker container `sonara-postgres-1` mapped to `localhost:5433` (port 5432 is occupied on the host). `POST /artists/me` promotes `listener` → `artist` (preserving `admin`) without re-issuing JWTs, because `get_current_user` loads the current role from the database on each request; `GET /users/me` continues to return `artist_id: null` until a cross-module read or projection is added without introducing a `users → artists` cycle.

## T04 — files created or modified
- Created: `backend/app/core/errors.py`, `backend/app/api/error_handlers.py`, `backend/app/modules/auth/{security,schemas,service,router,common_passwords}.py`, `backend/app/modules/users/{repository,service}.py`, `backend/tests/auth/{test_security,test_schemas,test_auth_api}.py`, `backend/tests/users/test_user_service.py`.
- Modified: `backend/app/main.py` (exception handlers), `backend/app/api/router.py` (mounts auth), `backend/tests/conftest.py` (`db_client` fixture), `backend/requirements.txt` (+`argon2-cffi==23.1.0`), `context/06`, `09`, `12`, `13`, `14`, `15` (ADR-020).
- T05 completed the interim token response shape; validation errors still use FastAPI's default 422 body until T38.

## T05 — files created or modified
- Created: `backend/app/modules/auth/{tokens,deps}.py`, `backend/app/modules/users/router.py`, `backend/tests/auth/{test_tokens,test_token_encoding}.py`.
- Modified: `backend/app/modules/auth/{schemas,service,router}.py`, `backend/app/modules/users/{repository,service}.py`, `backend/app/api/router.py`, `backend/app/core/config.py`, `backend/app/main.py`, `backend/requirements.txt`, `backend/pyproject.toml`, `backend/tests/auth/test_auth_api.py`, `backend/tests/test_config_and_worker.py`, `context/{06-api-contract,12-library-and-dependency-notes,13-build-plan,14-progress-tracker}.md`.

## T05 — commands executed and results
| Command | Result |
|---|---|
| `backend/.venv311/bin/ruff format backend` | Passed; 2 files formatted, 70 unchanged. |
| `backend/.venv311/bin/ruff check backend` | Passed. |
| `cd backend && .venv311/bin/mypy app` | Passed; 52 source files. |
| `TEST_DATABASE_URL=postgresql+psycopg://sonara:local-test-placeholder@localhost:5433/sonara_test REQUIRE_DB=1 .venv311/bin/pytest` | Passed; 119 tests, 1 third-party deprecation warning. PostgreSQL 16.6 ran in Compose on port 5433 because 5432 was occupied. |
| `make backend-install` using system Python 3.14 | Could not resolve pinned `psycopg-binary==3.2.3` for Python 3.14. Dependencies were installed successfully in `backend/.venv311` using system Python 3.11. |

Known limitation: checks ran on Python 3.11 because Python 3.12 is not installed in this environment; the project declares Python `>=3.12`. The full backend check commands passed individually in `.venv311`.

## T04 — commands executed and results
Same environment as T02/T03 (apt-installed PostgreSQL 16.16).
| Command | Result |
|---|---|
| `make check` | **Passed**: ruff, format, mypy strict (49 files), pytest **109 passed**; frontend lint and typecheck clean. |
| `make test-db` (`REQUIRE_DB=1`) | **Passed**: 69 DB tests. |
| Mutation check: 6 deliberate bugs injected one at a time (register as admin, case-sensitive lookup, skip dummy hash, allow extra fields, ignore `is_active`, unmapped `IntegrityError`) | First run: 5 killed, **1 survived** (case-sensitive lookup, because the schema already lowercases). Added `tests/users/test_user_service.py`, then also checked "create_user keeps case". **All now killed**; code restored and suite green. |
| Real HTTP smoke against the dev database via uvicorn + curl | register 201; duplicate (case variant) 409 `email_taken`; login 200; wrong password 401 `invalid_credentials`; common password 422. Stored hash starts `$argon2id$v=19$m=65536,t=3,p=4`; `last_login_at` set. Smoke row deleted afterwards. |
Not verified: behaviour under concurrent registrations on a real multi-connection race (the unique-violation path is covered by a simulated race only); hashing cost under load (T45).

## T03 — files created or modified
- Created: `backend/app/db/{enums,types,mixins,registry}.py`, `backend/app/modules/{users,auth,artists,catalogue}/models.py`, `backend/alembic/versions/0001_core_schema.py`, `backend/tests/db/test_core_schema.py`, `backend/tests/support/factories.py`.
- Modified: `backend/alembic/env.py` (imports the registry), `backend/tests/db/test_migrations.py` (asserts a downgrade leaves no tables and the upgrade creates them), `context/05`, `context/13`, `context/14`, `context/15` (ADR-019), `README.md`.
- Migration was generated with `alembic revision --autogenerate`, then reviewed by hand (constraint names, partial/expression indexes, `NULLS NOT DISTINCT`, FK actions, downgrade order).
- Deferred from `05` to later migrations because they need tables that do not exist yet: `songs.active_asset_id` (T12), `songs.search_vector` and trigram indexes (T23).

## T03 — commands executed and results
Same environment as T02 (apt-installed PostgreSQL 16.16, not the compose container).
| Command | Result |
|---|---|
| `make backend-check` | **Passed**: ruff, format, mypy strict (40 files), pytest **56 passed**. |
| `make test-db` (`REQUIRE_DB=1`) | **Passed**: 42 DB tests. |
| Isolation check: constraint-dropping test run immediately before the check it bypasses | Both passed, so transactional DDL rolled back cleanly. |
| `make migrate` on the dev database | `Running upgrade -> 0001`. |
| `alembic check` on the dev database | "No new upgrade operations detected." |
| `make db-reset` (downgrade base, upgrade head) | Both directions ran; `alembic current` = `0001 (head)`. |
| `psql \d song_artists` | Primary key, FKs (CASCADE/RESTRICT), CHECKs and the partial unique index present as designed. |
Not verified: behaviour at scale (no data volume or `EXPLAIN` tests yet; index usefulness is assessed in T23/T45), and migrations against the compose PostgreSQL image.

## T02 — files created or modified
- Created: `backend/tests/support/{__init__,database}.py`, `backend/tests/db/{__init__,test_migrations,test_session_fixture}.py`, `backend/tests/test_database_support.py`.
- Modified: `backend/tests/conftest.py` (db fixtures, auto-marker), `backend/alembic/env.py` (respects a programmatically set URL), `backend/pyproject.toml` (`db` marker, `--strict-markers`), `Makefile` (`test-db`, `db-reset`), `docs/local-development.md`, `context/13`, `context/14`, `context/15` (ADR-018).

## T02 — commands executed and results
Environment note: Docker is unavailable, so PostgreSQL 16.16 was installed with apt in the sandbox and started with the same role, password and database name as `.env.example`. This is the same major version as the compose image but **not** the compose service itself.
| Command | Result |
|---|---|
| `make backend-check` (PG up) | **Passed**: ruff, ruff format, mypy strict (32 files), pytest 20 passed. |
| `make test-db` (`REQUIRE_DB=1 pytest -m db`) | **Passed**: 6 DB tests. |
| `make db-reset` on the dev database | Exit 0 (no revisions yet, so effectively a no-op). |
| `alembic check` CLI on the dev database | "No new upgrade operations detected." |
| Leftover `*_test` databases after the run | None (dropped by the fixture). |
| PostgreSQL stopped, `pytest` | 14 passed, **6 skipped** with the message "PostgreSQL not reachable at localhost:5432 … start it with `make up`". |
| PostgreSQL stopped, `REQUIRE_DB=1 pytest -m db` | **Failed with exit code 1**, as intended. |

## T01 — files created
- Root: `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `README.md`, `.env.example`, `.gitignore`, `docker-compose.yml`, `Makefile`.
- `context/01…15-*.md`, `docs/*.md`, `.claude/commands/*.md`, `scripts/capacity_model.py`, `infra/minio-init.sh`.
- `backend/`: `pyproject.toml`, `requirements*.txt`, `Dockerfile`, `alembic.ini`, `alembic/{env.py,script.py.mako,versions/}`, `app/{main.py,core/,db/,api/,platform/,worker/,modules/*}`, `tests/*`.
- `frontend/`: `package.json` (+lockfile), configs (TypeScript, Next, Tailwind, PostCSS, ESLint, Playwright), `src/app/**` (route groups `(app)` and `(auth)`), `src/components/{layout,ui}`, `src/lib`, `e2e/shell.spec.ts`.

## Commands executed in T01 and results
| Command | Result |
|---|---|
| `python scripts/capacity_model.py` | Ran; figures copied into `03`. |
| `backend: pip install -r requirements-dev.txt` | Installed; all pinned versions resolved together. |
| `backend: ruff check .` / `ruff format` | **Passed.** |
| `backend: mypy app` (strict) | **Passed** (32 files). |
| `backend: pytest` | **Passed**: 6 tests. |
| `uvicorn app.main:app` + `curl /health`, `/ready`, `/openapi.json` | `/health` 200; `/ready` 503 with `database: fail, redis: fail` because no services were running (expected); OpenAPI 200. |
| `alembic heads`, `alembic upgrade head --sql` | Config loads and selects the PostgreSQL dialect. With zero revisions, offline output is `DROP TABLE alembic_version` (Alembic's behaviour for an empty history); nothing was applied to a database. |
| Celery app import + task discovery | `system.ping` registers when default modules are imported. No broker was available, so the worker itself was **not** started. |
| `frontend: npm install` | Installed; lockfile created. |
| `frontend: npm run typecheck` | **Passed.** |
| `frontend: npm run lint` (`next lint --max-warnings=0`) | **Passed.** |
| `frontend: npm run build` | **Passed**: 8 routes. |
| `next start` + `curl` of `/`, `/search`, `/playlists`, `/playlists/abc`, `/artists/xyz`, `/login`, `/register` | All 200. Shell pages contain nav and "Nothing playing"; auth pages contain neither (separate layout). |
| `docker-compose.yml` parsed with PyYAML; `sh -n infra/minio-init.sh` | Parses; healthchecks present for postgres/redis/minio. This is a **static check only**. |

## NOT executed / unverified
- `docker compose config`, `docker compose up`, container health checks, and pulling the pinned image tags: **Docker is not available in the T01 environment.** The MinIO and mc tags in `docker-compose.yml` are unverified.
- Playwright end-to-end tests: the spec exists and type-checks, but the Chromium download was blocked (`npx playwright install chromium` failed), so `e2e/shell.spec.ts` has **never run**.
- Running Celery worker against Redis. (PostgreSQL connectivity and Alembic against a live database were verified in T02, but on an apt-installed server, not the compose container.)
- Backend Docker image build (`ffmpeg` install) was not built.

## Known issues / decisions to revisit
1. Verify Docker image tags and `make up` on a machine with Docker; fix tags if needed and record in `12-…`.
2. T19 Chromium headless-shell verification is complete; six Playwright tests passed on 2026-12-17.
3. (Resolved in T03: migrations, drift check and downgrade now exercise real tables.)
3b. The sandbox PostgreSQL does not survive between sessions; restart with `pg_ctlcluster 16 main start` (or use `make up` where Docker exists).
4. `psycopg[binary]` is used for convenience; production images may prefer the source build.
5. ESLint 8 / `next lint` is used (stable with Next 15.1); migrate to ESLint 9 flat config later.
6. Frontend has an `npm audit` baseline that has not been reviewed (scheduled for T43).
7. Open product questions listed at the end of `02-requirements.md` (concurrency target, lossless uploads, anonymous playback) can change `03` materially.

## T19 — implementation and verification status
- Implemented in the working tree: `frontend/src/lib/player/{engine,hls}.ts`, `frontend/src/hooks/usePlayer.ts`, `frontend/src/app/(app)/player-test/{page,PlayerTestHarness}.tsx`, `frontend/e2e/player.spec.ts`; added pinned `hls.js==1.7.3`; updated `context/10-ui-design-guidelines.md` and `context/12-library-and-dependency-notes.md`.
- Environment confirmed: PostgreSQL 16.6 healthy at `localhost:5433`, Valkey 9.2.2 responded to Redis `PING` at `localhost:6379`, Python 3.11.18 in `backend/.venv311`, and Chromium headless-shell available.
- Passed: `cd frontend && npx playwright test` (6 passed); frontend lint, typecheck, and production build; backend `ruff format --check .`, `ruff check .`, and `mypy app`; and PostgreSQL/Redis-required pytest (392 passed, 4 MinIO-dependent skips, 1 Starlette deprecation warning).
- Playwright requires local loopback access for its configured Next.js web server; the sandbox-restricted attempt exited early, and the permitted rerun passed.
- Frontend npm install reported 10 dependency audit findings (5 moderate, 4 high, 1 critical), including a warning for the existing pinned Next.js 15.1.3; dependency updates are outside T19 scope.

## T37 — files created or modified
- Created: `frontend/src/lib/api/uploads.ts`, `frontend/src/lib/api/__tests__/uploads.test.ts`, `frontend/src/app/(app)/studio/page.tsx`, `frontend/src/components/studio/ArtistStudio.tsx`, `frontend/e2e/studio.spec.ts`.
- Modified: `frontend/src/lib/api/types.ts`, `frontend/src/lib/api.ts`, `frontend/src/components/layout/{Sidebar,MobileNav}.tsx`, `frontend/package.json`, `frontend/package-lock.json`, `context/{10-ui-design-guidelines,12-library-and-dependency-notes,13-build-plan,14-progress-tracker}.md`.
- No backend or database files changed.

## T37 — commands executed and results
| Command | Result |
|---|---|
| Environment check (`localhost:5433` PostgreSQL, `localhost:6379` Valkey/Redis, `backend/.venv311` Python 3.11.18) | Passed: PostgreSQL reachable, Valkey/Redis reachable, Python 3.11.18 confirmed. |
| `cd frontend && npm run lint` | Passed; no ESLint warnings. |
| `cd frontend && npm run typecheck` | Passed. |
| `cd frontend && npm run build` | Passed; `/studio` generated. |
| `cd frontend && npm test` | Passed; 21 frontend unit tests. |
| `cd frontend && npm run e2e` | Passed; 21 Playwright tests. |
| `cd backend && .venv311/bin/ruff format --check .` | Passed; 167 files already formatted. |
| `cd backend && .venv311/bin/ruff check .` | Passed. |
| `cd backend && .venv311/bin/mypy app` | Passed; 107 source files. |
| Full PostgreSQL/Redis pytest | 395 passed, 4 skipped, 4 failed in pre-existing backend expectations: 3 tests unpack `db_client` as `(client, db)` although the fixture now yields `TestClient`; 1 auth test expects preferences `{}` while the implemented default preferences are returned. No T37 backend files are involved. |

## Next task
**T43 — Security review.**

## T26 — files created or modified
- Created: `backend/alembic/versions/0007_playlists.py`, `backend/app/modules/playlists/{models,schemas,repository,service,router}.py`, `backend/tests/playlists/{__init__,test_playlist_schemas,test_playlists_api}.py`.
- Modified: `backend/app/db/{enums,registry}.py`, `backend/app/api/{router,error_handlers}.py`, `context/{06-api-contract,13-build-plan,14-progress-tracker}.md`.
- No change to `05-database-design.md` was needed; it already specified the playlist tables and constraints implemented in the migration.

## T26 — commands executed and results
| Command | Result |
|---|---|
| Environment check (`backend/.venv311/bin/python --version`; PostgreSQL and Redis-compatible service checks) | Passed: Python 3.11.18; PostgreSQL 16.6 healthy on `localhost:5433`; Valkey 9.2.2 responded to Redis `PING` on `localhost:6379`. Compose Redis could not bind because port 6379 was already occupied by that service. |
| `cd backend && .venv311/bin/ruff format --check .` | Passed; 159 files already formatted. |
| `cd backend && .venv311/bin/ruff check .` | Passed. |
| `cd backend && .venv311/bin/mypy app` | Passed; 102 source files. |
| `TEST_DATABASE_URL=postgresql+psycopg://sonara:local-test-placeholder@localhost:5433/sonara_test REQUIRE_DB=1 REQUIRE_REDIS=1 .venv311/bin/pytest tests/playlists -rs` | Passed; 10 passed, 1 third-party Starlette deprecation warning. |
| `TEST_DATABASE_URL=postgresql+psycopg://sonara:local-test-placeholder@localhost:5433/sonara_test REQUIRE_DB=1 REQUIRE_REDIS=1 .venv311/bin/pytest -rs` | 384 passed, 4 MinIO-dependent skips, 3 failures in pre-existing `tests/catalogue/test_discovery_api.py`: those tests pass unsupported `user_id` arguments to `make_artist`. PostgreSQL migrations and drift checks passed as part of this run. |

Runtime note: PostgreSQL ran from the existing `sonara-postgres-1` container. Redis-compatible Valkey was already serving port 6379. MinIO was unavailable, so storage integration tests skipped explicitly.

## T27 — files created or modified
- Modified: `backend/app/modules/playlists/{schemas,repository,service,router}.py`, `backend/tests/playlists/{test_playlist_schemas,test_playlists_api}.py`, `backend/tests/catalogue/test_discovery_api.py`, and `context/{06-api-contract,13-build-plan,14-progress-tracker}.md`.
- No migration or model change was needed; T26 already defines the deferrable unique position constraint and the playlist/song foreign keys.
- Discovery test fixes replaced obsolete factory keyword arguments, created song credit rows, and used `db_client` so API requests share the transaction-backed test session.

## T27 — commands executed and results
| Command | Result |
|---|---|
| Environment check (`backend/.venv311/bin/python --version`; PostgreSQL, Redis/Valkey checks) | Passed: Python 3.11.18; PostgreSQL 16.6 healthy at `localhost:5433`; Valkey 9.2.2 returned `PONG` at `localhost:6379`. |
| `cd backend && .venv311/bin/ruff format --check .` | Passed; 159 files already formatted. |
| `cd backend && .venv311/bin/ruff check .` | Passed. |
| `cd backend && .venv311/bin/mypy app` | Passed; 102 source files. |
| `TEST_DATABASE_URL=postgresql+psycopg://sonara:local-test-placeholder@localhost:5433/sonara_test REQUIRE_DB=1 REQUIRE_REDIS=1 .venv311/bin/pytest -rs` | Passed; 392 passed, 4 MinIO-dependent tests skipped, 1 third-party Starlette deprecation warning. The discovery tests and playlist tests passed in the full run. |

Runtime note: Redis-compatible Valkey was already bound to port 6379; no additional Redis container was needed. MinIO was not available, accounting for the four explicit storage-test skips.
