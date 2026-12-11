from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine
from sqlalchemy.engine import URL
from sqlalchemy.orm import Session

from alembic import command
from alembic.config import Config
from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.main import create_app
from tests.support.database import (
    admin_url,
    create_database,
    derive_test_database_url,
    drop_database,
    postgres_reachable,
)

BACKEND_DIR = Path(__file__).resolve().parent.parent
DB_FIXTURES = {"db_engine", "db_session", "db_client"}


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Tests using any database fixture get the `db` marker automatically."""
    for item in items:
        if DB_FIXTURES & set(getattr(item, "fixturenames", ())):
            item.add_marker(pytest.mark.db)


@pytest.fixture
def client() -> Iterator[TestClient]:
    app = create_app(Settings(app_env="test"))
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(scope="session")
def test_database_url() -> URL:
    return derive_test_database_url(
        get_settings().database_url, os.environ.get("TEST_DATABASE_URL")
    )


@pytest.fixture(scope="session")
def alembic_config(test_database_url: URL) -> Config:
    """Alembic config bound to the throwaway test database (never the dev database)."""
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    rendered = test_database_url.render_as_string(hide_password=False)
    cfg.set_main_option("sqlalchemy.url", rendered.replace("%", "%%"))
    return cfg


@pytest.fixture(scope="session")
def db_engine(test_database_url: URL, alembic_config: Config) -> Iterator[Engine]:
    """Fresh PostgreSQL database with all migrations applied; dropped after the session.

    Skips with an explicit reason when PostgreSQL is unreachable. With REQUIRE_DB=1 (use in CI)
    an unreachable server is a failure instead, so DB tests can never be silently skipped.
    """
    admin = admin_url(test_database_url)
    ok, reason = postgres_reachable(admin)
    if not ok:
        if os.environ.get("REQUIRE_DB") == "1":
            pytest.fail(f"REQUIRE_DB=1 but {reason}")
        pytest.skip(f"{reason}; start it with `make up` to run DB tests")

    name = test_database_url.database or ""
    create_database(admin, name)
    engine = create_engine(test_database_url, pool_pre_ping=True)
    try:
        command.upgrade(alembic_config, "head")
        yield engine
    finally:
        engine.dispose()
        drop_database(admin, name)


@pytest.fixture
def db_session(db_engine: Engine) -> Iterator[Session]:
    """Session inside an outer transaction that is rolled back after the test.

    Code under test may call `commit()`; that only releases a SAVEPOINT, so nothing persists.
    """
    connection = db_engine.connect()
    transaction = connection.begin()
    session = Session(
        bind=connection, join_transaction_mode="create_savepoint", expire_on_commit=False
    )
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


@pytest.fixture
def db_client(db_session: Session) -> Iterator[TestClient]:
    """API client whose requests use the per-test rolled-back session (nothing persists)."""
    app = create_app(Settings(app_env="test"))

    def override_get_db() -> Iterator[Session]:
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
