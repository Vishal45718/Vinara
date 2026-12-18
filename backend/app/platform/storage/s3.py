"""S3 / MinIO implementation of `ObjectStorage` and private bucket bootstrap."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import boto3
from botocore.client import BaseClient
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.core.config import Settings
from app.core.errors import NotFoundError, StorageError
from app.platform.storage.base import ObjectInfo, PresignedUpload
from app.platform.storage.keys import (
    validate_bucket_name,
    validate_content_type,
    validate_storage_key,
)

_NOT_FOUND_CODES = {"404", "NoSuchKey", "NotFound", "NoSuchBucket"}
_ALREADY_EXISTS_CODES = {"BucketAlreadyOwnedByYou", "BucketAlreadyExists"}
_UNSUPPORTED_PUBLIC_ACCESS_BLOCK_CODES = {"NotImplemented", "MethodNotAllowed"}


def _build_s3_client(
    *,
    endpoint_url: str | None,
    region: str,
    access_key_id: str,
    secret_access_key: str,
    force_path_style: bool,
    timeout_seconds: float | None = None,
) -> BaseClient:
    addressing_style = "path" if force_path_style else "virtual"
    config = Config(
        signature_version="s3v4",
        s3={"addressing_style": addressing_style},
        **(
            {
                "connect_timeout": timeout_seconds,
                "read_timeout": timeout_seconds,
                "retries": {"max_attempts": 0},
            }
            if timeout_seconds is not None
            else {}
        ),
    )
    kwargs: dict[str, Any] = {
        "region_name": region,
        "config": config,
    }
    if endpoint_url:
        kwargs["endpoint_url"] = endpoint_url
    if access_key_id and secret_access_key:
        kwargs["aws_access_key_id"] = access_key_id
        kwargs["aws_secret_access_key"] = secret_access_key
    return boto3.client("s3", **kwargs)


def _error_code(exc: ClientError) -> str:
    code = exc.response.get("Error", {}).get("Code")
    if isinstance(code, str) and code:
        return code
    status = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
    return str(status) if status is not None else ""


def ensure_private_buckets(
    client: BaseClient,
    buckets: Sequence[str],
    *,
    region: str = "us-east-1",
) -> None:
    """Create missing buckets idempotently and ensure public access remains disabled."""
    for raw_bucket in buckets:
        bucket = validate_bucket_name(raw_bucket)
        try:
            client.head_bucket(Bucket=bucket)
        except ClientError as exc:
            if _error_code(exc) not in _NOT_FOUND_CODES:
                raise StorageError("Failed to inspect object storage bucket.") from exc
            create_kwargs: dict[str, Any] = {"Bucket": bucket}
            if region and region != "us-east-1":
                create_kwargs["CreateBucketConfiguration"] = {"LocationConstraint": region}
            try:
                client.create_bucket(**create_kwargs)
            except ClientError as create_exc:
                if _error_code(create_exc) not in _ALREADY_EXISTS_CODES:
                    raise StorageError("Failed to create object storage bucket.") from create_exc
            except BotoCoreError as create_exc:
                raise StorageError("Failed to create object storage bucket.") from create_exc
        except BotoCoreError as exc:
            raise StorageError("Failed to inspect object storage bucket.") from exc

        _enforce_private_bucket(client, bucket)


def _enforce_private_bucket(client: BaseClient, bucket: str) -> None:
    try:
        client.put_public_access_block(
            Bucket=bucket,
            PublicAccessBlockConfiguration={
                "BlockPublicAcls": True,
                "IgnorePublicAcls": True,
                "BlockPublicPolicy": True,
                "RestrictPublicBuckets": True,
            },
        )
    except ClientError as exc:
        if _error_code(exc) not in _UNSUPPORTED_PUBLIC_ACCESS_BLOCK_CODES:
            raise StorageError("Failed to enforce private bucket access block.") from exc
    except BotoCoreError as exc:
        raise StorageError("Failed to enforce private bucket access block.") from exc

    try:
        client.delete_bucket_policy(Bucket=bucket)
    except ClientError as exc:
        if _error_code(exc) not in _NOT_FOUND_CODES | _UNSUPPORTED_PUBLIC_ACCESS_BLOCK_CODES:
            raise StorageError("Failed to clear public bucket policy.") from exc
    except BotoCoreError as exc:
        raise StorageError("Failed to clear public bucket policy.") from exc


class S3ObjectStorage:
    """Boto3 S3/MinIO storage adapter using separate internal and public presign endpoints."""

    def __init__(
        self,
        *,
        internal_client: BaseClient,
        presign_client: BaseClient,
        health_client: BaseClient | None = None,
        region: str = "us-east-1",
    ) -> None:
        self._client = internal_client
        self._presign_client = presign_client
        self._health_client = health_client or internal_client
        self._region = region

    @classmethod
    def from_settings(cls, settings: Settings) -> S3ObjectStorage:
        internal_endpoint = settings.s3_endpoint_url.strip() or None
        public_endpoint = settings.s3_public_endpoint_url.strip() or internal_endpoint
        internal_client = _build_s3_client(
            endpoint_url=internal_endpoint,
            region=settings.s3_region,
            access_key_id=settings.s3_access_key_id,
            secret_access_key=settings.s3_secret_access_key,
            force_path_style=settings.s3_force_path_style,
        )
        presign_client = _build_s3_client(
            endpoint_url=public_endpoint,
            region=settings.s3_region,
            access_key_id=settings.s3_access_key_id,
            secret_access_key=settings.s3_secret_access_key,
            force_path_style=settings.s3_force_path_style,
        )
        health_client = _build_s3_client(
            endpoint_url=internal_endpoint,
            region=settings.s3_region,
            access_key_id=settings.s3_access_key_id,
            secret_access_key=settings.s3_secret_access_key,
            force_path_style=settings.s3_force_path_style,
            timeout_seconds=settings.healthcheck_timeout_seconds,
        )
        return cls(
            internal_client=internal_client,
            presign_client=presign_client,
            health_client=health_client,
            region=settings.s3_region,
        )

    def check_bucket(self, *, bucket: str) -> None:
        safe_bucket = validate_bucket_name(bucket)
        try:
            self._health_client.head_bucket(Bucket=safe_bucket)
        except (ClientError, BotoCoreError) as exc:
            raise StorageError("Failed to check object storage bucket availability.") from exc

    def ensure_buckets(self, buckets: Sequence[str]) -> None:
        ensure_private_buckets(self._client, buckets, region=self._region)

    def presign_upload(
        self, *, bucket: str, key: str, content_type: str, max_size_bytes: int, expires_in: int
    ) -> PresignedUpload:
        safe_bucket = validate_bucket_name(bucket)
        safe_key = validate_storage_key(key)
        clean_type = validate_content_type(content_type)
        if max_size_bytes <= 0:
            raise ValueError("max_size_bytes must be positive.")
        if expires_in <= 0:
            raise ValueError("expires_in must be positive.")

        try:
            url = self._presign_client.generate_presigned_url(
                "put_object",
                Params={
                    "Bucket": safe_bucket,
                    "Key": safe_key,
                    "ContentType": clean_type,
                    "ContentLength": max_size_bytes,
                },
                ExpiresIn=expires_in,
                HttpMethod="PUT",
            )
        except (ClientError, BotoCoreError) as exc:
            raise StorageError("Failed to generate presigned upload URL.") from exc

        return PresignedUpload(
            url=str(url),
            method="PUT",
            headers={"Content-Type": clean_type},
            key=safe_key,
            expires_in_seconds=expires_in,
        )

    def presign_download(self, *, bucket: str, key: str, expires_in: int) -> str:
        safe_bucket = validate_bucket_name(bucket)
        safe_key = validate_storage_key(key)
        if expires_in <= 0:
            raise ValueError("expires_in must be positive.")
        try:
            url = self._presign_client.generate_presigned_url(
                "get_object",
                Params={"Bucket": safe_bucket, "Key": safe_key},
                ExpiresIn=expires_in,
                HttpMethod="GET",
            )
        except (ClientError, BotoCoreError) as exc:
            raise StorageError("Failed to generate presigned download URL.") from exc
        return str(url)

    def head(self, *, bucket: str, key: str) -> ObjectInfo | None:
        safe_bucket = validate_bucket_name(bucket)
        safe_key = validate_storage_key(key)
        try:
            response = self._client.head_object(Bucket=safe_bucket, Key=safe_key)
        except ClientError as exc:
            if _error_code(exc) in _NOT_FOUND_CODES:
                return None
            raise StorageError("Failed to inspect object metadata.") from exc
        except BotoCoreError as exc:
            raise StorageError("Failed to inspect object metadata.") from exc

        etag = response.get("ETag")
        if isinstance(etag, str):
            etag = etag.strip('"')
        return ObjectInfo(
            key=safe_key,
            size_bytes=int(response["ContentLength"]),
            content_type=response.get("ContentType"),
            etag=etag if isinstance(etag, str) else None,
        )

    def download_to_path(self, *, bucket: str, key: str, path: str) -> None:
        safe_bucket = validate_bucket_name(bucket)
        safe_key = validate_storage_key(key)
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            self._client.download_file(safe_bucket, safe_key, str(target))
        except ClientError as exc:
            if _error_code(exc) in _NOT_FOUND_CODES:
                raise NotFoundError(
                    "Storage object not found.", code="storage_object_not_found"
                ) from exc
            raise StorageError("Failed to download object from storage.") from exc
        except BotoCoreError as exc:
            raise StorageError("Failed to download object from storage.") from exc

    def upload_from_path(
        self, *, bucket: str, key: str, path: str, content_type: str, cache_control: str | None
    ) -> None:
        safe_bucket = validate_bucket_name(bucket)
        safe_key = validate_storage_key(key)
        clean_type = validate_content_type(content_type)
        extra_args: dict[str, str] = {"ContentType": clean_type}
        if cache_control:
            extra_args["CacheControl"] = cache_control
        try:
            self._client.upload_file(str(Path(path)), safe_bucket, safe_key, ExtraArgs=extra_args)
        except (ClientError, BotoCoreError) as exc:
            raise StorageError("Failed to upload object to storage.") from exc

    def delete(self, *, bucket: str, key: str) -> None:
        safe_bucket = validate_bucket_name(bucket)
        safe_key = validate_storage_key(key)
        try:
            self._client.delete_object(Bucket=safe_bucket, Key=safe_key)
        except (ClientError, BotoCoreError) as exc:
            raise StorageError("Failed to delete object from storage.") from exc
