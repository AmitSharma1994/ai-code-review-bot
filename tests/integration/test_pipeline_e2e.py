"""End-to-end pipeline test against a local Java sample, with the Groq API mocked."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from code_review_bot.models import ReviewRequest
from code_review_bot.orchestrator import ReviewPipeline


def _init_git_repo(path: Path) -> None:
    subprocess.run(["git", "init", "-q"], cwd=path, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=path, check=True)
    subprocess.run(["git", "config", "user.name", "tester"], cwd=path, check=True)
    subprocess.run(["git", "add", "."], cwd=path, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=path, check=True)
    subprocess.run(["git", "branch", "-M", "main"], cwd=path, check=True)


@pytest.mark.asyncio
async def test_pipeline_runs_on_local_repo(tmp_path, monkeypatch):
    """Pipeline should clone, scan, and produce reports without calling Groq or pushing."""
    if shutil.which("git") is None:
        pytest.skip("git not installed")

    # Source repo lives in `src-repo`; bot work_dir lives in `work` — separate directories.
    src_root = tmp_path / "src-root"
    src_root.mkdir()
    src_repo = src_root / "tiny-java-app"  # use a unique name so work_dir/<name> can't collide
    src_repo.mkdir()
    java_dir = src_repo / "src" / "main" / "java" / "demo"
    java_dir.mkdir(parents=True)
    (java_dir / "Bad.java").write_text(
        'public class Bad { public static final String SECRET = "abcd1234efgh5678ijkl"; '
        'public void log(String s) { System.out.println(s); } }',
        encoding="utf-8",
    )
    _init_git_repo(src_repo)

    work_dir = tmp_path / "work"
    work_dir.mkdir()
    monkeypatch.setenv("WORK_DIR", str(work_dir))
    from code_review_bot.core.config import get_settings
    get_settings.cache_clear()  # type: ignore[attr-defined]

    fake_chat = AsyncMock(return_value={"issues": []})
    with patch("code_review_bot.llm.groq_client.GroqClient.chat_json", fake_chat):
        request = ReviewRequest(
            repo_url=str(src_repo),
            branch="main",
            auto_fix=False,
            open_pr=False,
            incremental=False,
        )
        result = await ReviewPipeline().run(request)

    assert result.success, f"pipeline failed: {result.error}"
    issues = [i for fr in result.file_reviews for i in fr.issues]
    cats = {i.category.value for i in issues}
    assert "hardcoded_secret" in cats
    assert "logging" in cats
    assert result.report_md_path and Path(result.report_md_path).exists()
    assert result.report_html_path and Path(result.report_html_path).exists()
