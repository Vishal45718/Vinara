"""Celery tasks. Only a smoke-test task exists until T14-T17 add processing tasks."""

from __future__ import annotations

from app.worker.celery_app import celery_app


@celery_app.task(name="system.ping")
def ping() -> str:
    return "pong"
