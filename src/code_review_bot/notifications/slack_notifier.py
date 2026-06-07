"""Slack incoming-webhook notifier."""
from __future__ import annotations

import httpx

from ..core.config import Settings
from ..core.logging import get_logger
from ..models import ReviewResult

log = get_logger(__name__)


class SlackNotifier:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def is_configured(self) -> bool:
        return bool(self.settings.slack_webhook_url and self.settings.notifications.slack_enabled)

    def post_review(self, result: ReviewResult) -> None:
        if not self.is_configured():
            return
        risk = result.risk.overall_risk if result.risk else "N/A"
        text = (
            f"*🤖 AI Code Review — {result.repo}*\n"
            f"• Files reviewed: *{len(result.file_reviews)}*\n"
            f"• Issues: *{result.issue_count}* (fixed *{result.fixed_count}*)\n"
            f"• Risk: *{risk}*"
        )
        if result.pr_url:
            text += f"\n• PR: {result.pr_url}"
        try:
            with httpx.Client(timeout=10) as client:
                client.post(self.settings.slack_webhook_url, json={"text": text}).raise_for_status()
            log.info("slack.posted")
        except httpx.HTTPError as exc:
            log.warning("slack.failed", error=str(exc))
