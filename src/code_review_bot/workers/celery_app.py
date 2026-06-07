"""Celery application factory."""
from __future__ import annotations

from celery import Celery

from ..core.config import get_settings
from ..core.logging import configure_logging


def make_celery() -> Celery:
    settings = get_settings()
    configure_logging(level=settings.log_level, json_logs=True)
    app = Celery(
        "code_review_bot",
        broker=settings.celery_broker_url,
        backend=settings.celery_result_backend,
        include=["code_review_bot.workers.tasks"],
    )
    app.conf.update(
        task_serializer="json",
        accept_content=["json"],
        result_serializer="json",
        timezone="UTC",
        enable_utc=True,
        task_acks_late=True,
        task_reject_on_worker_lost=True,
        worker_prefetch_multiplier=1,
        task_default_queue="reviews",
        task_routes={
            "code_review_bot.workers.tasks.run_review_task": {"queue": "reviews"},
        },
        task_time_limit=60 * 60 * 2,        # 2 hours hard limit
        task_soft_time_limit=60 * 60,       # 1 hour soft limit
        broker_connection_retry_on_startup=True,
    )
    return app


celery_app = make_celery()
