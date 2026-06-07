"""HTTP routes."""
from __future__ import annotations

import hashlib
import hmac
from typing import Any

import redis
from celery.result import AsyncResult
from fastapi import APIRouter, Depends, Header, HTTPException, Request

from .. import __version__
from ..core.config import Settings, get_settings
from ..core.logging import get_logger
from ..models import ReviewRequest
from ..workers.celery_app import celery_app
from ..workers.tasks import run_review_task
from .schemas import (
    CreateReviewRequest,
    CreateReviewResponse,
    HealthResponse,
    TaskStatus,
)

log = get_logger(__name__)
router = APIRouter(prefix="/api/v1")


def _settings() -> Settings:
    return get_settings()


@router.get("/health", response_model=HealthResponse)
def health(settings: Settings = Depends(_settings)) -> HealthResponse:
    redis_ok = False
    try:
        client = redis.Redis.from_url(settings.redis_url, socket_connect_timeout=2)
        redis_ok = bool(client.ping())
    except Exception:
        redis_ok = False
    return HealthResponse(
        version=__version__,
        redis=redis_ok,
        groq_configured=bool(settings.groq_api_key),
        github_configured=bool(settings.github_token),
    )


@router.post("/reviews", response_model=CreateReviewResponse, status_code=202)
def create_review(req: CreateReviewRequest) -> CreateReviewResponse:
    request = ReviewRequest(**req.model_dump())
    async_result = run_review_task.delay(request.model_dump(mode="json"))
    log.info("api.review.queued", task_id=async_result.id, repo=req.repo_url)
    return CreateReviewResponse(task_id=async_result.id)


@router.get("/reviews/{task_id}", response_model=TaskStatus)
def get_review(task_id: str) -> TaskStatus:
    async_result: AsyncResult = celery_app.AsyncResult(task_id)
    payload: dict[str, Any] | None = None
    error: str | None = None
    if async_result.ready():
        try:
            payload = async_result.get(timeout=1.0)  # already ready
        except Exception as exc:
            error = str(exc)
    return TaskStatus(
        task_id=task_id,
        state=async_result.state,
        ready=async_result.ready(),
        result=payload,
        error=error,
    )


@router.post("/webhooks/github")
async def github_webhook(
    request: Request,
    x_github_event: str = Header(default=""),
    x_hub_signature_256: str = Header(default=""),
    settings: Settings = Depends(_settings),
) -> dict[str, Any]:
    """Optional GitHub webhook receiver: kicks off a review on PR opened / pushed."""
    body = await request.body()
    secret = settings.github_token  # for simplicity reuse PAT; swap to a dedicated webhook secret in prod
    if secret and x_hub_signature_256:
        expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, x_hub_signature_256):
            raise HTTPException(status_code=401, detail="invalid signature")
    payload = await request.json()
    if x_github_event == "pull_request" and payload.get("action") in ("opened", "synchronize", "reopened"):
        pr = payload["pull_request"]
        repo_url = payload["repository"]["clone_url"]
        branch = pr["head"]["ref"]
        request_obj = ReviewRequest(repo_url=repo_url, branch=branch, auto_fix=False, open_pr=False, incremental=True)
        async_result = run_review_task.delay(request_obj.model_dump(mode="json"))
        return {"task_id": async_result.id, "branch": branch}
    return {"ignored": True, "event": x_github_event}
