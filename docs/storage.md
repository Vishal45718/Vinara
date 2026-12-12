# Object Storage (`app.platform.storage`)

Sonara stores audio originals, transcoded HLS renditions, and cover/avatar images in S3-compatible object storage (MinIO locally, AWS S3 or compatible providers in production; see ADR-005, ADR-006, and ADR-007).

## Buckets and privacy
- **`sonara-originals`** (`S3_BUCKET_ORIGINALS`): private bucket holding raw uploaded audio at `originals/{song_id}/v{version}/source.{ext}`. Direct anonymous reads are disabled; clients upload only with short-lived presigned `PUT` URLs.
- **`sonara-media`** (`S3_BUCKET_MEDIA`): private bucket holding HLS master/variant playlists, fMP4 init/segment files (`media/{song_id}/v{version}/{codec}/...`), and images (`images/{artists|albums}/{id}/{content_hash}.{ext}`).
- `infra/minio-init.sh` creates both buckets idempotently and applies `mc anonymous set none` so neither bucket exposes anonymous public access. `ensure_private_buckets` in `app/platform/storage/s3.py` performs the equivalent bootstrap and privacy check via `boto3` (`PutPublicAccessBlock` when supported, plus deleting any bucket policy).

## Key builders (`app/platform/storage/keys.py`)
All object keys are generated server-side by pure functions and validated with `validate_storage_key` before any storage operation:
- Relative forward-slash paths only (1–1024 chars).
- Rejects leading/trailing `/`, `\\`, empty segments (`//`), `.` / `..` traversal segments, whitespace, and control characters.
- `original_upload_key(song_id, version, ext)` -> `originals/{song_id}/v{version}/source.{ext}`
- `media_master_manifest_key(song_id, version, codec="aac")` -> `media/{song_id}/v{version}/{codec}/master.m3u8`
- `media_variant_playlist_key(song_id, version, bitrate_kbps, codec="aac")` -> `media/{song_id}/v{version}/{codec}/{bitrate_kbps}k/index.m3u8`
- `media_variant_object_key(song_id, version, bitrate_kbps, filename, codec="aac")` -> `media/{song_id}/v{version}/{codec}/{bitrate_kbps}k/{filename}`
- `image_key(kind, entity_id, content_hash, ext="jpg")` -> `images/{artists|albums}/{entity_id}/{content_hash}.{ext}`

## Presigning and endpoints
- `S3ObjectStorage` uses two `boto3` S3 clients configured with SigV4 (`signature_version="s3v4"`) and `s3.addressing_style` (`"path"` when `S3_FORCE_PATH_STYLE=true`, `"virtual"` otherwise):
  - **Internal client (`S3_ENDPOINT_URL`)**: used by API/workers for `head`, `download_to_path`, `upload_from_path`, and `ensure_buckets`.
  - **Presign client (`S3_PUBLIC_ENDPOINT_URL`)**: used by `presign_upload` and `presign_download` so the signed `Host` header matches the URL clients/browsers reach directly.
- `presign_upload` signs both `Content-Type` and `Content-Length` (`max_size_bytes`) on `PutObject` so uploads with mismatched content type or byte length are rejected at storage.
- **Single-PUT vs multipart threshold:** S3/MinIO allows up to 5 GiB per single `PUT` request, whereas Sonara's maximum audio upload (`UPLOAD_MAX_SIZE_BYTES`) is 200 MiB (`209,715,200` bytes). All valid uploads therefore use a single presigned `PUT`; multipart upload is not implemented unless the max upload limit is raised above single-PUT limits.
- Credentials come strictly from environment settings (`S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`) or the standard AWS IAM/environment credential chain when left blank.

## Testing
- **Unit / API tests:** inject `InMemoryObjectStorage` (via `app.dependency_overrides[get_object_storage]`), which implements the full `ObjectStorage` protocol in memory with identical key/bucket validation.
- **MinIO integration tests (`pytest -m storage`):** `backend/tests/platform/test_storage_minio.py` exercises bucket bootstrap, private bucket denial (`403`), presigned `PUT` -> `head` -> presigned `GET` round-trips, `upload_from_path`, and `download_to_path` against MinIO. Tests skip with an explicit reason when MinIO is unreachable unless `REQUIRE_STORAGE=1` is set.
