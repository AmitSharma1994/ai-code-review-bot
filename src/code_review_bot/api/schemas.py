"""Pydantic schemas for the HTTP layer."""
from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field, HttpUrl


class CreateReviewRequest(BaseModel):
    repo_url: str = Field(..., description="Git URL (https) of a Java project")
    branch: str = "main"
    auto_fix: bool = True
    open_pr: bool = True
    notify_emails: list[str] = Field(default_factory=list)
    incremental: bool = True
    base_sha: Optional[str] = None
    human_approval: bool = False


class CreateReviewResponse(BaseModel):
    task_id: str
    status: str = "queued"


class TaskStatus(BaseModel):
    task_id: str
    state: str
    ready: bool
    result: dict | None = None
    error: str | None = None


class HealthResponse(BaseModel):
    status: str = "ok"
    version: str
    redis: bool
    groq_configured: bool
    github_configured: bool
