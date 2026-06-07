"""Centralised configuration loader.

- Loads `.env` and `config/default.yaml`.
- Overlays environment variables (which always win).
- Exposes a singleton `Settings` Pydantic model used by the rest of the codebase.
"""
from __future__ import annotations

import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


_ENV_VAR_PATTERN = re.compile(r"\$\{([A-Z0-9_]+)(?::-(.*?))?\}")


def _expand_env(value: Any) -> Any:
    """Expand ${VAR:-default} placeholders inside YAML strings."""
    if isinstance(value, str):
        def repl(match: re.Match[str]) -> str:
            var, default = match.group(1), match.group(2)
            return os.environ.get(var, default if default is not None else "")
        return _ENV_VAR_PATTERN.sub(repl, value)
    if isinstance(value, dict):
        return {k: _expand_env(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_expand_env(v) for v in value]
    return value


class GroqConfig(BaseModel):
    model: str = "llama-3.3-70b-versatile"
    fix_model: str = "qwen2.5-coder-32b"
    base_url: str = "https://api.groq.com/openai/v1"
    max_tokens: int = 4096
    temperature: float = 0.1
    request_timeout_s: int = 60
    max_retries: int = 5
    rate_limit_rpm: int = 60


class PipelineConfig(BaseModel):
    max_concurrent_files: int = 4
    chunk_tokens: int = 2500
    chunk_overlap_tokens: int = 200
    max_file_bytes: int = 200_000
    confidence_threshold: float = 0.7
    rollback_on_test_failure: bool = True
    human_approval_mode: bool = False
    incremental_review: bool = True
    skip_globs: list[str] = Field(default_factory=list)


class ReviewConfig(BaseModel):
    categories: list[str] = Field(default_factory=list)
    severity_weights: dict[str, float] = Field(
        default_factory=lambda: {"CRITICAL": 10, "HIGH": 6, "MEDIUM": 3, "LOW": 1, "INFO": 0.2}
    )


class BuildConfig(BaseModel):
    maven_cmd: str = "mvn -B -ntp -q"
    gradle_cmd: str = "./gradlew --no-daemon -q"
    test_timeout_s: int = 1800
    fail_fast: bool = True


class GitConfig(BaseModel):
    bot_branch_prefix: str = "ai-review/"
    commit_message_template: str = "chore(ai-review): apply automated fixes [skip ci]"
    pr_title_template: str = "🤖 AI Code Review: {repo} ({sha_short})"


class NotificationsConfig(BaseModel):
    email_template: str = "templates/email_report.html"
    slack_enabled: bool = True
    jira_enabled: bool = False
    sonarqube_enabled: bool = False


class Settings(BaseSettings):
    """Top-level settings, loaded from environment + YAML."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # --- secrets / env-only ---
    groq_api_key: str = Field("", alias="GROQ_API_KEY")
    github_token: str = Field("", alias="GITHUB_TOKEN")
    github_default_branch: str = Field("main", alias="GITHUB_DEFAULT_BRANCH")
    github_bot_name: str = Field("ai-review-bot", alias="GITHUB_BOT_NAME")
    github_bot_email: str = Field("ai-review-bot@example.com", alias="GITHUB_BOT_EMAIL")

    redis_url: str = Field("redis://localhost:6379/0", alias="REDIS_URL")
    celery_broker_url: str = Field("redis://localhost:6379/0", alias="CELERY_BROKER_URL")
    celery_result_backend: str = Field("redis://localhost:6379/1", alias="CELERY_RESULT_BACKEND")

    smtp_host: str = Field("", alias="SMTP_HOST")
    smtp_port: int = Field(587, alias="SMTP_PORT")
    smtp_user: str = Field("", alias="SMTP_USER")
    smtp_password: str = Field("", alias="SMTP_PASSWORD")
    smtp_use_tls: bool = Field(True, alias="SMTP_USE_TLS")
    smtp_from: str = Field("", alias="SMTP_FROM")

    slack_webhook_url: str = Field("", alias="SLACK_WEBHOOK_URL")
    jira_url: str = Field("", alias="JIRA_URL")
    jira_user: str = Field("", alias="JIRA_USER")
    jira_token: str = Field("", alias="JIRA_TOKEN")
    jira_project: str = Field("", alias="JIRA_PROJECT")
    sonarqube_url: str = Field("", alias="SONARQUBE_URL")
    sonarqube_token: str = Field("", alias="SONARQUBE_TOKEN")

    work_dir: str = Field("./.workdir", alias="WORK_DIR")
    audit_log_path: str = Field("./audit.log", alias="AUDIT_LOG_PATH")
    log_level: str = Field("INFO", alias="LOG_LEVEL")
    prometheus_port: int = Field(9090, alias="PROMETHEUS_PORT")

    # --- yaml-merged sections ---
    groq: GroqConfig = Field(default_factory=GroqConfig)
    pipeline: PipelineConfig = Field(default_factory=PipelineConfig)
    review: ReviewConfig = Field(default_factory=ReviewConfig)
    build: BuildConfig = Field(default_factory=BuildConfig)
    git: GitConfig = Field(default_factory=GitConfig)
    notifications: NotificationsConfig = Field(default_factory=NotificationsConfig)


def _load_yaml_config(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as fh:
        raw = yaml.safe_load(fh) or {}
    return _expand_env(raw)


@lru_cache(maxsize=1)
def get_settings(config_path: str | None = None) -> Settings:
    """Return a cached Settings instance built from YAML + env."""
    load_dotenv(override=False)
    yaml_path = Path(config_path or os.environ.get("BOT_CONFIG", "config/default.yaml"))
    yaml_cfg = _load_yaml_config(yaml_path)

    # Build settings via env first, then overlay YAML sections (env still wins for top-level secrets).
    settings = Settings()
    for section_name in ("groq", "pipeline", "review", "build", "git", "notifications"):
        if section_name in yaml_cfg:
            current = getattr(settings, section_name).model_dump()
            current.update(yaml_cfg[section_name])
            model_cls = type(getattr(settings, section_name))
            setattr(settings, section_name, model_cls(**current))
    return settings
