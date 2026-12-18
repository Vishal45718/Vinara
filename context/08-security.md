# 08 — Security

Security requirements apply to every task. T43 performs a dedicated review, but nothing here waits for T43.

## Authentication and sessions
- Passwords: **argon2id** (`argon2-cffi`, parameters documented in T04), minimum 10 characters, no composition rules, check against a short common-password list in T04. Never log passwords or tokens.
- Access tokens: JWT (HS256 initially, `PyJWT`), 15 min TTL, claims `sub`, `role`, `exp`, `iat`, `jti`. Secret from `JWT_SECRET_KEY` (≥ 32 random bytes); production refuses to start with the placeholder value.
- Refresh tokens: opaque random 256-bit values, stored only as SHA-256 hashes, rotated on every use; reuse of a rotated token revokes the family. Delivered in the JSON body initially; the frontend task decides between memory + httpOnly cookie (preferred) and documents it.
- Login errors do not reveal whether an email exists. Redis limits `/auth/*` by client IP, authenticated writes/search/playback events by user, and upload-init by artist (T41). The app uses the ASGI peer address and ignores forwarded IP headers unless a trusted proxy layer normalizes them. Auth and upload quota checks fail closed when Redis is unavailable; other user limits fail open so reads/writes are not taken down by a limiter outage. Throttled responses use the common 429 error envelope and `Retry-After`; constant-time comparisons remain required.
- Roles enforced by dependencies (`require_role`), plus per-resource ownership checks in services. Every endpoint states its authorization rule in its router docstring and has a negative test.

## Input validation
- Pydantic validates all inputs with explicit length limits. IDs are UUIDs. Free text is stored as text and escaped by the UI; never rendered as HTML.
- SQL only through SQLAlchemy parameter binding. No string-built SQL.
- Search queries are length-limited and passed to `plainto_tsquery`/parameters.

## Upload security
- Declared size and type are checked at `upload-init`; the presigned URL signs `Content-Type` and `Content-Length` and expires in 15 min; bucket keys are server-generated (clients never choose keys).
- On completion, HEAD verifies size; the worker validates real content with `ffprobe` and rejects anything not decodable audio. Extensions and content types from the client are untrusted.
- FFmpeg runs with argument lists (no shell), a timeout, a non-root user, and a temp directory per job. Consider network-less containers for workers in production.
- Originals bucket is private; artists cannot read other artists' originals. Presigned download URLs for originals are not exposed to clients at all.
- Quotas: max upload count and total initiated upload bytes per artist per UTC day (configurable; defaults 10 uploads and 1 GiB/day), enforced at upload-init (T41), to limit abuse.

## Streaming authorization
- Stream URLs are short-lived (5 min), prefix-scoped tokens bound to song and version. They are not cached (`private, no-store`) and not logged in full.
- Entitlement (e.g. 320 kbps premium) is decided by the API when building the master manifest; unauthorised qualities are simply not listed or reachable.
- Honest limitation: any streaming that plays in a browser can be recorded; this design does not provide DRM.

## Transport, headers, CORS
- **CORS & headers:** explicit origin allow-list from `CORS_ORIGINS` (no wildcard with credentials). Frontend sets CSP, `X-Content-Type-Options`, `Referrer-Policy`, `Permissions-Policy`, and `X-Frame-Options` (`frontend/next.config.ts`); API sets `X-Content-Type-Options: nosniff` and `Referrer-Policy: no-referrer` (`app/core/middleware.py`).
- Docs/OpenAPI disabled in production.

## Secrets and configuration
- Only environment variables. `.env` is git-ignored; `.env.example` has placeholders. No secrets in compose files, tests, logs, or the frontend bundle (`NEXT_PUBLIC_*` is public by definition).
- Rotate JWT and CDN signing secrets by supporting active previous keys (`JWT_PREVIOUS_SECRET_KEYS`, `STREAM_PREVIOUS_SIGNING_SECRETS` across API and `infra/edge/edge_proxy.py`).
- Dependencies pinned; `pip-audit` and `npm audit` run in T43 (see `docs/security-review.md`) and CI.

## Privacy
- Store the minimum personal data: email, display name, preferences. Playback events reference `user_id`; user deletion nulls it. Do not store raw IP addresses in events; hash user agents.
- Provide account deletion and data export endpoints before any public launch (post-MVP task).

## Abuse and legal
- Content takedown workflow for copyright complaints (admin sets song to a hidden status; reason recorded).
- Uploaders accept terms confirming rights ownership. Spam/abuse rate limits.
- Royalty data is financial: access limited to the artist and admins; every access logged.

## OWASP API Top 10 mapping (summary)
| Risk | Control |
|---|---|
| Broken object-level authorization | Ownership checks in services; 404 for hidden resources; tests per endpoint. |
| Broken authentication | argon2id, short-lived JWT, refresh rotation, rate limits. |
| Broken object property-level authorization | Separate request/response schemas; no mass assignment (explicit fields). |
| Unrestricted resource consumption | Pagination caps, upload limits, rate limits, task time limits. |
| Broken function-level authorization | `require_role` dependencies. |
| Unrestricted access to sensitive flows | Upload quotas, auth throttling. |
| SSRF | No server-side fetch of user-supplied URLs. |
| Security misconfiguration | Production settings validation, headers, docs off. |
| Improper inventory management | Versioned API, this contract. |
| Unsafe consumption of APIs | No third-party APIs initially. |
