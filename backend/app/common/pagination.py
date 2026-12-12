"""Opaque, stable keyset cursor pagination helpers."""

from __future__ import annotations

import base64
import binascii
import json
from collections.abc import Callable, Sequence
from datetime import datetime
from typing import Any, Generic, TypeVar
from uuid import UUID

from pydantic import BaseModel

from app.core.errors import DomainError

DEFAULT_PAGE_LIMIT = 20
MAX_PAGE_LIMIT = 100

T = TypeVar("T")


class CursorPage(BaseModel, Generic[T]):
    items: list[T]
    next_cursor: str | None = None


def encode_cursor(payload: dict[str, Any]) -> str:
    """Encode a cursor dictionary into an opaque URL-safe base64 string."""
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def decode_cursor(cursor: str) -> dict[str, Any]:
    """Decode an opaque cursor string or raise 400 `invalid_cursor`."""
    if not cursor or len(cursor) > 512:
        raise _invalid_cursor()
    padding = "=" * (-len(cursor) % 4)
    try:
        raw = base64.urlsafe_b64decode((cursor + padding).encode("ascii"))
        parsed = json.loads(raw.decode("utf-8"))
    except (binascii.Error, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise _invalid_cursor() from exc
    if not isinstance(parsed, dict):
        raise _invalid_cursor()
    return parsed


def encode_timestamp_id_cursor(created_at: datetime, item_id: UUID) -> str:
    return encode_cursor({"ts": created_at.isoformat(), "id": str(item_id)})


def decode_timestamp_id_cursor(cursor: str) -> tuple[datetime, UUID]:
    data = decode_cursor(cursor)
    if set(data) != {"ts", "id"}:
        raise _invalid_cursor()
    ts_raw, id_raw = data["ts"], data["id"]
    if not isinstance(ts_raw, str) or not isinstance(id_raw, str):
        raise _invalid_cursor()
    try:
        parsed_ts = datetime.fromisoformat(ts_raw)
        parsed_id = UUID(id_raw)
    except ValueError as exc:
        raise _invalid_cursor() from exc
    if parsed_ts.tzinfo is None:
        raise _invalid_cursor()
    return parsed_ts, parsed_id


def paginate_items(
    rows: Sequence[T],
    limit: int,
    cursor_for: Callable[[T], str],
) -> tuple[list[T], str | None]:
    """Slice a `limit + 1` query result into page items and an optional `next_cursor`."""
    items = list(rows[:limit])
    if len(rows) > limit and items:
        return items, cursor_for(items[-1])
    return items, None


def _invalid_cursor() -> DomainError:
    return DomainError("Invalid pagination cursor.", code="invalid_cursor")
