"""Renders Markdown + HTML reports and PR bodies."""
from __future__ import annotations

import html
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from jinja2 import Environment, FileSystemLoader, select_autoescape

from ..models import BuildResult, FileReview, Issue, ReviewResult, RiskAnalysis


def _severity_table(file_reviews: Iterable[FileReview]) -> dict[str, int]:
    counter: Counter[str] = Counter()
    for fr in file_reviews:
        for issue in fr.issues:
            counter[issue.severity.value] += 1
    for k in ("CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"):
        counter.setdefault(k, 0)
    return dict(counter)


def _category_table(file_reviews: Iterable[FileReview]) -> dict[str, int]:
    counter: Counter[str] = Counter()
    for fr in file_reviews:
        for issue in fr.issues:
            counter[issue.category.value] += 1
    return dict(counter.most_common())


def _flat_issues(file_reviews: Iterable[FileReview]) -> list[Issue]:
    out: list[Issue] = []
    for fr in file_reviews:
        out.extend(fr.issues)
    weight = {"CRITICAL": 5, "HIGH": 4, "MEDIUM": 3, "LOW": 2, "INFO": 1}
    out.sort(key=lambda i: (-weight.get(i.severity.value, 0), -i.confidence))
    return out


def render_markdown_report(result: ReviewResult) -> str:
    sev = _severity_table(result.file_reviews)
    cat = _category_table(result.file_reviews)
    issues = _flat_issues(result.file_reviews)
    builds = result.build_results
    risk: RiskAnalysis | None = result.risk

    lines: list[str] = []
    lines.append(f"# 🤖 AI Code Review Report — {result.repo}")
    lines.append("")
    lines.append(f"- **SHA:** `{result.sha[:12]}`")
    lines.append(f"- **Started:** {result.started_at.isoformat()}")
    if result.finished_at:
        lines.append(f"- **Finished:** {result.finished_at.isoformat()}")
    lines.append(f"- **Files reviewed:** {len(result.file_reviews)}")
    lines.append(f"- **Issues found:** {result.issue_count}")
    lines.append(f"- **Issues auto-fixed:** {result.fixed_count}")
    if result.pr_url:
        lines.append(f"- **Pull Request:** {result.pr_url}")
    lines.append("")

    if risk:
        lines.append("## Risk")
        lines.append(f"**Overall risk:** `{risk.overall_risk}`")
        lines.append("")
        if risk.security_summary:
            lines.append(f"- 🛡️ Security: {risk.security_summary}")
        if risk.performance_summary:
            lines.append(f"- 🚀 Performance: {risk.performance_summary}")
        if risk.stability_summary:
            lines.append(f"- 🧱 Stability: {risk.stability_summary}")
        if risk.key_findings:
            lines.append("")
            lines.append("### Key findings")
            for f in risk.key_findings:
                lines.append(f"- {f}")
        if risk.recommended_actions:
            lines.append("")
            lines.append("### Recommended actions")
            for a in risk.recommended_actions:
                lines.append(f"- {a}")
        lines.append("")

    lines.append("## Issue distribution")
    lines.append("")
    lines.append("| Severity | Count |")
    lines.append("|----------|------:|")
    for k in ("CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"):
        lines.append(f"| {k} | {sev.get(k, 0)} |")
    lines.append("")
    if cat:
        lines.append("| Category | Count |")
        lines.append("|----------|------:|")
        for k, v in cat.items():
            lines.append(f"| {k} | {v} |")
        lines.append("")

    if builds:
        lines.append("## Build & test results")
        lines.append("")
        lines.append("| Tool | Status | Duration | Tests P/F/S |")
        lines.append("|------|:------:|---------:|-------------|")
        for b in builds:
            status = "✅" if b.success else "❌"
            tests = f"{b.tests_passed}/{b.tests_failed}/{b.tests_skipped}"
            lines.append(f"| {b.tool} | {status} | {b.duration_s:.1f}s | {tests} |")
        lines.append("")

    if issues:
        lines.append("## Top findings")
        lines.append("")
        for i in issues[:25]:
            lines.append(f"### `{i.severity.value}` — {i.title}")
            lines.append(f"- **File:** `{i.file_path}` (lines {i.line_start}-{i.line_end})")
            lines.append(f"- **Category:** {i.category.value}")
            lines.append(f"- **Confidence:** {i.confidence:.2f}")
            if i.description:
                lines.append(f"- **Description:** {i.description}")
            if i.recommendation:
                lines.append(f"- **Recommendation:** {i.recommendation}")
            if i.code_snippet:
                lines.append("```java")
                lines.append(i.code_snippet[:500])
                lines.append("```")
            lines.append("")

    fixed_files = [fr for fr in result.file_reviews if fr.fixed]
    if fixed_files:
        lines.append("## Auto-fixed files")
        lines.append("")
        for fr in fixed_files:
            lines.append(
                f"- `{fr.file_path}` — applied {len(fr.applied_issue_ids)} fix(es) "
                f"(confidence={fr.fix_confidence:.2f}, risk={fr.fix_risk_level})"
            )
        lines.append("")

    return "\n".join(lines)


def render_pr_body(result: ReviewResult) -> str:
    md = render_markdown_report(result)
    return "<!-- generated by ai-review-bot -->\n\n" + md


def render_html_report(result: ReviewResult, template_dir: str = "templates") -> str:
    env = Environment(
        loader=FileSystemLoader(template_dir),
        autoescape=select_autoescape(["html", "xml"]),
    )
    template = env.get_template("email_report.html")
    return template.render(
        result=result,
        severity_table=_severity_table(result.file_reviews),
        category_table=_category_table(result.file_reviews),
        top_issues=_flat_issues(result.file_reviews)[:15],
        now=datetime.now(timezone.utc).isoformat(),
        h=html,
    )


def write_reports(result: ReviewResult, out_dir: Path, template_dir: str = "templates") -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    md_path = out_dir / "report.md"
    html_path = out_dir / "report.html"
    md_path.write_text(render_markdown_report(result), encoding="utf-8")
    html_path.write_text(render_html_report(result, template_dir=template_dir), encoding="utf-8")
    return md_path, html_path


# Re-exported for callers that need build status
def build_status(builds: list[BuildResult]) -> str:
    if not builds:
        return "n/a"
    return "PASS" if all(b.success for b in builds) else "FAIL"
