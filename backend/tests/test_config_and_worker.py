from __future__ import annotations

from app.core.config import Settings
from app.worker.tasks import ping


def test_cors_origins_parsed_from_comma_separated_string() -> None:
    settings = Settings(cors_origins="http://a.test, http://b.test")  # type: ignore[arg-type]
    assert settings.cors_origins == ["http://a.test", "http://b.test"]


def test_production_disables_docs() -> None:
    from app.main import create_app

    app = create_app(
        Settings(
            app_env="production",
            jwt_secret_key="non-placeholder-test-secret-32-bytes",
            stream_signing_secret="non-placeholder-stream-secret-32-bytes",
        )
    )
    assert app.docs_url is None
    assert app.openapi_url is None


def test_ping_task_runs_locally() -> None:
    assert ping() == "pong"
