# 04 — System architecture

## Style: modular monolith
One deployable FastAPI application plus one Celery worker image (same codebase). Modules are separated by package boundaries and enforced by convention and review, so a module can be extracted later if measurements justify it. No microservices now (ADR-001).

```
                 ┌──────────────┐        ┌──────────────────────────┐
 Browser ───────►│ Next.js (UI) │───────►│ FastAPI  (modular monolith)│
   │             └──────────────┘  JSON  │  auth users artists       │
   │                                     │  catalogue uploads        │
   │  presigned PUT (audio)              │  streaming search         │
   ├───────────────────────────┐         │  playlists analytics      │
   │  HLS manifest + segments  │         └──┬───────────┬───────────┘
   │  (signed, via CDN)        │            │           │ enqueue
   ▼                           ▼            ▼           ▼
 ┌────────────────────────────────┐   ┌──────────┐  ┌───────┐
 │ CDN ──► Object storage (S3/MinIO)│   │PostgreSQL│  │ Redis │
 │  originals bucket (private)     │   └──────────┘  └───┬───┘
 │  media bucket (renditions, HLS) │◄────────────────────┤
 └────────────────────────────────┘   Celery worker (FFmpeg: probe, transcode,
                                        package HLS, write results to DB)
```

## Modules and responsibilities
| Module | Owns | Public interface (used by other modules) |
|---|---|---|
| `auth` | Credentials, tokens, refresh rotation, RBAC dependencies | `get_current_user`, `require_role` |
| `users` | Profile, preferences | `UserService.get(user_id)` |
| `artists` | Artist profiles, albums, ownership | `ArtistService.get_owned_by(user_id)` |
| `catalogue` | Songs, song_artists, public read APIs | `CatalogueService.get_song(id)` |
| `uploads` | Upload sessions, presigning, completion, processing state machine, song_assets/variants writes | `UploadService.init`, `complete` |
| `streaming` | Playback authorisation, signed manifest URLs | `StreamingService.authorize(user, song, quality)` |
| `search` | Search API and backend adapters | `SearchService.search` |
| `playlists` | Playlists, liked songs, followed artists | `PlaylistService`, `LibraryService` |
| `analytics` | Playback event ingestion, rollups, trending inputs | `AnalyticsService.record`, `trending()` |
| `observability` | Metrics, request logging middleware, health registry | middleware, `/metrics` |

Module layout: `models.py`, `schemas.py`, `repository.py`, `service.py`, `router.py`, optional `tasks.py`.

### Dependency rules
1. Routers call services; services call repositories; repositories touch the database. Routers never query the database.
2. A module may import **another module's `service` only** (never its `models`, `repository` or `router`). Cross-module foreign keys exist in the schema, but SQLAlchemy relationships do not cross module boundaries; use IDs plus service calls.
3. Allowed dependency direction: `playlists → catalogue`, `streaming → catalogue, uploads(read)`, `uploads → catalogue, artists`, `catalogue → artists`, `analytics → catalogue`; `auth`/`users` depend on nothing. No cycles.
4. Platform adapters (`app/platform/*`) are injected through FastAPI dependencies / Celery task setup so tests can replace them.

## Replaceable infrastructure
| Concern | Interface | Initial implementation | Later |
|---|---|---|---|
| Object storage | `ObjectStorage` Protocol (`platform/storage/base.py`) | boto3 against MinIO (T11) | AWS S3, R2, GCS-S3 |
| Queue | Celery tasks behind module `tasks.py` | Redis broker | RabbitMQ/SQS if needed |
| CDN / URL signing | `StreamSigner` (T18) | Edge token validation locally | CloudFront signed cookies/URLs |
| Search | `SearchBackend` Protocol (`platform/search/base.py`) | PostgreSQL FTS + trigram (T23) | OpenSearch |
| Analytics sink | `EventSink` (T21) | PostgreSQL partitioned table | Kafka/Redpanda → ClickHouse |

## Data flows
**Upload** (details in `07`): client calls `POST /songs/upload-init` → API creates a draft song and a `song_assets` row, returns a presigned PUT → client uploads to the originals bucket → client calls `upload-complete` → API verifies the object exists, sets PROCESSING and enqueues a Celery job → worker downloads, probes, transcodes, packages HLS, uploads renditions, writes `song_variants`, sets READY or FAILED.

**Playback**: client calls `GET /songs/{id}/stream` → API checks the song is READY and the user may play it, returns a short-lived signed master-manifest URL → player (hls.js / native) fetches manifest and segments from the CDN → client posts batched playback events to `POST /playback/events` (separate path, separate rate limits, never blocking playback).

## Synchronous vs asynchronous
Synchronous in API handlers: validation, DB reads/writes, presigning, enqueueing. Everything involving audio bytes, FFmpeg, or fan-out work is asynchronous.

## Deployment shape (production sketch, detailed in T46)
Stateless API containers behind a load balancer; separate worker pools per queue (`transcode`, `default`); managed PostgreSQL with a read replica for catalogue/search reads; managed Redis; S3 + CDN; centralized logs and metrics. Migrations run as a release step, not at API startup.

## Scaling levers (in order)
1. CDN caching, immutable keys. 2. Read replica and HTTP caching for catalogue reads. 3. Horizontal API and worker scaling. 4. Partitioning/rollups for events. 5. OpenSearch for search. 6. Extract a module only with evidence (profiling and operational pain).

## Risks
| Risk | Mitigation |
|---|---|
| Module boundaries erode | Review rule 2 above; import-linter check can be added in T44. |
| FFmpeg job overload | Dedicated queue, concurrency limits, `acks_late`, time limits, idempotent tasks. |
| Long-tail cache misses | Tiered CDN, lazy 320 kbps, measurement in T45. |
| Event table growth | Partition early; documented analytics migration. |
