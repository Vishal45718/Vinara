"""Unit tests for opaque cursor pagination helpers."""

from __future__ import annotations

import base64
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from app.common.pagination import (
    decode_cursor,
    decode_timestamp_id_cursor,
    encode_cursor,
    encode_timestamp_id_cursor,
    paginate_items,
)
from app.core.errors import DomainError


def test_timestamp_id_cursor_round_trip() -> None:
    ts = datetime(2026, 12, 12, 8, 30, 0, 123456, tzinfo=UTC)
    item_id = uuid4()
    token = encode_timestamp_id_cursor(ts, item_id)
    decoded_ts, decoded_id = decode_timestamp_id_cursor(token)
    assert decoded_ts == ts
    assert decoded_id == item_id


def test_paginate_items_returns_next_cursor_only_when_more_rows_exist() -> None:
    items, next_cursor = paginate_items(["a", "b", "c"], 2, lambda x: f"cur:{x}")
    assert items == ["a", "b"]
    assert next_cursor == "cur:b"

    exact_items, exact_cursor = paginate_items(["a", "b"], 2, lambda x: f"cur:{x}")
    assert exact_items == ["a", "b"]
    assert exact_cursor is None

    empty_items, empty_cursor = paginate_items([], 2, lambda x: f"cur:{x}")
    assert empty_items == []
    assert empty_cursor is None


@pytest.mark.parametrize(
    "bad_cursor",
    [
        "",
        "not-base64!!!",
        "a" * 513,
        base64.urlsafe_b64encode(b"[]").decode("ascii").rstrip("="),
        base64.urlsafe_b64encode(b"not-json").decode("ascii").rstrip("="),
        encode_cursor({"ts": "2026-12-12T00:00:00Z"}),
        encode_cursor({"ts": "2026-12-12T00:00:00", "id": str(uuid4())}),  # naive timestamp
        encode_cursor({"ts": "not-a-date", "id": str(uuid4())}),
        encode_cursor({"ts": "2026-12-12T00:00:00Z", "id": "not-a-uuid"}),
        encode_cursor({"ts": "2026-12-12T00:00:00Z", "id": str(uuid4()), "extra": 1}),
    ],
)
def test_invalid_cursor_raises_400_domain_error(bad_cursor: str) -> None:
    with pytest.raises(DomainError) as exc_info:
        if bad_cursor in {"", "not-base64!!!", "a" * 513}:
            decode_cursor(bad_cursor)
        else:
            decode_timestamp_id_cursor(bad_cursor)
    assert exc_info.value.status_code == 400
    assert exc_info.value.code == "invalid_cursor"
