"""End-to-end review pipeline.

Implements the 11 steps:
1. Clone repo
2. Discover Java files
3. AST parse + chunk
4. AI review (+ static analyzer + duplicate detector)
5. AI auto-fix (gated by confidence)
6. Re-review
7. Maven/Gradle build & test
8. Static analysis / lint
9. Risk + reports
10. Commit, push, open PR
11. Notify
"""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from ..analyzers import (
    AIReviewer,
    StaticAnalyzer,
    detect_build_tool,
    detect_duplicates,
    discover_java_files,
)
from ..core.config import Settings, get_settings
from ..core.exceptions import FixApplyError
from ..core.logging import get_logger
from ..fixers import AIFixer, update_file_review_with_fix
from ..git_ops import GitHubClient, RepoManager, parse_repo_full_name
from ..llm import GroqClient
from ..models import (
    BuildResult,
    FileReview,
    Issue,
    ReviewRequest,
    ReviewResult,
)
from ..notifications import EmailSender, JiraClient, SlackNotifier
from ..reports import RiskAnalyzer, write_combined_diff, write_reports
from ..reports.report_builder import render_pr_body
from ..runners import GradleRunner, LintRunner, MavenRunner
from ..utils import AuditLog

log = get_logger(__name__)


class ReviewPipeline:
    def __init__(self, settings: Optional[Settings] = None) -> None:
        self.settings = settings or get_settings()
        self.audit = AuditLog(self.settings.audit_log_path)

    # ------------------------------------------------------------------
    async def run(self, request: ReviewRequest) -> ReviewResult:
        result = ReviewResult(
            request=request,
            started_at=datetime.now(timezone.utc),
        )
        work_dir = Path(self.settings.work_dir).resolve()
        work_dir.mkdir(parents=True, exist_ok=True)
        repo_mgr = RepoManager(self.settings, work_dir)

        try:
            self.audit.write("pipeline.start", repo=request.repo_url, branch=request.branch)
            # ---------- step 1: clone ----------
            local_path = repo_mgr.clone(request.repo_url, request.branch)
            result.repo = repo_mgr.repo_label
            result.sha = repo_mgr.head_sha()
            self.audit.write("repo.cloned", path=str(local_path), sha=result.sha)

            # ---------- step 2: discover ----------
            java_files = discover_java_files(local_path, self.settings.pipeline.skip_globs)
            if request.incremental and request.base_sha:
                changed = set(repo_mgr.changed_files_since(request.base_sha))
                java_files = [f for f in java_files if str(f.relative_to(local_path)).replace("\\", "/") in changed]
            log.info("pipeline.discovered", count=len(java_files))
            self.audit.write("files.discovered", count=len(java_files))

            # ---------- LLM session ----------
            async with GroqClient(self.settings.groq_api_key, self.settings.groq) as groq:
                reviewer = AIReviewer(groq, self.settings, repo_label=result.repo)
                fixer = AIFixer(groq, self.settings)
                static = StaticAnalyzer()

                # ---------- steps 3-6: per-file review + auto-fix + re-review ----------
                file_originals: dict[Path, str] = {}
                file_reviews = await self._review_all_files(
                    java_files, local_path, reviewer, static, fixer, request, file_originals
                )
                result.file_reviews = file_reviews

                # cross-file duplicate detection
                pairs = [(str(p.relative_to(local_path)).replace("\\", "/"), file_originals.get(p, ""))
                         for p in java_files if p in file_originals]
                dup_issues = detect_duplicates(pairs)
                if dup_issues:
                    by_file: dict[str, list[Issue]] = {}
                    for d in dup_issues:
                        by_file.setdefault(d.file_path, []).append(d)
                    fr_index = {fr.file_path: fr for fr in file_reviews}
                    for fp, ds in by_file.items():
                        if fp in fr_index:
                            fr_index[fp].issues.extend(ds)
                        else:
                            file_reviews.append(FileReview(file_path=fp, issues=ds))
                self.audit.write("review.completed", files=len(file_reviews),
                                 issues=sum(len(f.issues) for f in file_reviews))

                # ---------- steps 7-8: build, test, lint ----------
                build_results = await self._build_and_test(local_path)
                result.build_results = build_results
                self.audit.write("build.completed", results=[b.model_dump() for b in build_results])

                # rollback if tests fail
                if (
                    self.settings.pipeline.rollback_on_test_failure
                    and any("test" in b.tool and not b.success for b in build_results)
                    and any(fr.fixed for fr in file_reviews)
                ):
                    log.warning("pipeline.rollback_due_to_tests")
                    self._rollback_files(file_originals)
                    for fr in file_reviews:
                        fr.fixed = False
                        fr.applied_issue_ids = []
                    self.audit.write("rollback.applied")
                    # Re-run tests after rollback to confirm baseline still passes
                    build_results = await self._build_and_test(local_path)
                    result.build_results = build_results

                # ---------- step 9: risk + reports ----------
                risk = await RiskAnalyzer(groq, self.settings).analyze(
                    result.repo, file_reviews, build_results
                )
                result.risk = risk

            # ---------- write reports & diff ----------
            reports_dir = local_path.parent / f"{result.repo}-reports"
            md_path, html_path = write_reports(result, reports_dir)
            result.report_md_path = str(md_path)
            result.report_html_path = str(html_path)
            diff_path = reports_dir / "review.patch"
            diffs = []
            for fr in file_reviews:
                if fr.fixed:
                    abs_path = local_path / fr.file_path
                    if abs_path.exists():
                        diffs.append((fr.file_path, file_originals.get(abs_path, ""),
                                      abs_path.read_text(encoding="utf-8", errors="replace")))
            if diffs:
                write_combined_diff(diff_path, diffs)
                result.diff_path = str(diff_path)
            self.audit.write("reports.written", md=str(md_path), html=str(html_path))

            # ---------- step 10: commit/push/open PR ----------
            any_fix = any(fr.fixed for fr in file_reviews)
            if any_fix and not self.settings.pipeline.human_approval_mode and not request.human_approval:
                branch = self._branch_name(result.sha)
                repo_mgr.create_branch(branch)
                commit_message = self.settings.git.commit_message_template
                commit_sha = repo_mgr.commit_all(commit_message)
                if commit_sha and request.open_pr:
                    repo_mgr.push_branch(branch)
                    result.branch_pushed = branch
                    pr_body = render_pr_body(result)
                    pr_title = self.settings.git.pr_title_template.format(
                        repo=parse_repo_full_name(request.repo_url),
                        sha_short=result.sha[:8],
                    )
                    gh = GitHubClient(self.settings)
                    try:
                        result.pr_url = gh.open_pull_request(
                            request.repo_url,
                            head_branch=branch,
                            base_branch=request.branch,
                            title=pr_title,
                            body=pr_body,
                            labels=["ai-review", "automated"],
                        )
                    except Exception as exc:  # tolerate PR errors so notifications still fire
                        log.warning("pipeline.pr_failed", error=str(exc))
                        result.error = f"PR creation failed: {exc}"
                self.audit.write("git.pushed", branch=branch, pr=result.pr_url)

            # ---------- step 11: notify ----------
            self._notify(result, request)
            result.success = True

        except Exception as exc:
            log.exception("pipeline.failed", error=str(exc))
            result.success = False
            result.error = f"{type(exc).__name__}: {exc}"
            self.audit.write("pipeline.failed", error=result.error)
        finally:
            result.finished_at = datetime.now(timezone.utc)
            self.audit.write("pipeline.end", success=result.success,
                             issues=result.issue_count, fixed=result.fixed_count)

        return result

    # ------------------------------------------------------------------
    async def _review_all_files(
        self,
        files: list[Path],
        local_path: Path,
        reviewer: AIReviewer,
        static: StaticAnalyzer,
        fixer: AIFixer,
        request: ReviewRequest,
        file_originals: dict[Path, str],
    ) -> list[FileReview]:
        sem = asyncio.Semaphore(self.settings.pipeline.max_concurrent_files)

        async def _one(path: Path) -> FileReview:
            async with sem:
                return await self._review_one_file(path, local_path, reviewer, static, fixer, request, file_originals)

        return list(await asyncio.gather(*(_one(p) for p in files)))

    async def _review_one_file(
        self,
        path: Path,
        local_path: Path,
        reviewer: AIReviewer,
        static: StaticAnalyzer,
        fixer: AIFixer,
        request: ReviewRequest,
        file_originals: dict[Path, str],
    ) -> FileReview:
        rel = str(path.relative_to(local_path)).replace("\\", "/")
        try:
            content = path.read_text(encoding="utf-8", errors="replace")
        except Exception as exc:
            log.warning("file.read_failed", file=rel, error=str(exc))
            return FileReview(file_path=rel)
        if len(content.encode("utf-8")) > self.settings.pipeline.max_file_bytes:
            log.info("file.skipped_too_large", file=rel, bytes=len(content.encode("utf-8")))
            return FileReview(file_path=rel)
        file_originals[path] = content

        review = FileReview(file_path=rel, bytes=len(content.encode("utf-8")))

        # AI review + static analyzer in parallel
        ai_issues, static_issues = await asyncio.gather(
            reviewer.analyze(rel, content),
            static.analyze(rel, content),
        )
        review.issues = list(ai_issues) + list(static_issues)
        # Compute chunk count from a one-off parse (cheap; chunker cache could be added later).
        try:
            review.chunks_reviewed = len(reviewer.chunker.chunk(rel, content)) or 1
        except Exception:
            review.chunks_reviewed = 1
        for it in review.issues:
            it.file_path = rel

        # auto-fix
        if request.auto_fix and review.issues:
            try:
                outcome = await fixer.fix(rel, content, review.issues)
            except FixApplyError as exc:
                log.warning("file.fix_failed", file=rel, error=str(exc))
                outcome = None
            if outcome and outcome.fixed_code:
                # re-review BEFORE writing to disk
                verdict, residual = await fixer.re_review(rel, outcome.fixed_code, review.issues)
                review.re_review_verdict = verdict
                if verdict == "PASS" or (verdict != "FAIL" and len(residual) < len(review.issues)):
                    path.write_text(outcome.fixed_code, encoding="utf-8")
                    update_file_review_with_fix(review, outcome)
                    review.issues = residual  # remaining/regressions after fix
                else:
                    log.info("file.re_review_rejected", file=rel)

        return review

    # ------------------------------------------------------------------
    async def _build_and_test(self, local_path: Path) -> list[BuildResult]:
        tool = detect_build_tool(local_path)
        results: list[BuildResult] = []
        if tool == "maven":
            mvn = MavenRunner(self.settings)
            results.append(await mvn.compile(local_path))
            if results[-1].success and not self.settings.build.fail_fast:
                results.append(await mvn.test(local_path))
            elif results[-1].success:
                results.append(await mvn.test(local_path))
        elif tool == "gradle":
            grd = GradleRunner(self.settings)
            results.append(await grd.assemble(local_path))
            if results[-1].success:
                results.append(await grd.test(local_path))
        else:
            log.info("build.tool_unknown")

        # lint
        lint = LintRunner(self.settings)
        try:
            lint_results = await lint.run_java_lint(local_path, tool)
            results.extend(lint_results)
        except Exception as exc:  # pragma: no cover
            log.warning("lint.failed", error=str(exc))
        return results

    # ------------------------------------------------------------------
    def _rollback_files(self, originals: dict[Path, str]) -> None:
        for path, content in originals.items():
            try:
                path.write_text(content, encoding="utf-8")
            except Exception as exc:  # pragma: no cover
                log.warning("rollback.write_failed", file=str(path), error=str(exc))

    def _branch_name(self, sha: str) -> str:
        ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        return f"{self.settings.git.bot_branch_prefix}{ts}-{sha[:7]}"

    def _notify(self, result: ReviewResult, request: ReviewRequest) -> None:
        try:
            email = EmailSender(self.settings)
            if email.is_configured() and request.notify_emails:
                attach = Path(result.diff_path) if result.diff_path else None
                email.send_review_report(request.notify_emails, result, attach_diff=attach)
        except Exception as exc:
            log.warning("notify.email_failed", error=str(exc))

        try:
            SlackNotifier(self.settings).post_review(result)
        except Exception as exc:
            log.warning("notify.slack_failed", error=str(exc))

        try:
            jira = JiraClient(self.settings)
            tickets = jira.create_tickets(result)
            if tickets:
                self.audit.write("jira.tickets_created", keys=tickets)
        except Exception as exc:
            log.warning("notify.jira_failed", error=str(exc))


def run_pipeline_sync(request: ReviewRequest, settings: Optional[Settings] = None) -> ReviewResult:
    """Synchronous helper used by Celery / CLI."""
    return asyncio.run(ReviewPipeline(settings).run(request))


def review_result_to_json(result: ReviewResult) -> str:
    return json.dumps(result.model_dump(mode="json"), default=str, indent=2)
