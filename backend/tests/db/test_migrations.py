from __future__ import annotations

from sqlalchemy import Engine, inspect

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory


def _current_heads(engine: Engine) -> set[str]:
    with engine.connect() as conn:
        return set(MigrationContext.configure(conn).get_current_heads())


def test_history_has_at_most_one_head(alembic_config: Config) -> None:
    heads = ScriptDirectory.from_config(alembic_config).get_heads()
    assert len(heads) <= 1, f"multiple Alembic heads: {heads}"


def test_database_is_at_head_after_fixture_upgrade(
    db_engine: Engine, alembic_config: Config
) -> None:
    expected = set(ScriptDirectory.from_config(alembic_config).get_heads())
    assert _current_heads(db_engine) == expected


def test_downgrade_base_then_upgrade_head_round_trips(
    db_engine: Engine, alembic_config: Config
) -> None:
    expected = set(ScriptDirectory.from_config(alembic_config).get_heads())
    command.downgrade(alembic_config, "base")
    assert _current_heads(db_engine) == set()
    leftover = set(inspect(db_engine).get_table_names()) - {"alembic_version"}
    assert leftover == set(), f"downgrade left tables behind: {leftover}"
    command.upgrade(alembic_config, "head")
    assert _current_heads(db_engine) == expected
    assert "songs" in inspect(db_engine).get_table_names()


def test_models_match_migrations(
    db_engine: Engine,
    alembic_config: Config,
) -> None:
    """Fails when a model changes without a migration (same check as `alembic check`)."""
    command.check(alembic_config)
