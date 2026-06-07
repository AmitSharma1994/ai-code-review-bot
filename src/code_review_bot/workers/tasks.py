"""Celery tasks. Wraps the async pipeline in a sync entrypoint with retries."""
from __future__ import annotations

from typing import Any

from celery import Task

from ..core.logging import get_logger
from ..models import ReviewRequest
from ..orchestrator import run_pipeline_sync
from .celery_app import celery_app

log = get_logger(__name__)


class _BaseTask(Task):
    autoretry_for = (Exception,)
    retry_kwargs = {"max_retries": 2, "countdown": 30}
    retry_backoff = True
    retry_jitter = True


@celery_app.task(bind=True, base=_BaseTask, name="code_review_bot.workers.tasks.run_review_task")
def run_review_task(self: Task, request_dict: dict[str, Any]) -> dict[str, Any]:
    log.info("worker.review.start", request=request_dict, attempt=self.request.retries + 1)
    request = ReviewRequest(**request_dict)
    result = run_pipeline_sync(request)
    out = result.model_dump(mode="json")
    log.info(
        "worker.review.done",
        success=result.success, repo=result.repo, issues=result.issue_count,
        fixed=result.fixed_count, pr=result.pr_url,
    )
    return out
