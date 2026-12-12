# 07 — Audio upload, processing and streaming

## Principles
1. Originals are preserved byte-for-byte and never overwritten.
2. Clients upload directly to object storage with presigned URLs; clients play directly from CDN/object storage.
3. FastAPI authorises; it never carries audio bytes.
4. All FFmpeg work happens in Celery workers.
5. Object keys are immutable and versioned, so CDN caches never need invalidation.

## Codec and container compatibility (decision record)
| Need | Choice | Notes |
|---|---|---|
| Primary adaptive format | **HLS with fragmented MP4 (CMAF) segments, AAC-LC** | Native on Safari/iOS/macOS; hls.js (Media Source Extensions) on Chrome, Edge, Firefox, Android. AAC-LC decodes everywhere. |
| Why not MPEG-TS | fMP4 has ~2% overhead vs ~8–10%, and is the modern HLS norm. | TS only if a legacy device requires it. |
| Ogg | **Not an HLS container.** Ogg/Opus can only be served as a progressive file. | Optional later task; not adaptive. |
| Opus | Optional second ladder later. Opus in fMP4 HLS has uneven player support (support on Apple platforms is recent and version dependent; verify against current browser compatibility tables before enabling). | Better quality at 64 kbps than AAC-LC, but doubles storage (see `03`). |
| HE-AAC | Not used initially. | Would improve 64 kbps quality; test device support before adding. |
| MP3 | Accepted as an *input* only. | |

The player chooses the playback path at runtime: native HLS when `video.canPlayType("application/vnd.apple.mpegurl")` is truthy (Safari), otherwise hls.js when `Hls.isSupported()`. Never assume support; feature-detect.

## Accepted input
MP3, AAC/M4A, FLAC, WAV, Ogg Vorbis/Opus, up to 200 MB and 20 minutes. Type is determined by `ffprobe` (container + codec), not by extension or the client-supplied content type. Files with no audio stream, with video streams only, or with duration 0 are rejected.

## Processing state machine
```
UPLOADING ──upload-complete──► PROCESSING ──all variants ok──► READY
    │                              │
    └──presign expired/abandoned   └──validation or transcode failure──► FAILED
FAILED ──artist/admin "retry"──► PROCESSING        READY ──new version uploaded──► (active version switches on new READY)
```
Rules: transitions happen only in `UploadService`; each transition is a single transaction; a song stays READY and playable on its previous version while a new version is PROCESSING. `status_reason` stores a short, user-safe failure explanation; detailed errors go to logs.

## Upload flow
1. `POST /songs/upload-init` (role artist): validate metadata, size and content type; create (or reuse) the draft `songs` row, create `song_assets` (`PENDING_UPLOAD`, next `version`), generate the key `originals/{song_id}/v{version}/source.{ext}`; presign a `PUT` to the **originals** bucket (TTL 15 min) that signs `Content-Type` and `Content-Length`; return it.
2. The browser PUTs the file straight to storage (progress via XHR/fetch streams). All uploads up to 200 MiB use a single presigned `PUT` (below S3/MinIO's 5 GiB single-PUT limit).
3. `POST /songs/{song_id}/upload-complete`: `HEAD` the object; require existence (`409 upload_missing`) and matching size (`409 upload_size_mismatch`); mark asset `UPLOADED`; transition song `UPLOADING → PROCESSING` (or keep `READY` when completing a re-uploaded version); enqueue `process_upload(asset_id)` via `ProcessingQueue`. Idempotent on repeat calls (does not enqueue twice).
4. Abandoned uploads (no completion after 24 h) are cleaned by a periodic task (T17).

## Worker pipeline (`process_upload(asset_id)`, idempotent)
1. Load asset; if already `VALIDATED` with all variants `READY`, return.
2. Download the original to a temp dir.
3. `ffprobe -v error -show_streams -show_format -of json` → validate; store `probe` JSON; set `duration_ms`.
4. Decide the ladder: renditions never exceed the source bitrate class (e.g. a 128 kbps MP3 source yields 64 and 128 only). Lossless/high-bitrate sources yield 64/128/320.
5. For each bitrate, run FFmpeg (below). Loudness normalisation is out of scope for now.
6. Write the **master playlist** (worker-generated, not by FFmpeg) referencing each variant playlist with `BANDWIDTH`, `AVERAGE-BANDWIDTH` and `CODECS="mp4a.40.2"`.
7. Upload everything to the **media** bucket under `media/{song_id}/v{version}/aac/…` with `Cache-Control: public, max-age=31536000, immutable` on segments/init files and a shorter cache on playlists.
8. In one DB transaction: insert `song_variants`, set `song_assets.master_manifest_key` and `status=VALIDATED`, set `songs.active_asset_id`, `songs.duration_ms`, `songs.status=READY`.
9. On failure: retry transient errors (storage/network) with exponential backoff (max 3); permanent errors (invalid audio) → `FAILED` with a safe `status_reason`. Temp files are always deleted.
Limits: `time_limit` and `soft_time_limit` per task, one FFmpeg process per task, worker concurrency tuned to cores.

### FFmpeg reference command (per bitrate)
```bash
ffmpeg -nostdin -hide_banner -v error -i source.ext -map 0:a:0 -vn \
  -c:a aac -profile:a aac_low -b:a 128k -ar 44100 -ac 2 \
  -f hls -hls_time 6 -hls_playlist_type vod -hls_segment_type fmp4 \
  -hls_flags independent_segments -hls_fmp4_init_filename init.mp4 \
  -hls_segment_filename out/128k/seg_%05d.m4s out/128k/index.m3u8
```
Implementation passes arguments as a list to `subprocess` (never through a shell) and never interpolates user-supplied strings into the command.

## Storage layout
```
sonara-originals/ (private)
  originals/{song_id}/v{version}/source.{ext}
sonara-media/ (served via CDN)
  media/{song_id}/v{version}/aac/master.m3u8
  media/{song_id}/v{version}/aac/{64k|128k|320k}/index.m3u8
  media/{song_id}/v{version}/aac/{64k|128k|320k}/init.mp4
  media/{song_id}/v{version}/aac/{64k|128k|320k}/seg_00000.m4s …
  images/artists|albums/{id}/{content_hash}.jpg
```
Keys include the version, so a re-upload creates new objects; the CDN never serves stale audio and no invalidation is needed.

## Authorised playback and signed URLs
`GET /songs/{id}/stream` returns a master manifest URL carrying a short-lived token. An HLS player requests many relative URLs (variant playlists, init, segments), so the token must cover a **path prefix**, not a single object:
- Production: CDN signed cookies or a signed policy URL with a wildcard resource covering `media/{song_id}/v{version}/aac/*` (e.g. CloudFront with Origin Access Control to private S3, plus tier enforcement via CloudFront Functions or per-tier policies; see `infra/edge/README.md`).
- Local: `infra/edge/edge_proxy.py` (`edge` service on port 9080) validates the HMAC-SHA256 prefix token (`v1.<exp>.<max_kbps>.<sig>`), rejects expired/tampered/over-cap requests with `403`, strips rendition entries above `max_kbps` from `master.m3u8`, and proxies requests to private MinIO using AWS SigV4.
- The signer sits behind the `StreamSigner` Protocol (`HmacEdgeStreamSigner` locally); tokens bind `prefix` + `max_quality_kbps` + expiry (5 min), are redacted in logs, and are re-issued by the client before expiry.
This keeps all segment bytes off FastAPI (ADR-009).

## Adaptive bitrate
- Master playlist lists only qualities the user is entitled to and that exist for the song.
- hls.js starts at the lowest/standard level (`startLevel` from user preference), then adapts by measured bandwidth; the user's "data saver" setting caps `autoLevelCapping` at 64 kbps; "high quality" allows 320.
- The player reports the actual bitrate in playback events so analytics can reason about quality.

## Playback events
Separate from playback requests. The client sends batched `POST /playback/events` with idempotency keys. The API validates, rate limits and inserts in bulk; failures never interrupt audio. Valid play = ≥ 30 s played (configurable). Rollups (T22) feed trending and royalty analytics.

## Testing strategy
- Unit tests: key builders, ladder selection, state transitions, manifest generation, URL signing.
- Worker tests: run real FFmpeg on a short generated sine-wave file (`ffmpeg -f lavfi -i sine=…`), generated at test time (no binary fixtures committed).
- Integration: MinIO + Postgres via compose; full upload → READY test.
- Manual compatibility checklist for Safari, Chrome, Firefox, Android Chrome, iOS Safari (T44).
