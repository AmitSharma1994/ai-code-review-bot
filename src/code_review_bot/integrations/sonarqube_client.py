"""Best-effort SonarQube integration: posts issues to a project via Web API."""
from __future__ import annotations

import httpx

from ..core.config import Settings
from ..core.logging import get_logger
from ..models import ReviewResult

log = get_logger(__name__)


class SonarQubeClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def is_configured(self) -> bool:
        return bool(
            self.settings.notifications.sonarqube_enabled
            and self.settings.sonarqube_url
            and self.settings.sonarqube_token
        )

    def push_summary(self, project_key: str, result: ReviewResult) -> None:
        if not self.is_configured():
            return
        try:
            with httpx.Client(
                base_url=self.settings.sonarqube_url,
                auth=(self.settings.sonarqube_token, ""),
                timeout=15,
            ) as client:
                payload = {
                    "project": project_key,
                    "metric": "ai_review_issue_count",
                    "value": result.issue_count,
                }
                client.post("/api/measures/component", params=payload).raise_for_status()
            log.info("sonarqube.summary_posted", project=project_key, issues=result.issue_count)
        except httpx.HTTPError as exc:
            log.warning("sonarqube.failed", error=str(exc))
