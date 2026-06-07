"""Local Git repository manager (clone, branch, commit, push) using GitPython."""
from __future__ import annotations

import shutil
from pathlib import Path
from typing import Optional

from git import Actor, GitCommandError, Repo

from ..core.config import Settings
from ..core.exceptions import GitOpsError
from ..core.logging import get_logger

log = get_logger(__name__)


class RepoManager:
    def __init__(self, settings: Settings, work_dir: Path) -> None:
        self.settings = settings
        self.work_dir = work_dir
        self.work_dir.mkdir(parents=True, exist_ok=True)
        self.repo: Optional[Repo] = None
        self.local_path: Optional[Path] = None
        self.repo_label: str = ""

    # ------------------ clone ------------------
    def clone(self, repo_url: str, branch: str = "main") -> Path:
        # Handle both URL ('/') and Windows path ('\\') separators when extracting repo name.
        last = repo_url.rstrip("/\\").replace("\\", "/").split("/")[-1]
        name = last.replace(".git", "") or "repo"
        self.repo_label = name
        target = self.work_dir / name
        if target.exists():
            shutil.rmtree(target, ignore_errors=True)
        # Inject token into HTTPS url for private repos when GITHUB_TOKEN is set.
        url = self._authenticated_url(repo_url)
        log.info("git.clone", repo=name, branch=branch)
        try:
            self.repo = Repo.clone_from(url, target, branch=branch, depth=50)
        except GitCommandError as exc:
            log.warning("git.clone_branch_fallback", branch=branch, error=str(exc))
            self.repo = Repo.clone_from(url, target, depth=50)
        self.local_path = target
        return target

    def _authenticated_url(self, repo_url: str) -> str:
        token = self.settings.github_token
        if not token or not repo_url.startswith("https://"):
            return repo_url
        if "@" in repo_url.split("//", 1)[1]:
            return repo_url  # already has creds
        return repo_url.replace("https://", f"https://x-access-token:{token}@")

    # ------------------ branch / commit / push ------------------
    def create_branch(self, name: str) -> None:
        if not self.repo:
            raise GitOpsError("Repo not cloned")
        log.info("git.create_branch", branch=name)
        new_branch = self.repo.create_head(name)
        new_branch.checkout()

    def head_sha(self) -> str:
        if not self.repo:
            raise GitOpsError("Repo not cloned")
        return self.repo.head.commit.hexsha

    def commit_all(self, message: str) -> Optional[str]:
        if not self.repo:
            raise GitOpsError("Repo not cloned")
        self.repo.git.add(A=True)
        if not self.repo.is_dirty(untracked_files=True):
            log.info("git.commit_skipped_no_changes")
            return None
        author = Actor(self.settings.github_bot_name, self.settings.github_bot_email)
        commit = self.repo.index.commit(message, author=author, committer=author)
        log.info("git.commit", sha=commit.hexsha[:8], message=message)
        return commit.hexsha

    def push_branch(self, branch: str) -> None:
        if not self.repo:
            raise GitOpsError("Repo not cloned")
        try:
            self.repo.git.push("--set-upstream", "origin", branch)
            log.info("git.push", branch=branch)
        except GitCommandError as exc:
            raise GitOpsError(f"git push failed: {exc}") from exc

    # ------------------ helpers ------------------
    def changed_files_since(self, base_sha: str) -> list[str]:
        """Return list of changed *.java paths since base_sha (for incremental review)."""
        if not self.repo:
            raise GitOpsError("Repo not cloned")
        try:
            diff = self.repo.git.diff("--name-only", base_sha, "HEAD")
        except GitCommandError:
            return []
        return [line for line in diff.splitlines() if line.endswith(".java")]

    def cleanup(self) -> None:
        if self.local_path and self.local_path.exists():
            shutil.rmtree(self.local_path, ignore_errors=True)
