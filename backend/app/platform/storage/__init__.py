"""Object storage package exports."""

from __future__ import annotations

from app.platform.storage.base import ObjectInfo, ObjectStorage, PresignedUpload
from app.platform.storage.keys import (
    image_key,
    media_master_manifest_key,
    media_prefix,
    media_variant_object_key,
    media_variant_playlist_key,
    media_variant_prefix,
    original_upload_key,
    validate_bucket_name,
    validate_codec,
    validate_content_type,
    validate_extension,
    validate_segment_filename,
    validate_storage_key,
)
from app.platform.storage.memory import InMemoryObjectStorage
from app.platform.storage.s3 import S3ObjectStorage, ensure_private_buckets

__all__ = [
    "InMemoryObjectStorage",
    "ObjectInfo",
    "ObjectStorage",
    "PresignedUpload",
    "S3ObjectStorage",
    "ensure_private_buckets",
    "image_key",
    "media_master_manifest_key",
    "media_prefix",
    "media_variant_object_key",
    "media_variant_playlist_key",
    "media_variant_prefix",
    "original_upload_key",
    "validate_bucket_name",
    "validate_codec",
    "validate_content_type",
    "validate_extension",
    "validate_segment_filename",
    "validate_storage_key",
]
