"""Application settings, loaded from environment variables (see /.env.example)."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_PLACEHOLDER_JWT_SECRET = "change-me-local-only-placeholder"  # noqa: S105
_PLACEHOLDER_STREAM_SECRET = "change-me-stream-secret-local-only"  # noqa: S105


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=("../.env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Sonara API"
    app_version: str = "0.1.0"
    app_env: Literal["local", "test", "staging", "production"] = "local"
    jwt_secret_key: str = _PLACEHOLDER_JWT_SECRET
    jwt_previous_secret_keys: list[str] = Field(default_factory=list)
    log_level: str = "INFO"
    log_format: Literal["console", "json"] = "console"
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])

    database_url: str = "postgresql+psycopg://sonara:change-me-local-only@localhost:5432/sonara"
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/1"
    celery_result_backend: str = "redis://localhost:6379/2"

    s3_endpoint_url: str = "http://localhost:9000"
    s3_public_endpoint_url: str = "http://localhost:9000"
    s3_region: str = "us-east-1"
    s3_access_key_id: str = ""
    s3_secret_access_key: str = ""
    s3_bucket_originals: str = "sonara-originals"
    s3_bucket_media: str = "sonara-media"
    s3_presign_upload_ttl_seconds: int = 900
    s3_force_path_style: bool = True
    upload_max_size_bytes: int = 200 * 1024 * 1024
    abandoned_upload_ttl_hours: int = Field(default=24, ge=1)
    transcode_aac_bitrates_kbps: list[int] = Field(default_factory=lambda: [64, 128, 320])
    transcode_timeout_seconds: float = 300.0
    cdn_base_url: str = "http://localhost:9080"
    stream_signing_secret: str = _PLACEHOLDER_STREAM_SECRET
    stream_previous_signing_secrets: list[str] = Field(default_factory=list)
    stream_url_ttl_seconds: int = Field(default=300, ge=1)
    streaming_free_max_quality_kbps: int = Field(default=128, ge=1)
    streaming_premium_max_quality_kbps: int = Field(default=320, ge=1)
    search_backend: Literal["postgres"] = "postgres"

    healthcheck_timeout_seconds: float = Field(default=2.0, ge=1.0, le=30.0)
    metrics_enabled: bool = True
    metrics_bearer_token: str = ""
    metrics_allow_public: bool = False

    rate_limits_enabled: bool = True
    auth_rate_limit_requests: int = Field(default=10, ge=1)
    auth_rate_limit_window_seconds: int = Field(default=60, ge=1)
    user_write_rate_limit_requests: int = Field(default=60, ge=1)
    user_write_rate_limit_window_seconds: int = Field(default=60, ge=1)
    search_rate_limit_requests: int = Field(default=60, ge=1)
    search_rate_limit_window_seconds: int = Field(default=60, ge=1)
    playback_event_rate_limit_requests: int = Field(default=60, ge=1)
    playback_event_rate_limit_window_seconds: int = Field(default=60, ge=1)
    artist_daily_upload_limit: int = Field(default=10, ge=1)
    artist_daily_upload_bytes_limit: int = Field(default=1024 * 1024 * 1024, ge=1)

    @model_validator(mode="after")
    def _disable_rate_limits_in_tests_unless_requested(self) -> Settings:
        if self.app_env == "test" and "rate_limits_enabled" not in self.model_fields_set:
            self.rate_limits_enabled = False
        return self

    error_tracking_enabled: bool = True
    sentry_dsn: str = ""

    @field_validator(
        "cors_origins", "jwt_previous_secret_keys", "stream_previous_signing_secrets", mode="before"
    )
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @field_validator("transcode_aac_bitrates_kbps", mode="before")
    @classmethod
    def _split_bitrates(cls, value: object) -> object:
        if isinstance(value, str):
            return [int(item.strip()) for item in value.split(",") if item.strip()]
        return value

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def jwt_verification_keys(self) -> tuple[str, ...]:
        """Primary JWT signing key followed by any active previous keys for rotation."""
        return tuple(dict.fromkeys([self.jwt_secret_key, *self.jwt_previous_secret_keys]))

    @property
    def stream_verification_secrets(self) -> tuple[str, ...]:
        """Primary stream signing secret followed by any active previous secrets for rotation."""
        return tuple(
            dict.fromkeys([self.stream_signing_secret, *self.stream_previous_signing_secrets])
        )

    def validate_security_settings(self) -> None:
        if self.app_env not in {"local", "test"} and self.jwt_secret_key == _PLACEHOLDER_JWT_SECRET:
            raise ValueError("JWT_SECRET_KEY must be set outside local and test environments.")
        if self.app_env not in {"local", "test"} and len(self.jwt_secret_key.encode()) < 32:
            raise ValueError(
                "JWT_SECRET_KEY must contain at least 32 bytes outside local and test."
            )
        for key in self.jwt_previous_secret_keys:
            if self.app_env not in {"local", "test"} and key == _PLACEHOLDER_JWT_SECRET:
                raise ValueError(
                    "JWT_PREVIOUS_SECRET_KEYS must not contain placeholder values "
                    "outside local and test."
                )
            if self.app_env not in {"local", "test"} and len(key.encode()) < 32:
                raise ValueError(
                    "Each key in JWT_PREVIOUS_SECRET_KEYS must contain at least 32 bytes "
                    "outside local and test."
                )
        if (
            self.app_env not in {"local", "test"}
            and self.stream_signing_secret == _PLACEHOLDER_STREAM_SECRET
        ):
            raise ValueError(
                "STREAM_SIGNING_SECRET must be set outside local and test environments."
            )
        if self.app_env not in {"local", "test"} and len(self.stream_signing_secret.encode()) < 32:
            raise ValueError(
                "STREAM_SIGNING_SECRET must contain at least 32 bytes outside local and test."
            )
        for secret in self.stream_previous_signing_secrets:
            if self.app_env not in {"local", "test"} and secret == _PLACEHOLDER_STREAM_SECRET:
                raise ValueError(
                    "STREAM_PREVIOUS_SIGNING_SECRETS must not contain placeholder values "
                    "outside local and test."
                )
            if self.app_env not in {"local", "test"} and len(secret.encode()) < 32:
                raise ValueError(
                    "Each secret in STREAM_PREVIOUS_SIGNING_SECRETS must contain at least 32 bytes "
                    "outside local and test."
                )


@lru_cache
def get_settings() -> Settings:
    return Settings()
