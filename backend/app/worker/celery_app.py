"""Celery application, base task with logging context, and DB session helper."""

from __future__ import annotations

import logging
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar, Token
from typing import Any

from celery import Celery, Task
from celery.schedules import crontab
from celery.signals import setup_logging, worker_process_init
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.errors_tracking import capture_error, initialize_error_tracking
from app.core.logging import (
    LogContextTokens,
    bind_log_context,
    configure_logging,
    reset_log_context,
    sanitize_request_id,
)
from app.db.session import get_session_factory
from app.modules.observability.service import record_processing_job
from app.worker.queues import (
    CLEANUP_ABANDONED_UPLOADS_TASK_NAME,
    QUEUE_DEFAULT,
    TASK_QUEUES,
    TASK_ROUTES,
)

logger = logging.getLogger(__name__)

_task_log_context: ContextVar[dict[str, str] | None] = ContextVar("task_log_context", default=None)

DEFAULT_SOFT_TIME_LIMIT_SECONDS = 600
DEFAULT_TIME_LIMIT_SECONDS = 660


def get_task_log_context() -> dict[str, str] | None:
    """Return active Celery task logging metadata, if executing inside a task."""
    return _task_log_context.get()


def _extract_task_request_id(task_request: Any) -> str | None:
    headers = getattr(task_request, "headers", None)
    if isinstance(headers, Mapping):
        for key, value in headers.items():
            if str(key).lower() == "x-request-id" and isinstance(value, str):
                cleaned = sanitize_request_id(value)
                if cleaned is not None:
                    return cleaned
    getter = getattr(task_request, "get", None)
    if callable(getter):
        raw = getter("x-request-id")
        if isinstance(raw, str):
            return sanitize_request_id(raw)
    return None


class SonaraTask(Task):  # type: ignore[misc]
    """Base Celery task providing structured task logging context and lifecycle hooks."""

    abstract = True
    _ctx_token: Token[dict[str, str] | None] | None = None
    _log_tokens: LogContextTokens | None = None

    def before_start(self, task_id: str, args: tuple[Any, ...], kwargs: dict[str, Any]) -> None:
        del args, kwargs
        self._ctx_token = _task_log_context.set({"task_id": task_id, "task_name": self.name})
        request_id = _extract_task_request_id(self.request)
        self._log_tokens = bind_log_context(
            request_id=request_id,
            task_id=task_id,
            task_name=self.name,
        )
        logger.info(
            "task.start name=%s task_id=%s retries=%s", self.name, task_id, self.request.retries
        )

    def after_return(
        self,
        status: str,
        retval: Any,
        task_id: str,
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
        einfo: Any,
    ) -> None:
        del retval, args, kwargs, einfo
        logger.info("task.finish name=%s task_id=%s status=%s", self.name, task_id, status)
        if self._log_tokens is not None:
            reset_log_context(self._log_tokens)
            self._log_tokens = None
        if self._ctx_token is not None:
            _task_log_context.reset(self._ctx_token)
            self._ctx_token = None

    def on_retry(
        self,
        exc: Exception,
        task_id: str,
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
        einfo: Any,
    ) -> None:
        del args, kwargs, einfo
        record_processing_job("retried")
        logger.warning(
            "task.retry name=%s task_id=%s retries=%s error=%s",
            self.name,
            task_id,
            self.request.retries,
            exc,
        )

    def on_failure(
        self,
        exc: Exception,
        task_id: str,
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
        einfo: Any,
    ) -> None:
        del args, kwargs, einfo
        settings = get_settings()
        capture_error(
            exc,
            settings=settings,
            tags={"component": "worker", "task_name": self.name or "unknown"},
        )
        logger.error("task.failure name=%s task_id=%s error=%s", self.name, task_id, exc)


@contextmanager
def task_session(session_factory: sessionmaker[Session] | None = None) -> Iterator[Session]:
    """Yield a fresh SQLAlchemy session for one task attempt; never held across retries."""
    factory = session_factory or get_session_factory()
    session = factory()
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


settings = get_settings()

celery_app = Celery(
    "sonara",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
    include=["app.worker.tasks"],
)
celery_app.conf.update(
    task_default_queue=QUEUE_DEFAULT,
    task_queues=TASK_QUEUES,
    task_routes=TASK_ROUTES,
    task_acks_late=True,  # a crashed worker must not lose a transcoding job
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,  # long FFmpeg jobs: do not hoard tasks
    task_soft_time_limit=DEFAULT_SOFT_TIME_LIMIT_SECONDS,
    task_time_limit=DEFAULT_TIME_LIMIT_SECONDS,
    broker_connection_retry_on_startup=True,
    broker_transport_options={"visibility_timeout": 3600},
    result_expires=3600,
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    beat_schedule={
        "cleanup-abandoned-uploads": {
            "task": CLEANUP_ABANDONED_UPLOADS_TASK_NAME,
            "schedule": crontab(minute=15),
        }
    },
)


def _configure_worker_logging(**_kwargs: Any) -> None:
    settings = get_settings()
    configure_logging(settings)
    initialize_error_tracking(settings)


setup_logging.connect(_configure_worker_logging)
worker_process_init.connect(_configure_worker_logging)
