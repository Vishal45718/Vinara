"""Helpers for the PostgreSQL-backed test harness (importable without a database)."""

from __future__ import annotations

from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL, make_url

TEST_DB_SUFFIX = "_test"


def derive_test_database_url(database_url: str, override: str | None = None) -> URL:
    """Return the URL of the throwaway test database.

    `override` (env TEST_DATABASE_URL) wins; otherwise the dev database name gets a `_test`
    suffix. The result must end in `_test` so the harness can never drop a real database.
    """
    url = make_url(override) if override else make_url(database_url)
    if not override and not (url.database or "").endswith(TEST_DB_SUFFIX):
        url = url.set(database=f"{url.database}{TEST_DB_SUFFIX}")
    if not (url.database or "").endswith(TEST_DB_SUFFIX):
        msg = f"test database name must end with '{TEST_DB_SUFFIX}', got {url.database!r}"
        raise RuntimeError(msg)
    return url


def admin_url(url: URL) -> URL:
    """Same server, maintenance database, used to CREATE/DROP the test database."""
    return url.set(database="postgres")


def postgres_reachable(url: URL, timeout_seconds: int = 3) -> tuple[bool, str]:
    """Check connectivity; return (ok, reason-for-humans)."""
    engine = create_engine(url, connect_args={"connect_timeout": timeout_seconds})
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as exc:
        host = f"{url.host}:{url.port}"
        return False, f"PostgreSQL not reachable at {host} ({type(exc).__name__})"
    else:
        return True, "ok"
    finally:
        engine.dispose()


def create_database(admin: URL, name: str) -> None:
    _assert_test_name(name)
    engine = create_engine(admin, isolation_level="AUTOCOMMIT")
    quoted = engine.dialect.identifier_preparer.quote(name)
    try:
        with engine.connect() as conn:
            conn.execute(text(f"DROP DATABASE IF EXISTS {quoted} WITH (FORCE)"))
            conn.execute(text(f"CREATE DATABASE {quoted}"))
    finally:
        engine.dispose()


def drop_database(admin: URL, name: str) -> None:
    _assert_test_name(name)
    engine = create_engine(admin, isolation_level="AUTOCOMMIT")
    quoted = engine.dialect.identifier_preparer.quote(name)
    try:
        with engine.connect() as conn:
            conn.execute(text(f"DROP DATABASE IF EXISTS {quoted} WITH (FORCE)"))
    finally:
        engine.dispose()


def _assert_test_name(name: str) -> None:
    if not name.endswith(TEST_DB_SUFFIX):
        msg = f"refusing to touch database {name!r}: name must end with '{TEST_DB_SUFFIX}'"
        raise RuntimeError(msg)
