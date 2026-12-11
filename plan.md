# Music Streaming Service: Corrected System Design Plan

## Scope and assumptions

Design a catalog and playback platform for 499,000 daily listeners, with a 30-million-track catalog. The service supports uploads, catalog metadata, playlists, search, adaptive playback, and playback analytics. The figures below are planning estimates; final capacity depends on average track duration, listening time, codec efficiency, cache hit rate, upload volume, and replication policy.

## Capacity planning

### Audio delivery

At a decimal bitrate of 128 kbps, audio consumes about 16 KB/s. A 30-minute session transfers:

| Bitrate | Transfer per 30-minute session | 499,000 sessions per day |
|---|---:|---:|
| 128 kbps | 28.8 MB | 14.4 TB/day |
| 320 kbps | 72 MB | 35.9 TB/day |

These totals assume one 30-minute session per listener per day. Add roughly 10–20% for segment prefetching, skips, retries, and protocol overhead, yielding an initial delivery range of about 15.8–43.1 TB/day. CDN cache hits reduce origin egress, but do not reduce user-facing delivery volume. Estimate peak throughput separately from the daily average using expected concurrency and regional traffic patterns.

### Audio storage

Do not estimate storage using one nominal file size per song. Store an archival master and several delivery renditions: for example, 63, 127, and 319 kbps in Ogg and AAC. Six compressed renditions plus a master can put a 30-million-track library in the approximate 400–900+ TB range, depending on track duration, codec, and master format. Treat this as an order-of-magnitude estimate and measure actual encoded samples before capacity commitments. Regional copies, backups, and temporary transcode outputs increase provisioned storage beyond the primary catalog size.

Keep delivery objects immutable and versioned, such as `songs/{song_id}/v{version}/{format}/{bitrate}/...`. Update the active version in metadata; allow old versions to expire under a retention policy instead of purging popular CDN objects on each update.

### Metadata and event data

- Plan for roughly 1–2 KB of core catalog metadata per track (30–60 GB for 30 million tracks), excluding indexes, replicas, and operational overhead.
- User data cannot be estimated as a fixed 1 KB per user. Playlists, follows, and history dominate and vary widely; measure these entities separately and budget database indexes and replicas.
- Keep high-volume playback events out of the transactional metadata database. Size the event pipeline and analytics store from event rate, retention, and aggregation needs.

## High-level architecture

```text
Artist/client -> Upload API -> Raw object storage -> Job queue -> Transcode/analysis workers
                                                     |                   |
                                                     +-> status           +-> versioned audio + HLS/DASH package
                                                                             |
Player -> API/auth -> playback session + manifest -> CDN -> audio segments
                         |                                      |
                         +-> metadata/cache/search              +-> verified delivery telemetry
                                                                  -> event stream -> analytics/OLAP
```

Use a relational database for transactional entities such as users, artists, albums, tracks, and playlists. Add a search index for catalog search, a cache or feature store for hot metadata and feed features, and an append-only event pipeline with an OLAP destination for playback analytics and recommendation aggregates.

## Upload and catalog processing

1. Authenticate and authorize the uploader; enforce upload quotas and request-size limits.
2. `POST /songs/uploads` creates an upload record and a scoped upload target. The client uploads the raw asset directly to object storage (using multipart upload for large files where supported).
3. After storage confirms the object, enqueue an idempotent processing job and return `202 Accepted` with the song ID, job/status URL, and `processing` state.
4. Workers validate the media, extract technical metadata and audio features, transcode required renditions, and package HLS or DASH manifests and short segments (typically 2–6 seconds).
5. Workers write outputs under a new immutable version, validate every expected rendition/manifest, then atomically mark that version active in catalog metadata. Failures retry with bounded backoff; exhausted jobs go to a dead-letter queue for inspection and replay.
6. Expose processing states such as `uploaded`, `processing`, `ready`, and `failed`, with a safe retry path. Make job handling idempotent so duplicate queue deliveries cannot publish partial or duplicate catalog versions.

## Playback and streaming

- Deliver HLS or DASH manifests that reference multiple bitrate renditions and short segments. The player selects and switches renditions based on measured bandwidth and buffer state, without reconnecting to a different whole-file URL.
- The playback API checks entitlement and returns a short-lived, scoped manifest URL or playback token. Protect segment access with signed URLs/cookies or equivalent CDN authorization. Keep access scoped to the track/version/session and apply expiry and abuse limits.
- Serve immutable versioned segments through the CDN with cache-friendly headers. Metadata points to the active version; a catalog update publishes a new path rather than mutating cached content.
- Record session/start and segment delivery signals from trusted backend or edge components. Accept client playback events only as supplementary product telemetry, not as the source of truth for royalty accounting.

## API shape and access rules

Use `/users/me/...` for actions on the authenticated user's own resources and `/playlists/{playlist_id}` for playlist resources, with ownership or visibility checks on every read and mutation. Avoid duplicate nested playlist routes that encode the same operation in multiple ways.

Example endpoints:

- `POST /songs/uploads` — create an upload and processing job; returns `202`.
- `GET /songs/{song_id}` — read catalog metadata and playback availability.
- `POST /songs/{song_id}/playback-sessions` — authorize playback and issue a short-lived manifest access token.
- `GET /users/me/playlists`, `POST /users/me/playlists` — list/create the current user's playlists.
- `GET /playlists/{playlist_id}`, `PATCH /playlists/{playlist_id}`, `DELETE /playlists/{playlist_id}` — operate under explicit visibility/ownership rules.
- `POST /playlists/{playlist_id}/tracks`, `DELETE /playlists/{playlist_id}/tracks/{track_id}` — modify tracks after authorization.

Apply JWT or cookie authentication with authorization checks, token expiry/revocation strategy, and rate limits. Rate-limit search, upload creation, playback-session creation, and other abuse-prone routes by user and IP, with quotas appropriate to account tier.

## Data and event flow

- **Relational store:** source of truth for account, catalog, and playlist transactions.
- **Search index:** asynchronously updated from catalog changes; supports search without SQL `LIKE` scans.
- **Cache/feature store:** hot catalog entries, playback authorization lookups, and feed/recommendation features; define invalidation or versioning behavior.
- **Event stream:** receives trusted playback session and segment events, with event IDs and timestamps for deduplication and late delivery handling.
- **OLAP/analytics store:** aggregates plays, listening time, royalty inputs, and recommendation features from the event stream. Retain raw events according to a defined policy.

## Reliability, security, and observability

- Make upload, job, and event processing idempotent; use bounded retries, dead-letter handling, and replay tools.
- Track API p95/p99 latency and 5xx rates by route; upload and playback authorization errors; transcode queue depth, age, duration, and failure rate; CDN cache hit ratio and origin egress; playback startup time, rebuffer rate, and segment errors; and event pipeline lag/drop/deduplication counts.
- Propagate structured request, trace, upload, processing-job, playback-session, and event IDs across services.
- Alert on service-level objectives and queue age, not only host health. Keep dashboards segmented by region, codec, client version, and CDN where useful.
- Use least-privilege service identities, encrypted transport and storage, scoped short-lived playback access, audit logs for catalog changes, and rate limits for scraping and bulk download attempts.

## Decisions to settle in tech-stack selection

Before implementation, choose and document:

1. HLS, DASH, or both, plus target segment duration, codec/rendition matrix, and player support requirements.
2. Object storage provider and policies for lifecycle, version retention, replication, encryption, and disaster recovery.
3. CDN signing and cache policy, token scope/TTL, geographic distribution, and origin protection.
4. Relational database, cache/feature store, search engine, event broker, and OLAP store based on expected scale, team operations, and consistency needs.
5. Queue semantics, worker scaling, retry/backoff, dead-letter ownership, and idempotency keys for the upload/transcode pipeline.
6. Peak concurrency, availability/latency targets, regional rollout, retention, and cost budgets needed to turn the estimates into a production capacity model.
