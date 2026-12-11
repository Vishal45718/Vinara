# 02 — Requirements, contradictions and decisions

## Functional requirements
| ID | Requirement | Phase |
|---|---|---|
| FR-01 | Register, log in, refresh, log out; read own profile. | 1 |
| FR-02 | Artists create profiles, albums and songs. | 2 |
| FR-03 | Artists upload audio directly to object storage; uploads are validated and processed asynchronously. | 3 |
| FR-04 | Songs move through UPLOADING → PROCESSING → READY / FAILED. | 3 |
| FR-05 | Listeners play READY songs at 64/128/320 kbps with adaptive bitrate (HLS). | 4 |
| FR-06 | Search songs, artists and albums; browse trending songs. | 5 |
| FR-07 | Create/edit/delete playlists and manage their songs. | 6 |
| FR-08 | Like songs, follow artists, edit profile and preferences. | 6 |
| FR-09 | Record playback events; compute per-artist play counts for royalty analytics. | 4 |
| FR-10 | Health, readiness, metrics, structured logs, error tracking. | 8 |

## Non-functional requirements
- Original uploads are **preserved untouched**; renditions are stored separately and linked to the original song **and version**.
- Audio never lives in PostgreSQL. Audio bytes are never proxied by FastAPI.
- No synchronous transcoding in request handlers.
- Immutable, versioned object keys.
- Runs locally with `docker compose` and no paid services or cloud credentials.
- Replaceable storage, queue, CDN and search implementations behind interfaces.
- Targets (initial, to be validated by load tests in T45): API p95 < 300 ms for catalogue reads at expected load; playback start (manifest authorisation) p95 < 200 ms; first audio < 2 s on broadband.

## Audit of the supplied requirements
Contradictions, errors and risks found during review, with the decision taken.

| # | Finding | Decision |
|---|---|---|
| A1 | **HLS and Ogg are incompatible.** HLS carries AAC (and MP3/FLAC/ALAC/AC-3) in MPEG-TS or fragmented MP4. Ogg is not an HLS container. Opus inside fMP4 HLS has limited, version-dependent support on Apple platforms. | Primary delivery: **AAC-LC in fMP4 HLS** (hls.js on Chromium/Firefox, native HLS on Safari/iOS). Opus is an optional later task, delivered as fMP4 where supported or as progressive Ogg/Opus/WebM, never as "HLS + Ogg". See `07-audio-upload-and-streaming.md`. |
| A2 | **Original size vs 320 kbps.** 2–5 MB for a ~3.5 min song is about 100–190 kbps. A 320 kbps rendition of such a source adds bytes but no fidelity. If artists upload WAV/FLAC the originals are 25–50 MB, ten times the stated figure. | Cap renditions at the source quality; record source bitrate at validation. Capacity plan shows both cases. Treat 2–5 MB as an assumption, not a limit; the upload limit is a separate setting (default 200 MB). |
| A3 | **"499,000 users × 30 min/day" conflates registered, daily-active and concurrent users.** Literal reading means 100% DAU, which no consumer service achieves. | Three scenarios (100%, 40%, 20% DAU) in `03-capacity-planning.md`; concurrency derived with an explicit peak factor. Load tests must use a stated concurrency. |
| A4 | **Catalogue is 60× larger than the user base** (30 M songs for 499 k users). Storage cost is driven by the catalogue, and cache hit ratio will be poor on the long tail. | Lazy generation of 320 kbps renditions is a documented optimisation; CDN hit ratio is an assumption to be measured. |
| A5 | **One-off backfill of 30 M songs** needs ~70,000 core-hours at an assumed 75× real-time AAC speed. | Documented; not part of the initial build. Worker concurrency and queues designed for scale-out. |
| A6 | Storage estimate ignores HLS overhead, replication/erasure coding and versions. | Included in the model; numbers are corrected in `03`. |
| A7 | `GET /songs/{id}/stream` is a read that returns a time-limited URL. | Allowed, but responses must be `Cache-Control: private, no-store` so shared caches never serve one user's URL to another. |
| A8 | `POST /songs/{id}/playback` ties a high-volume write to a song resource and invites per-event calls. | Replaced by `POST /playback/events` accepting **batches**, with client-generated idempotency keys. Separate from latency-sensitive playback requests. |
| A9 | Like/follow endpoints are write-only; the UI needs to list them. | Added `GET /users/me/liked-songs` and `GET /users/me/following`. |
| A10 | No endpoint to edit profile/preferences, though FR-08 requires it. | Added `PATCH /users/me`. |
| A11 | Upload re-versioning is implied ("original and its version") but not specified. | `song_assets.version` increments per re-upload; `upload-init` accepts an optional `song_id` to add a version. Old versions remain until retention policy says otherwise. |
| A12 | Presigned URLs authorise a single object; HLS needs many segment requests. | Streaming uses a path-prefix token validated at the edge (CDN signed cookie/policy in production; an edge validation rule locally). Decision in ADR-009, implemented in T18. |
| A13 | `playback_events` in PostgreSQL will outgrow a single table (see `03`). | Monthly range partitioning from day one; documented migration path to a streaming analytics store. |
| A14 | "Do not mix competing backend frameworks": Celery vs asyncio frameworks. | One stack: FastAPI + sync SQLAlchemy + Celery. See ADR-004. |

## Assumptions made where the brief was silent
- Max upload size 200 MB; accepted formats: MP3, AAC/M4A, FLAC, WAV, Ogg Vorbis/Opus. Validated by `ffprobe`, not by file extension.
- Average song length 210 s (3.5 min).
- A "valid play" for royalty counting is ≥ 30 s of audio played (industry-typical, configurable).
- Access token TTL 15 min, refresh token TTL 30 days with rotation.
- Anonymous visitors may browse catalogue metadata but cannot stream; streaming requires login (revisit later).
- Email + password authentication only; no OAuth providers initially (no external credentials needed).
- UUIDv7-style time-ordered IDs are not available in PostgreSQL 16 natively, so UUIDv4 primary keys are used; `playback_events` uses `bigint` identity for insert locality.

## Open questions for the product owner
1. Real concurrency target (peak simultaneous listeners)?
2. Are WAV/FLAC uploads allowed (changes storage by ~10×)?
3. Should anonymous preview playback exist?
4. Regional licensing/geo-restrictions?
5. Explicit-content policy and moderation workflow?
