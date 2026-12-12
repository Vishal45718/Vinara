#!/bin/sh
# Idempotent bucket bootstrap for local MinIO. Buckets stay private; access is via presigned URLs.
set -eu
mc alias set local http://minio:9000 "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD"
mc mb --ignore-existing "local/${S3_BUCKET_ORIGINALS}"
mc mb --ignore-existing "local/${S3_BUCKET_MEDIA}"
mc anonymous set none "local/${S3_BUCKET_ORIGINALS}"
mc anonymous set none "local/${S3_BUCKET_MEDIA}"
echo "buckets ready (private): ${S3_BUCKET_ORIGINALS}, ${S3_BUCKET_MEDIA}"
