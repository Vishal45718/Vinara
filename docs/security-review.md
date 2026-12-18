# Sonara Security Review (T43)

Date: 2026-12-18
Scope: Full-stack review of `backend/`, `frontend/`, `infra/edge/`, and `docker-compose.yml` against `context/08-security.md` and OWASP API Security Top 10.

## 1. Summary of Changes & Controls Verified

- **Key-rotation support (JWT & CDN stream signing):**
  - Added `JWT_PREVIOUS_SECRET_KEYS` and `STREAM_PREVIOUS_SIGNING_SECRETS` (comma-separated or JSON list) in `backend/app/core/config.py`, with production validation enforcing `>= 32` bytes and rejecting placeholders.
  - Updated `decode_access_token` (`backend/app/modules/auth/tokens.py`) and `auth/deps.py` to accept tokens signed by the primary or any active previous key while signing new tokens with `JWT_SECRET_KEY`.
  - Updated `verify_signed_stream_path`, `HmacEdgeStreamSigner` (`backend/app/modules/streaming/signer.py`), and `infra/edge/edge_proxy.py` (`STREAM_PREVIOUS_SIGNING_SECRETS`) to verify HMAC stream tokens against both primary and previous secrets.
- **Security headers & CSP:**
  - Configured `frontend/next.config.ts` `headers()` on `/(.*)` with `Content-Security-Policy` (`default-src 'self'`, `object-src 'none'`, `frame-ancestors 'none'`, `base-uri 'self'`, `form-action 'self'`), `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy: camera=(), microphone=(), geolocation=()`, `X-Frame-Options: DENY`, and `poweredByHeader: false`.
  - Added `X-Content-Type-Options: nosniff` and `Referrer-Policy: no-referrer` on all FastAPI HTTP responses in `backend/app/core/middleware.py`.
- **Production hardening:**
  - `docs_url`, `redoc_url`, and `openapi_url` are disabled when `APP_ENV=production` (`backend/app/main.py`).
  - CORS uses an explicit origin allow-list (`CORS_ORIGINS`), explicit methods/headers, and never uses `*` with `allow_credentials=True`.

## 2. OWASP API Security Top 10 Mapping

| Risk | Control in Sonara | Verification |
|---|---|---|
| API1: Broken Object Level Authorization | Ownership checks in services (`artists`, `catalogue`, `uploads`, `playlists`, `analytics`); private playlists and non-READY songs return `404` to non-owners. | Verified in per-module API tests (`tests/artists/`, `tests/catalogue/`, `tests/playlists/`, `tests/uploads/`). |
| API2: Broken Authentication | `argon2-cffi` (argon2id) password hashing, common-password deny-list, 15-min HS256 JWTs, 256-bit SHA-256-hashed rotating refresh tokens with family revocation on reuse, generic login errors. | Verified in `tests/auth/test_auth_api.py`, `tests/auth/test_tokens.py`, `tests/auth/test_security.py`, `tests/test_security_review.py`. |
| API3: Broken Object Property Level Authorization | Separate Pydantic `Create`/`Update`/`Read` schemas (`extra="forbid"` on strict inputs such as `UserPreferencesPatch` and auth schemas); no ORM objects returned directly. | Verified in `tests/auth/test_schemas.py`, `tests/users/test_profile_and_preferences.py`, `tests/playlists/test_playlist_schemas.py`. |
| API4: Unrestricted Resource Consumption | Redis-backed fixed-window rate limits (`app/core/ratelimit.py`), daily artist upload count/byte quotas, pagination `limit` caps (max 100/50), 200 MiB upload limit, 20 min audio duration cap, FFmpeg/healthcheck timeouts, Celery task time limits. | Verified in `tests/core/test_ratelimit.py`, `tests/uploads/test_probe_and_processing.py`, `tests/test_health.py`. |
| API5: Broken Function Level Authorization | `require_role(...)` dependencies on artist/admin routes (`POST /artists/me`, `/albums`, `/songs/upload-init`, `/artists/me/analytics`); `/metrics` protected by bearer token or internal network check outside local/test. | Verified in `tests/artists/`, `tests/uploads/`, `tests/analytics/`, `tests/observability/test_metrics.py`. |
| API6: Unrestricted Access to Sensitive Business Flows | Fail-closed Redis rate limits on `/auth/*` and `POST /songs/upload-init` quotas; atomic Redis Lua counters. | Verified in `tests/core/test_ratelimit.py`. |
| API7: Server Side Request Forgery (SSRF) | No server-side fetch of user-supplied URLs; clients upload directly to presigned S3 URLs with server-generated keys; edge proxy fetches only validated `media/<uuid>/v<ver>/<codec>/...` keys. | Code scan (`rg`) + `tests/platform/test_storage_keys.py`, `tests/streaming/test_streaming_signer_and_api.py`. |
| API8: Security Misconfiguration | `Settings.validate_security_settings()` fails startup on placeholder/short secrets outside `local`/`test`; OpenAPI/docs disabled in production; security headers on frontend and API; private S3 buckets. | Verified in `tests/test_security_review.py`, `frontend/e2e/security-headers.spec.ts`. |
| API9: Improper Inventory Management | All business routes versioned under `/api/v1`; operational `/health`, `/ready`, `/metrics` unversioned; contract documented in `context/06-api-contract.md`. | Verified against `backend/app/api/router.py` and `context/06-api-contract.md`. |
| API10: Unsafe Consumption of APIs | No untrusted third-party API consumption in request paths; optional Sentry reporting scrubs headers/bodies/tokens/queries. | Verified in `tests/observability/test_error_tracking.py`. |

## 3. Endpoint Authorization Matrix

| Endpoint | Auth / Role Rule | Negative Test Coverage |
|---|---|---|
| `POST /api/v1/auth/register`, `login`, `refresh`, `logout` | Public (IP rate-limited, fail-closed) | `tests/auth/test_auth_api.py`, `tests/auth/test_tokens.py`, `tests/core/test_ratelimit.py` |
| `GET/PATCH /api/v1/users/me` | Authenticated active user | `tests/auth/test_tokens.py`, `tests/users/test_profile_and_preferences.py`, `tests/test_security_review.py` |
| `POST /api/v1/artists/me` | Authenticated active user (promotes to `artist`) | `tests/artists/test_artists_api.py` |
| `GET/PATCH /api/v1/artists/me`, `GET /api/v1/artists/me/albums` | `require_role(ARTIST, ADMIN)` + owner | `tests/artists/test_artists_api.py`, `tests/artists/test_albums_api.py` |
| `GET /api/v1/artists/{artist_id}`, `songs`, `top-songs` | Public (READY-only songs) | `tests/artists/test_artists_api.py`, `tests/catalogue/test_public_catalogue_api.py`, `tests/catalogue/test_discovery_api.py` |
| `POST/PATCH/DELETE /api/v1/albums*` | `require_role(ARTIST, ADMIN)` + album owner | `tests/artists/test_albums_api.py` |
| `GET /api/v1/albums/{album_id}`, `related`, `GET /api/v1/discover/new-releases` | Public (READY-only) | `tests/artists/test_albums_api.py`, `tests/catalogue/test_public_catalogue_api.py`, `tests/catalogue/test_discovery_api.py` |
| `GET /api/v1/songs/{song_id}` | Public for READY; non-READY visible only to owner/admin (404 otherwise) | `tests/catalogue/test_public_catalogue_api.py` |
| `PATCH/DELETE /api/v1/songs/{song_id}` | Authenticated owner artist or admin | `tests/catalogue/test_songs_api.py` |
| `GET /api/v1/artists/me/songs` | `require_role(ARTIST, ADMIN)` + owner | `tests/catalogue/test_artist_dashboard_api.py` |
| `POST /api/v1/songs/upload-init`, `upload-complete`, `retry` | `require_role(ARTIST, ADMIN)` + owner + upload quota | `tests/uploads/test_upload_init_api.py`, `tests/uploads/test_upload_complete_api.py`, `tests/uploads/test_manifest_publish_cleanup.py` |
| `GET /api/v1/songs/{song_id}/stream` | Authenticated active user + quality entitlement cap | `tests/streaming/test_streaming_signer_and_api.py` |
| `POST /api/v1/playback/events` | Authenticated active user (user rate-limited) | `tests/analytics/test_playback_events.py` |
| `GET /api/v1/artists/me/analytics` | `require_role(ARTIST, ADMIN)` + per-artist isolation | `tests/analytics/test_rollups_and_analytics.py` |
| `GET /api/v1/search`, `GET /api/v1/trending` | Public (IP/user rate-limited; READY-only) | `tests/search/test_search.py`, `tests/analytics/test_trending.py` |
| `POST/GET/PUT/DELETE /api/v1/playlists*` & song mutations | Authenticated owner for mutations & private reads; public/unlisted readable | `tests/playlists/test_playlists_api.py` |
| `POST/DELETE /api/v1/songs/{id}/like`, `GET /api/v1/users/me/liked-songs` | Authenticated active user | `tests/playlists/test_liked_songs.py` |
| `POST/DELETE /api/v1/artists/{id}/follow`, `GET /api/v1/users/me/following` | Authenticated active user | `tests/playlists/test_followed_artists.py` |
| `GET /health`, `GET /ready` | Public unauthenticated (`Cache-Control: no-store`, generic status only) | `tests/test_health.py` |
| `GET /metrics` | Disabled if `METRICS_ENABLED=false`; Bearer token or private/loopback IP outside local/test | `tests/observability/test_metrics.py` |

## 4. Secrets & Static Sink Scan

- **Secrets scan:** `rg -n -i "(sk_live|pk_live|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{35}|-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----)"` across the repository returned **0 matches**.
- **`.env` & `.gitignore`:** `.env` and `.env.*` (except `!.env.example`) are git-ignored; `.env.example` contains placeholders/defaults only.
- **Dangerous sinks scan:**
  - Frontend `dangerouslySetInnerHTML`, `innerHTML`, `eval(`, `document.write`: **0 matches**.
  - Backend `shell=True`, `pickle.loads`, `yaml.load(`, Python `eval`/`exec`: **0 matches** (`client.eval` in `ratelimit.py` is Redis Lua script execution; `ffprobe`/`ffmpeg` use argument lists).
  - SQL `text()` usage: static DDL/index expressions, parameterized `:album_id`, and bounded integer `statement_timeout`.

## 5. Dependency Audit Outputs

### Backend (`pip-audit`)
Command: `pip-audit --path backend/.venv311/lib/python3.11/site-packages`

```text
Found 31 known vulnerabilities in 4 packages
Name       Version ID                  Fix Versions
---------- ------- ------------------- ------------
pip        24.0    PYSEC-2026-1795..   25.3..26.2.0
pytest     8.3.4   PYSEC-2026-1845     9.0.3
setuptools 79.0.1  PYSEC-2026-3447, GHSA-xmj3-9gf7-h52w  83.0.0, 84.1.0
starlette  0.41.3  PYSEC-2026-1941, PYSEC-2026-1942, PYSEC-2026-161, PYSEC-2026-2280, PYSEC-2026-2281, PYSEC-2026-248, PYSEC-2026-249  0.47.2..1.3.1
```

### Frontend (`npm audit`)
Command: `cd frontend && npm audit --omit=dev`

```text
31 vulnerabilities (26 moderate, 4 high, 1 critical)
- next <=16.3.0-preview.10 (critical/high/moderate advisories; fix requires major/minor upgrade to next@15.5.31+)
- sharp <=0.35.5-rc.1 (high, transitive via next image optimization)
- postcss <=8.5.22 (high, transitive via next)
- @sentry/nextjs 9.47.2 (moderate transitive advisories in @opentelemetry/core, minimatch, glob, uuid; fix requires breaking upgrade to @sentry/nextjs@11.28.0)
```

## 6. Findings & Status

| ID | Severity | Finding | Status | Notes / Mitigation |
|---|---|---|---|---|
| SEC-01 | Medium | No dual-key rotation support for JWT or CDN stream signing secrets | **Fixed** | Added `JWT_PREVIOUS_SECRET_KEYS` and `STREAM_PREVIOUS_SIGNING_SECRETS` across API, `HmacEdgeStreamSigner`, and `infra/edge/edge_proxy.py` with tests. |
| SEC-02 | Medium | Frontend missing CSP and security response headers (`X-Content-Type-Options`, `Referrer-Policy`, `Permissions-Policy`, `X-Frame-Options`) | **Fixed** | Added `headers()` in `frontend/next.config.ts` and `X-Content-Type-Options`/`Referrer-Policy` in `backend/app/core/middleware.py`; verified with Playwright E2E and pytest. |
| SEC-03 | High | `starlette==0.41.3` (transitive from `fastapi==0.115.6`) has known advisories in `pip-audit` | **Accepted Risk (Ticketed)** | `fastapi==0.115.6` pins `starlette<0.42.0,>=0.40.0`; upgrading requires a coordinated FastAPI framework bump and full regression test pass (post-MVP dependency upgrade). |
| SEC-04 | Critical / High | `next==15.1.3` (+ transitive `sharp`/`postcss`) has advisories in `npm audit` | **Accepted Risk (Ticketed)** | Sonara does not use Next.js Server Actions, Edge middleware, or `next/image` on untrusted user SVG/AVIF uploads; upgrading `next` and `@sentry/nextjs` is a breaking/minor framework bump tracked for dependency maintenance. |
| SEC-05 | Low | `pip==24.0`, `setuptools==79.0.1`, `pytest==8.3.4` advisories | **Accepted Risk (Dev/Build Only)** | Not exposed as runtime network services; upgrade in container base image / `requirements-dev.txt` maintenance. |
