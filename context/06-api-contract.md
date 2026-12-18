# 06 — API contract (v1)

Base URL: `/api/v1` for business endpoints. `/health`, `/ready` and `/metrics` are unversioned operational endpoints at the root. Authentication: `Authorization: Bearer <access_token>`. JSON everywhere. IDs are UUID strings. Timestamps are RFC 3339 UTC. The OpenAPI document served at `/openapi.json` (non-production) is generated from the code and must match this contract.

## Changes from the initial proposal
| Initial | Final | Reason |
|---|---|---|
| unversioned paths | `/api/v1/...` | Allows evolution without breaking clients. |
| `POST /songs/{id}/playback` | `POST /playback/events` (batch) | High-volume writes decoupled from song resource and playback latency; idempotent batches. |
| (missing) | `PATCH /users/me` | FR-08 profile/preferences. |
| (missing) | `GET /users/me/liked-songs`, `GET /users/me/following` | Likes/follows must be listable. |
| `GET /artists/me/songs` vs `GET /artists/{id}/songs` | kept; `/artists/me/*` routes are declared before `/artists/{artist_id}`; `artist_id` is a UUID so `me` can never match | Avoids route ambiguity. Own list includes non-READY songs. |
| `PUT /playlists/{id}` | kept for name/description/visibility (full replace); `PATCH /playlists/{id}/songs/{song_id}` moves a song | Reordering needs an endpoint. |
| `GET /trending` | kept with `?type=songs` (default) and `?window=7d` | Explicit and extensible. |
| `POST /songs/upload-init` | kept; accepts optional `song_id` to add a new version | Covers re-uploads. |

## Conventions
**Pagination:** cursor-based for lists: `?limit=20&cursor=<opaque>`; response `{ "items": [...], "next_cursor": "..." | null }`. Max `limit` 100.
**Errors** (all non-2xx, including request validation):
```json
{ "error": { "code": "song_not_found", "message": "Song not found.", "request_id": "b1c…", "details": null } }
```
Codes are stable snake_case strings. Statuses: 400 invalid, 401 unauthenticated, 403 forbidden, 404 not found, 409 conflict, 422 validation, 429 rate limited, 500 internal error (`internal_error`, no stack trace), 503 dependency unavailable. Every response (including errors) carries an `X-Request-ID` header matching `error.request_id`.
**Idempotency:** like/follow `POST`/`DELETE` are idempotent (repeat returns 204). Playback events are deduplicated by `client_event_id`.
**Rate limits** (T41): auth endpoints strict per IP; others per user. 429 includes `Retry-After`.

## Authentication
### POST /auth/register
Request:
```json
{ "email": "ada@example.com", "password": "correct horse battery", "display_name": "Ada" }
```
201:
```json
{ "user": { "id": "…", "email": "ada@example.com", "display_name": "Ada", "role": "listener" },
  "access_token": "…", "refresh_token": "…", "token_type": "bearer", "expires_in": 900 }
```
409 `email_taken`. Password 10–128 characters and not on the common-password deny-list (422 otherwise); email max 320 characters; display name 1–100 characters; unknown fields (e.g. `role`) are rejected with 422. New accounts are always `listener`.

Registration and login return the user plus a 15-minute JWT access token, a 30-day opaque rotating refresh token, `token_type: "bearer"` and `expires_in: 900`. Only the SHA-256 hash of each refresh token is stored. Reuse of a rotated token revokes every token in that family. Request validation errors use code `validation_error` with field locations, messages and error types in `details`; raw submitted values are not returned.
### POST /auth/login
Request `{ "email": "…", "password": "…" }` → 200 same body as register. Email is trimmed and matched case-insensitively. 401 `invalid_credentials` (same message for unknown email and wrong password).
### POST /auth/refresh
Request `{ "refresh_token": "…" }` → 200 new access **and** refresh token (rotation). 401 `invalid_refresh_token`; reuse of a rotated token revokes the family.
### POST /auth/logout
Request `{ "refresh_token": "…" }` → 204. Revokes that token family. Repeating logout is safe and returns 204.
### GET /users/me (Bearer access token) → 200
```json
{ "id": "…", "email": "ada@example.com", "display_name": "Ada", "role": "listener",
  "preferences": { "audio_quality": "auto", "explicit": true }, "artist_id": null }
```
### PATCH /users/me (planned T30)
`{ "display_name": "Ada L.", "preferences": { "audio_quality": "128" } }` → 200 updated profile. `audio_quality` ∈ `auto|64|128|320`; `320` requires premium (entitlement stub until payments exist).

## Search and discovery
### GET /search?q=&type=song,artist,album&limit=10
200:
```json
{ "query": "aurora",
  "songs": [ { "id": "…", "title": "Aurora", "duration_ms": 201000, "artists": [{"id":"…","name":"Nova"}], "album": {"id":"…","title":"Skyline","cover_url":"…"} } ],
  "artists": [ { "id": "…", "name": "Aurora Lane", "avatar_url": "…" } ],
  "albums": [ { "id": "…", "title": "Aurora", "artist": {"id":"…","name":"Nova"}, "cover_url": "…" } ] }
```
`q` 1–100 chars; only READY songs are returned.
### GET /trending?type=songs&window=7d&limit=20 → `{ "items": [Song…], "window": "7d", "generated_at": "…" }`
### GET /artists/{artist_id}/songs?limit=20&cursor= → 200
Paginated active `READY` songs where `artist_id` is credited (`{ "items": [SongPublicRead…], "next_cursor": "…" | null }`). Ordered newest first (`created_at DESC, id DESC`); `limit` 1–100. 400 `invalid_cursor` on malformed cursor; 404 `artist_not_found`.

## Content
### GET /songs/{song_id} → 200
```json
{ "id": "…", "title": "Aurora", "duration_ms": 201000, "explicit": false, "genre": "electronic",
  "language": "en", "release_date": "2026-01-15",
  "artists": [{"id":"…","name":"Nova","role":"primary"}],
  "album": {"id":"…","title":"Skyline","cover_url":null,"track_number":3},
  "liked": false, "play_count": 12840 }
```
`status`, `status_reason`, and non-READY songs are visible only to the owning artist and admins (`SongOwnerDetailRead`); others get 404 `song_not_found`. Soft-deleted songs return 404 for everyone. `liked` defaults to `false` until T28; `album.cover_url` is `null` until T11+.
### GET /songs/{song_id}/stream?quality=auto
Authorised playback (authenticated `listener|artist|admin`; `401 invalid_token` when unauthenticated). Response headers: `Cache-Control: private, no-store`.
```json
{ "song_id": "…", "version": 2, "protocol": "hls",
  "manifest_url": "https://cdn.example.com/s/<token>/media/<song_id>/v2/aac/master.m3u8",
  "expires_at": "2026-12-09T12:05:00Z",
  "qualities": [ {"bitrate_kbps":64}, {"bitrate_kbps":128}, {"bitrate_kbps":320} ],
  "max_quality_kbps": 320 }
```
`quality` (`auto|64|128|320`) caps the master playlist offered (`auto` = highest allowed by user preference and entitlement ceiling; standard accounts cap at 128 kbps while `admin` or `preferences.plan == "premium"` / `preferences.premium == true` unlock 320 kbps). Returns `404 song_not_found` for missing or soft-deleted songs, `409 song_not_ready` when an active song is not `READY` or lacks validated playable renditions, and `403 quality_not_allowed` when requesting a quality above the account entitlement ceiling.
### GET /artists/{artist_id} → 200
Public artist profile (hides private owner and internal storage-key fields):
```json
{ "id": "…", "name": "Nova", "slug": "nova", "bio": "Electronic producer",
  "avatar_url": null, "followers": 0, "is_followed": false, "is_verified": false }
```
`avatar_url` is `null` until image serving/storage is added (T11+); `followers` and `is_followed` default to `0` / `false` until followed artists (T29). 404 `artist_not_found`.
### GET /albums/{album_id} → 200
Public album metadata with ordered active `READY` `songs` (`disc_number ASC, track_number ASC NULLS LAST`). Each song item contains `{ "id", "title", "track_number", "disc_number", "duration_ms", "explicit", "artists", "liked", "play_count" }`. 404 `album_not_found`.

### GET /discover/new-releases?limit=20&cursor= → 200
Public cursor-paginated albums that have at least one active `READY` song, ordered newest first (`created_at DESC, id DESC`). `limit` 1–100; `Cache-Control: public, max-age=60`. 400 `invalid_cursor` on malformed cursor.

### GET /artists/{artist_id}/top-songs?limit=10 → 200
Public top active `READY` songs credited to `artist_id`, ordered by `play_count DESC, created_at DESC, id DESC`. `limit` 1–50; `Cache-Control: public, max-age=60`. 404 `artist_not_found`.

### GET /albums/{album_id}/related?limit=10 → 200
Public related albums by the same artist that have at least one active `READY` song (excluding `album_id`), ordered by `release_date DESC NULLS LAST, created_at DESC, id DESC`. `limit` 1–50; `Cache-Control: public, max-age=60`. 404 `album_not_found`.

### Album management (artist role)
`POST /albums` creates an album for the caller's artist profile. Request fields: `title` (required),
`album_type` (`album|single|ep|compilation`, default `album`), and optional nullable `release_date`
and `cover_key`. Returns 201 with the owner's album fields (`id`, `artist_id`, metadata and
timestamps). `PATCH /albums/{album_id}` partially updates those fields; `title` and `album_type`
cannot be null, while `release_date` and `cover_key` may be cleared. Only the owning artist may
update or delete an album. `DELETE /albums/{album_id}` returns 204 only when the album has no
songs; otherwise it returns 409 `album_not_empty`. Duplicate `(artist_id, title, release_date)`
returns 409 `album_conflict`, including duplicate undated albums (PostgreSQL `NULLS NOT DISTINCT`).
`GET /albums/{album_id}` is public and returns public album metadata plus ordered active READY songs.
Missing albums return 404 `album_not_found`. Cover storage keys are only exposed in owner responses;
public `cover_url` remains null until image serving is implemented.

## Artist profile and uploads
### POST /artists/me (Bearer access token) → 201
Creates the caller's artist profile (one per user) and promotes a `listener` account to `artist` (preserving `admin`).
Request: `{ "name": "Nova", "bio": "Electronic producer", "avatar_key": null }` (`bio` and `avatar_key` optional; `extra` fields rejected with 422).
201:
```json
{ "id": "…", "owner_user_id": "…", "name": "Nova", "slug": "nova",
  "bio": "Electronic producer", "avatar_key": null, "is_verified": false,
  "created_at": "…", "updated_at": "…" }
```
409 `artist_profile_exists` if the user already has a profile. Slugs are generated deterministically from `name` (`<base>`, `<base>-2`, …).
### GET /artists/me (role `artist` or `admin`) → 200
Returns the caller's `ArtistOwnerRead` profile (same shape as `POST /artists/me`). 403 `forbidden` for listeners; 404 `artist_not_found` if an admin has no profile.
### PATCH /artists/me (role `artist` or `admin`) → 200
Partially updates `name`, `bio`, or `avatar_key` (explicit `null` clears `bio`/`avatar_key`; `name: null` is 422; `slug` remains stable). Returns updated `ArtistOwnerRead`.
### GET /artists/me/albums?limit=20&cursor= (role `artist` or `admin`) → 200
Paginated `AlbumOwnerRead` list of albums owned by the caller's artist profile, ordered newest first (`created_at DESC, id DESC`). `limit` 1–100; 400 `invalid_cursor` on malformed cursor; 403 `forbidden` for listeners; 404 `artist_not_found` if an admin has no profile.

## Artist uploads (role `artist`)
### POST /songs/upload-init
```json
{ "title": "Aurora", "album_id": null, "genre": "electronic", "explicit": false,
  "file_name": "aurora.flac", "content_type": "audio/flac", "size_bytes": 28311552, "song_id": null }
```
201:
```json
{ "song_id": "…", "version": 1, "asset_id": "…",
  "upload": { "method": "PUT", "url": "https://…/sonara-originals/originals/<song_id>/v1/source.flac?X-Amz-…",
              "headers": { "Content-Type": "audio/flac" }, "expires_at": "…" },
  "status": "UPLOADING" }
```
400 `file_too_large`/`unsupported_type`. Accepted audio MIME types: MP3 (`audio/mpeg`, `audio/mp3`), AAC/M4A (`audio/mp4`, `audio/aac`, `audio/x-m4a`, `audio/m4a`), FLAC (`audio/flac`, `audio/x-flac`), WAV (`audio/wav`, `audio/x-wav`, `audio/wave`, `audio/vnd.wave`), and Ogg/Opus (`audio/ogg`, `application/ogg`, `audio/opus`). Maximum upload size is 200 MiB (`209,715,200` bytes); since the S3/MinIO single-PUT limit is 5 GiB, all uploads within this cap use a single presigned `PUT` (multipart upload is deferred unless the size cap expands beyond single-PUT limits). When `song_id` is provided (and owned by the caller), `title` is optional and a new `song_assets` version (`max + 1`, `PENDING_UPLOAD`) is created without downgrading an already `READY` song.
### POST /songs/{song_id}/upload-complete
Request `{ "asset_id": "…", "sha256": "…" }` (checksum optional, 64 hex chars normalized lowercase) → 202 `{ "song_id": "…", "status": "PROCESSING" }` (or `"READY"` when completing a new version on an already-`READY` song). Verifies ownership (`403 forbidden` / `404 song_not_found`), verifies `asset_id` belongs to `song_id` (`404 asset_not_found`), `HEAD`s the object in storage (`409 upload_missing`, `409 upload_size_mismatch`), transitions asset/song states via the state table (`409 invalid_state_transition`), and enqueues processing once. Idempotent on repeats (`409 checksum_mismatch` if a conflicting `sha256` is sent on repeat).
### POST /songs/{song_id}/retry (role `artist` owner or `admin`) → 202
Transitions an active `FAILED` song and its latest upload asset (`UPLOADED` or `REJECTED`) back to `PROCESSING` / `UPLOADED`, clears `status_reason`, and enqueues `uploads.process_upload`. Returns `202` `{ "song_id": "…", "asset_id": "…", "status": "PROCESSING" }`. Returns `401 invalid_token`, `403 forbidden` (listener or non-owning artist), `404 song_not_found` (missing or soft-deleted song), `409 invalid_state_transition` (song is not `FAILED` or latest asset is still `PENDING_UPLOAD`), or `503 queue_unavailable` (restoring previous `FAILED` state if enqueueing fails).
### GET /artists/me/songs?status=&album_id=&limit=20&cursor= (role `artist` or `admin`) → 200
Paginated active songs owned by the caller (uploader and `primary` artist) across all statuses (`UPLOADING|PROCESSING|READY|FAILED`) with `status`, `status_reason`, `track_number`, `disc_number`, `artists`, `album`, `created_at`, and `updated_at`. Supports optional `status` and `album_id` filters and opaque keyset pagination (`created_at DESC, id DESC`, `limit` 1–100). Excludes soft-deleted songs and other artists' songs (including songs where the caller is only `featured`). 400 `invalid_cursor`, 403 `forbidden` for listeners, 404 `artist_not_found` if an admin has no profile.
`POST /songs` is not exposed as an HTTP endpoint: T08 provides `CatalogueService.create_draft` for
the upload-init flow. It accepts metadata plus optional `artists` credits and creates the song in
`UPLOADING` state. If credits are omitted, the caller's artist profile is assigned as the sole
`primary`; otherwise exactly one `primary` is required. Every credited artist is validated, the
primary artist must be the caller's artist profile, and a selected album must belong to that artist.

### Song metadata management (artist-owned)
`PATCH /songs/{song_id}` partially updates `title`, `album_id`, `track_number`, `disc_number`,
`explicit`, `genre`, `language`, `release_date`, or the complete `artists` credit list. `title`,
`disc_number`, and `explicit` cannot be null; nullable metadata may be cleared. Track and disc
numbers are positive small integers. An album track slot `(album_id, disc_number, track_number)`
must be unique among non-deleted songs; conflicts return 409 `track_conflict`. Credit replacement
requires exactly one `primary`, no artist may occur twice, and every credited artist must exist.
The primary credit and uploader must both belong to the authenticated artist. The response contains
owner metadata and artist IDs/roles/positions.

`DELETE /songs/{song_id}` returns 204 and sets `deleted_at`; the row, assets, and credits remain for
retention. The owning artist may delete the song, and an admin may use this operation for takedown.
Deleted songs are absent from active-song service reads and their track slots become available.
Non-owner metadata changes return 403; hidden or missing song reads return 404 `song_not_found`.
Public `GET /songs/{song_id}` is implemented in T09, and artist song listing is implemented in T10.

## Playlists
`POST /playlists` (authenticated) accepts `{ "name": "Road trip", "description": null, "visibility": "private" }` → 201. `name` is trimmed, 1–100 characters; `description` is nullable, at most 1000 characters; visibility is `private|unlisted|public` and defaults to `private`. The response contains `{id,name,description,visibility,created_at,updated_at}`.
`GET /playlists` (authenticated) returns only the caller's playlists, ordered by `updated_at DESC, id DESC`, in the standard cursor page. `GET /playlists/{id}` is readable without authentication for `public` and `unlisted` playlists; owners can also read private playlists. It returns playlist fields plus ordered `songs` entries `{song_id,position,added_at}`. `PUT /playlists/{id}` requires all replacement fields `{name,description,visibility}` and returns the updated playlist. `DELETE /playlists/{id}` returns 204 and cascades playlist-song rows.
Non-owners receive 404 for private playlists (including mutation attempts) to avoid revealing existence. Non-owners receive 403 when attempting to mutate a public or unlisted playlist. Missing playlists return 404 `playlist_not_found`; missing/invalid authentication returns 401; invalid request fields return 422 `validation_error` in the common error envelope.
`POST /playlists/{id}/songs` accepts `{ "song_id": "…", "position": null }` → 201 `{song_id,position,added_at}`. `position` is an optional zero-based insertion index (`null`/omitted appends; valid indices are 0 through the current song count). Only active `READY` songs may be added; missing, deleted, or non-READY songs return 404 `song_not_found`; duplicates return 409 `already_in_playlist`. Playlists are capped at 10,000 songs (`409 playlist_full`). `DELETE /playlists/{id}/songs/{song_id}` → 204; a song absent from that playlist returns 404 `playlist_song_not_found`. `PATCH /playlists/{id}/songs/{song_id}` accepts `{ "position": 2 }` → 200 `{song_id,position,added_at}` and moves the existing song to a zero-based index from 0 through count−1. Negative or above-9999 values and missing required fields return 422 `validation_error`; an integer within schema bounds but outside the current order returns 409 `invalid_position`. Song positions remain dense and zero-based. Each mutation locks the parent playlist row and rewrites affected positions in one transaction, serializing concurrent ordering changes. Only the owner may add, remove, or reorder songs.

## User actions
`POST /songs/{id}/like` → 204; `DELETE /songs/{id}/like` → 204; `POST /artists/{id}/follow` → 204; `DELETE /artists/{id}/follow` → 204; `GET /users/me/liked-songs`, `GET /users/me/following` → paginated.

## Playback events
### POST /playback/events
```json
{ "events": [ { "client_event_id": "0b6c…", "song_id": "…", "version": 2, "event_type": "complete",
                "position_ms": 201000, "played_ms": 198400, "bitrate_kbps": 128,
                "session_id": "…", "occurred_at": "2026-12-09T12:00:03Z" } ] }
```
202 `{ "accepted": 1, "duplicates": 0 }`. Max 50 events per request. Authenticated. Never blocks playback; clients buffer and retry. Invalid events are rejected per item in `rejected: [{index, reason}]`.

## Observability (root, unversioned)
`GET /health` → 200 `{"status":"ok","version":"0.1.0"}` (liveness; no dependency checks). `GET /ready` probes PostgreSQL, Redis, both configured object-storage buckets, and a responding Celery worker; it returns 200 `{"status":"ok","checks":{"database":"ok","redis":"ok","storage":"ok","worker":"ok"}}` only when every probe succeeds, otherwise 503 `{"status":"degraded","checks":{…:"fail"}}`. Each probe is bounded by `HEALTHCHECK_TIMEOUT_SECONDS` (1–30 seconds, default 2). Responses are `Cache-Control: no-store`; check values reveal no internal error detail. Both routes are unauthenticated and retain normal `X-Request-ID` behavior.
`GET /metrics` → Prometheus text format (T39), not publicly exposed in production.

## Status
`/health`, `/ready`, and `/metrics` are implemented operational endpoints. Business endpoints are implemented by the tasks in `13-build-plan.md`.
