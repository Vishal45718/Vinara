"""Unit tests for harness helpers. They need no database."""

from __future__ import annotations

import pytest
from sqlalchemy.engine import make_url

from tests.support.database import (
    admin_url,
    create_database,
    derive_test_database_url,
    drop_database,
    postgres_reachable,
)

DEV = "postgresql+psycopg://u:p@localhost:5432/sonara"


def test_derived_name_gets_test_suffix() -> None:
    assert derive_test_database_url(DEV).database == "sonara_test"


def test_derived_name_is_not_suffixed_twice() -> None:
    assert (
        derive_test_database_url(DEV.replace("/sonara", "/sonara_test")).database == "sonara_test"
    )


def test_override_wins_when_it_is_a_test_database() -> None:
    url = derive_test_database_url(DEV, "postgresql+psycopg://x:y@db:5433/other_test")
    assert (url.host, url.port, url.database) == ("db", 5433, "other_test")


def test_override_without_test_suffix_is_refused() -> None:
    with pytest.raises(RuntimeError, match="must end with"):
        derive_test_database_url(DEV, "postgresql+psycopg://x:y@db:5433/production")


def test_admin_url_targets_maintenance_database() -> None:
    assert admin_url(make_url(DEV)).database == "postgres"


def test_drop_and_create_refuse_non_test_names() -> None:
    admin = admin_url(make_url(DEV))
    with pytest.raises(RuntimeError, match="refusing"):
        drop_database(admin, "sonara")
    with pytest.raises(RuntimeError, match="refusing"):
        create_database(admin, "sonara")


def test_unreachable_server_reports_a_reason() -> None:
    ok, reason = postgres_reachable(make_url("postgresql+psycopg://u:p@127.0.0.1:1/postgres"), 1)
    assert ok is False
    assert "not reachable" in reason
    assert "127.0.0.1:1" in reason
