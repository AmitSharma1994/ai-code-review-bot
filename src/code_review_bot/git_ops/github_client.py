"""GitHub client — wraps PyGithub for PR creation, comments and labels."""
from __future__ import annotations

import re
from typing import Optional

from github import Github, GithubException

from ..core.config import Settings
from ..core.exceptions import GitOpsError
from ..core.logging import get_logger

log = get_logger(__name__)

_REPO_RE = re.compile(r"github\.com[:/]+([^/]+)/([^/.]+)")


def parse_repo_full_name(repo_url: str) -> str:
    m = _REPO_RE.search(repo_url)
    if not m:
        raise GitOpsError(f"Cannot parse GitHub repo from URL: {repo_url}")
    return f"{m.group(1)}/{m.group(2)}"


class GitHubClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        if not settings.github_token:
            log.warning("github.client.no_token")
        self._gh = Github(settings.github_token) if settings.github_token else Github()

    def open_pull_request(
        self,
        repo_url: str,
        head_branch: str,
        base_branch: str,
        title: str,
        body: str,
        labels: Optional[list[str]] = None,
        draft: bool = False,
    ) -> str:
        full = parse_repo_full_name(repo_url)
        try:
            repo = self._gh.get_repo(full)
            pr = repo.create_pull(title=title, body=body, head=head_branch, base=base_branch, draft=draft)
            if labels:
                try:
                    pr.set_labels(*labels)
                except GithubException as exc:
                    log.warning("github.set_labels_failed", error=str(exc))
            log.info("github.pr_opened", url=pr.html_url, number=pr.number)
            return pr.html_url
        except GithubException as exc:
            raise GitOpsError(f"GitHub API error: {exc.data}") from exc

    def comment_on_pr(self, repo_url: str, pr_number: int, body: str) -> None:
        full = parse_repo_full_name(repo_url)
        try:
            repo = self._gh.get_repo(full)
            pr = repo.get_pull(pr_number)
            pr.create_issue_comment(body)
        except GithubException as exc:
            raise GitOpsError(f"GitHub comment failed: {exc.data}") from exc
