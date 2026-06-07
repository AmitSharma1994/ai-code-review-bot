"""Best-effort Jira ticket creation for HIGH/CRITICAL issues."""
from __future__ import annotations

from typing import Iterable

from ..core.config import Settings
from ..core.logging import get_logger
from ..models import Issue, ReviewResult, Severity

log = get_logger(__name__)


class JiraClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._client = None
        if self.is_configured():
            try:
                from jira import JIRA  # local import to avoid hard dependency
                self._client = JIRA(
                    server=settings.jira_url,
                    basic_auth=(settings.jira_user, settings.jira_token),
                )
            except Exception as exc:  # pragma: no cover
                log.warning("jira.init_failed", error=str(exc))
                self._client = None

    def is_configured(self) -> bool:
        return bool(
            self.settings.notifications.jira_enabled
            and self.settings.jira_url
            and self.settings.jira_user
            and self.settings.jira_token
            and self.settings.jira_project
        )

    def create_tickets(self, result: ReviewResult, top_n: int = 5) -> list[str]:
        if not self._client:
            return []
        issues: list[Issue] = []
        for fr in result.file_reviews:
            issues.extend(fr.issues)
        critical_high: Iterable[Issue] = [
            i for i in issues if i.severity in (Severity.CRITICAL, Severity.HIGH)
        ]
        out: list[str] = []
        for issue in list(critical_high)[:top_n]:
            try:
                ticket = self._client.create_issue(
                    project=self.settings.jira_project,
                    summary=f"[AI-Review] {issue.severity.value} — {issue.title}",
                    description=(
                        f"*File:* {{{{{issue.file_path}}}}}\n"
                        f"*Lines:* {issue.line_start}-{issue.line_end}\n"
                        f"*Category:* {issue.category.value}\n"
                        f"*Confidence:* {issue.confidence:.2f}\n\n"
                        f"{issue.description}\n\n"
                        f"*Recommendation:*\n{issue.recommendation}"
                    ),
                    issuetype={"name": "Bug"},
                )
                out.append(ticket.key)
                log.info("jira.created", key=ticket.key)
            except Exception as exc:  # pragma: no cover
                log.warning("jira.create_failed", error=str(exc))
        return out
