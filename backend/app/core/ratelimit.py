"""Redis-backed fixed-window API limits and artist upload quotas."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal, cast

from fastapi import Request
from redis import Redis
from redis.exceptions import RedisError

from app.core.config import Settings
from app.core.errors import RateLimitError, ServiceUnavailableError

_INCREMENT_SCRIPT = """
local count = redis.call('INCRBY', KEYS[1], ARGV[1])
if count == tonumber(ARGV[1]) then redis.call('EXPIRE', KEYS[1], ARGV[2]) end
local ttl = redis.call('TTL', KEYS[1])
return {count, ttl}
"""

_QUOTA_SCRIPT = """
local count = redis.call('INCRBY', KEYS[1], 1)
local bytes = redis.call('INCRBY', KEYS[2], ARGV[1])
if count == 1 then redis.call('EXPIRE', KEYS[1], ARGV[3]) end
if bytes == tonumber(ARGV[1]) then redis.call('EXPIRE', KEYS[2], ARGV[3]) end
local ttl = math.max(redis.call('TTL', KEYS[1]), redis.call('TTL', KEYS[2]))
if count > tonumber(ARGV[2]) or bytes > tonumber(ARGV[4]) then
  redis.call('DECR', KEYS[1])
  redis.call('DECRBY', KEYS[2], ARGV[1])
  return {0, ttl}
end
return {1, ttl}
"""

LimitClass = Literal["auth", "write", "search", "events"]


def _redis(request: Request) -> Redis:
    settings: Settings = request.app.state.settings
    client: Redis | None = getattr(request.app.state, "rate_limit_redis", None)
    if client is None:
        client = Redis.from_url(settings.redis_url, socket_connect_timeout=1.0)
        request.app.state.rate_limit_redis = client
    return client


def _limit_settings(settings: Settings, category: LimitClass) -> tuple[int, int]:
    return {
        "auth": (settings.auth_rate_limit_requests, settings.auth_rate_limit_window_seconds),
        "write": (
            settings.user_write_rate_limit_requests,
            settings.user_write_rate_limit_window_seconds,
        ),
        "search": (settings.search_rate_limit_requests, settings.search_rate_limit_window_seconds),
        "events": (
            settings.playback_event_rate_limit_requests,
            settings.playback_event_rate_limit_window_seconds,
        ),
    }[category]


def consume_limit(
    client: Redis,
    *,
    key: str,
    limit: int,
    window_seconds: int,
    increment: int = 1,
    now: float | None = None,
) -> int | None:
    """Atomically consume a fixed-window counter; return retry seconds if over limit."""
    timestamp = int(now if now is not None else datetime.now(UTC).timestamp())
    window = timestamp // window_seconds
    value = cast(
        list[int | bytes],
        client.eval(
            _INCREMENT_SCRIPT,
            1,
            f"sonara:limit:{key}:{window}",
            str(increment),
            str(window_seconds - timestamp % window_seconds),
        ),
    )
    count, ttl = int(value[0]), int(value[1])
    return max(1, ttl) if count > limit else None


def enforce_limit(
    request: Request,
    *,
    category: LimitClass,
    subject: str,
    fail_closed: bool,
) -> None:
    settings: Settings = request.app.state.settings
    if not settings.rate_limits_enabled:
        return
    limit, window = _limit_settings(settings, category)
    try:
        retry_after = consume_limit(
            _redis(request),
            key=f"{category}:{subject}",
            limit=limit,
            window_seconds=window,
        )
    except RedisError as exc:
        if fail_closed:
            raise ServiceUnavailableError(
                "Rate limiting is temporarily unavailable.", code="rate_limit_unavailable"
            ) from exc
        return
    if retry_after is not None:
        raise RateLimitError(
            "Too many requests. Please try again later.",
            headers={"Retry-After": str(retry_after)},
        )


def enforce_upload_quota(request: Request, artist_id: str, size_bytes: int) -> None:
    settings: Settings = request.app.state.settings
    if not settings.rate_limits_enabled:
        return
    day = datetime.now(UTC).date().isoformat()
    try:
        value = cast(
            list[int | bytes],
            _redis(request).eval(
                _QUOTA_SCRIPT,
                2,
                f"sonara:quota:uploads:{artist_id}:{day}",
                f"sonara:quota:upload_bytes:{artist_id}:{day}",
                str(size_bytes),
                str(settings.artist_daily_upload_limit),
                "86400",
                str(settings.artist_daily_upload_bytes_limit),
            ),
        )
        allowed, ttl = int(value[0]), int(value[1])
    except RedisError as exc:
        raise ServiceUnavailableError(
            "Upload quota service is temporarily unavailable.", code="quota_unavailable"
        ) from exc
    if not allowed:
        raise RateLimitError(
            "Daily artist upload quota exceeded.", headers={"Retry-After": str(max(ttl, 1))}
        )
