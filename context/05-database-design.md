# 05 — Database design

PostgreSQL 16. Implemented incrementally by Alembic migrations (T03 onward); this document is the target design. No audio or binary data in any row, only object keys and metadata.

## Conventions
- Primary keys: `uuid` (v4) except `playback_events` (`bigint generated always as identity`).
- All tables have `created_at timestamptz not null default now()`; mutable tables also `updated_at`.
- Enums are stored as `text` with `CHECK` constraints (cheap to evolve with Alembic) and mirrored as Python `StrEnum`.
- Constraint/index names follow the naming convention in `app/db/base.py`.
- Soft delete only where needed (`songs.deleted_at`); everything else hard-deletes with `ON DELETE` rules below.
- Emails stored lowercase, enforced by `CHECK (email = lower(email))`; uniqueness via a unique index on `lower(email)` (defence in depth if a code path forgets to normalise).

## Entity relationship overview
```
users 1─1 artists(owner)         users 1─* refresh_tokens
artists 1─* albums               albums 1─* songs
songs *─* artists  (song_artists)
songs 1─* song_assets (original uploads, one row per version)
song_assets 1─* song_variants (renditions generated from that version)
users 1─* playlists 1─* playlist_songs *─1 songs
users *─* songs (liked_songs)    users *─* artists (followed_artists)
users 1─* playback_events *─1 songs
```

## Tables
### users
`id`, `email` (unique lower), `password_hash`, `display_name`, `role` (`listener|artist|admin`), `preferences jsonb not null default '{}'` (e.g. `{"audio_quality":"auto","explicit":true}`), `is_active bool`, `last_login_at`, timestamps. Index: unique `lower(email)`.

### refresh_tokens (added; required for refresh/logout)
`id`, `user_id → users ON DELETE CASCADE`, `family_id uuid`, `token_hash text unique` (SHA-256 of the opaque token), `expires_at`, `revoked_at`, `replaced_by uuid null`, `created_at`. Reuse of a revoked token revokes the whole `family_id`. Index `(user_id)`, `(family_id)`.

### artists
`id`, `owner_user_id → users ON DELETE RESTRICT` (unique: one artist profile per user initially; a user who owns a profile cannot be deleted until the profile is removed or transferred, because cascading would silently destroy a catalogue), `name`, `slug` (unique), `bio`, `avatar_key`, `is_verified`, timestamps. Index: trigram GIN on `name` (T23).

### albums
`id`, `artist_id → artists ON DELETE RESTRICT`, `title`, `album_type` (`album|single|ep|compilation`), `release_date`, `cover_key`, timestamps. Unique `(artist_id, title, release_date)` declared `NULLS NOT DISTINCT` (PostgreSQL 15+), so undated albums with the same title also clash. Index `(artist_id, release_date desc)`.

### songs
`id`, `album_id → albums ON DELETE SET NULL` (nullable for singles), `title`, `track_number`, `disc_number default 1`, `duration_ms` (null until validated), `explicit bool`, `genre`, `language`, `release_date`, `status` (`UPLOADING|PROCESSING|READY|FAILED`), `status_reason text`, `active_asset_id → song_assets` (nullable; deferrable FK; the version currently served), `uploader_user_id → users ON DELETE RESTRICT` (not null), `play_count bigint default 0` (denormalised, updated by rollup), `search_vector tsvector` (generated), `deleted_at`, timestamps.
Checks: `duration_ms > 0`, `track_number > 0`. Unique `(album_id, disc_number, track_number)` partial index `WHERE album_id IS NOT NULL AND track_number IS NOT NULL AND deleted_at IS NULL` (soft-deleted songs free their slot). Indexes: `(status)`, `(album_id)`, `(uploader_user_id)`, GIN `search_vector` (T23), `(play_count desc) WHERE status='READY' AND deleted_at IS NULL`.
**Implementation status (T03):** `active_asset_id` is added by the T12 migration (needs `song_assets`) and `search_vector` by the T23 migration; every other column above exists in migration `0001`.

### song_artists
`song_id → songs ON DELETE CASCADE`, `artist_id → artists ON DELETE RESTRICT`, `role` (`primary|featured|producer|composer`), `position smallint`. PK `(song_id, artist_id)`. Index `(artist_id, song_id)` for "songs by artist". Rule: every song has exactly one `primary` (enforced in service + partial unique index on `(song_id) where role='primary'`).

### song_assets (original uploads; one row per version)
`id`, `song_id → songs ON DELETE CASCADE`, `version int` (1,2,…), `bucket`, `storage_key text unique` (`originals/{song_id}/v{version}/source.{ext}`), `content_type`, `size_bytes`, `sha256`, `status` (`PENDING_UPLOAD|UPLOADED|VALIDATED|REJECTED`), `probe jsonb` (codec, bitrate, sample rate, channels, duration from ffprobe), `master_manifest_key` (set when HLS packaging completes), `uploaded_at`, `created_at`. Unique `(song_id, version)`.
Originals are never overwritten or deleted by the pipeline.

### song_variants (generated renditions)
`id`, `song_id → songs ON DELETE CASCADE`, `asset_id → song_assets ON DELETE CASCADE` (source version), `codec` (`aac|opus`), `bitrate_kbps` (`64|128|320`), `container` (`hls_fmp4|ogg|webm`), `bucket`, `playlist_key` (variant `.m3u8`), `segment_prefix`, `size_bytes`, `duration_ms`, `segment_count`, `status` (`PENDING|READY|FAILED`), `error text`, timestamps. Unique `(asset_id, codec, bitrate_kbps, container)`. Index `(song_id)`.
Keys: `media/{song_id}/v{version}/{codec}/{bitrate}k/…` (immutable).

### playlists
`id`, `owner_user_id → users ON DELETE CASCADE`, `name`, `description`, `visibility` (`private|unlisted|public`), timestamps. Index `(owner_user_id, updated_at desc)`.

### playlist_songs
`playlist_id → playlists ON DELETE CASCADE`, `song_id → songs ON DELETE CASCADE`, `position int`, `added_at`, `added_by`. PK `(playlist_id, song_id)` (no duplicates initially), unique deferrable `(playlist_id, position)`. Positions are dense integers rewritten transactionally on reorder (playlists are small; cap 10,000 songs).

### liked_songs / followed_artists
`(user_id → users CASCADE, song_id|artist_id → … CASCADE, created_at)`, PK `(user_id, song_id|artist_id)`, index `(user_id, created_at desc)`, and reverse index `(song_id)` / `(artist_id)` for counts.

### playback_events
`id bigint identity`, `client_event_id uuid`, `user_id → users ON DELETE SET NULL`, `song_id → songs`, `asset_version int`, `event_type` (`start|complete|skip|stop`), `position_ms`, `played_ms`, `bitrate_kbps`, `session_id uuid`, `occurred_at timestamptz` (client time, clamped), `received_at default now()`, `user_agent_hash`.
Constraints: unique `(user_id, client_event_id)` for idempotent retries; `played_ms >= 0`.
**Partitioned by range on `received_at`, monthly**, so old months can be detached/archived. Indexes (per partition): `(song_id, received_at)`, `(user_id, received_at)`. A play is *valid for royalties* if `played_ms >= 30000` (configurable), computed in rollups, not at write time.
Foreign keys to partitioned tables are limited; `song_id` FK is validated in the service layer for this table if partition FK costs prove prohibitive (record as ADR if so).

## Derived/rollup tables (added when needed)
- `song_play_daily(song_id, day, valid_plays, unique_listeners)` and `artist_play_daily(artist_id, day, valid_plays)`: filled by a nightly Celery job (T22). Used for trending and royalty analytics.

## Ownership and authorization rules
- An artist may modify only songs they are credited as `primary` on **and** uploaded under their artist profile; albums only if `albums.artist_id` is theirs.
- A playlist is modifiable only by its owner; readable by owner, or by anyone when `public`/`unlisted` (unlisted: by direct ID only, excluded from search).
- Likes/follows belong to the authenticated user; no cross-user access.
- Admin role may change `songs.status`/takedown and view everything.

## Deletion and retention
Deleting a song marks `deleted_at`, removes it from search/playback and keeps assets for the retention period before a purge job (post-MVP) deletes objects. Deleting a user cascades profile data; playback events keep rows with `user_id` null.

## Search
Phase 1: PostgreSQL. `songs.search_vector` weights title (A), artist names (B, maintained by service because it spans tables), album title (C). `pg_trgm` GIN indexes for fuzzy artist/album names. Phase 2: OpenSearch fed by outbox events; the `SearchBackend` interface stays the same (ADR-008).

## Scaling path for analytics
1. Now: partitioned PostgreSQL table, batch inserts, idempotent keys.
2. At ~50–100 M rows/month or when rollups slow OLTP: emit events to Redpanda/Kafka (EventSink swap), consume into ClickHouse (or BigQuery/Redshift), keep PostgreSQL for rollup results only.
3. Royalty reports read the rollups; raw events are retained per policy.

## Migrations
Alembic only. One migration per task. Never edit applied migrations. T03 creates users/refresh tokens/artists/albums/songs and related tables; later tasks add the rest in the order they are needed, as listed in `13-build-plan.md`.
