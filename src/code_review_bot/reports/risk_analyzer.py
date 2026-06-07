"""Aggregated risk analyzer. Uses Groq to summarize findings, with a deterministic fallback."""
from __future__ import annotations

import json
from collections import Counter
from typing import Iterable

from ..core.config import Settings
from ..core.exceptions import GroqAPIError
from ..core.logging import get_logger
from ..llm import prompts
from ..llm.groq_client import GroqClient
from ..models import BuildResult, FileReview, Issue, RiskAnalysis

log = get_logger(__name__)


def _distribution(file_reviews: Iterable[FileReview]) -> dict[str, int]:
    counter: Counter[str] = Counter()
    for fr in file_reviews:
        for issue in fr.issues:
            counter[f"{issue.category.value}|{issue.severity.value}"] += 1
    return dict(counter)


def _top_issues(file_reviews: Iterable[FileReview], n: int = 10) -> list[dict]:
    issues: list[Issue] = []
    for fr in file_reviews:
        issues.extend(fr.issues)
    weight = {"CRITICAL": 5, "HIGH": 4, "MEDIUM": 3, "LOW": 2, "INFO": 1}
    issues.sort(key=lambda i: (-weight.get(i.severity.value, 0), -i.confidence))
    return [
        {
            "file": i.file_path,
            "line": i.line_start,
            "severity": i.severity.value,
            "category": i.category.value,
            "title": i.title,
        }
        for i in issues[:n]
    ]


def _build_status(builds: Iterable[BuildResult]) -> str:
    builds = list(builds)
    if not builds:
        return "n/a"
    return "PASS" if all(b.success for b in builds) else "FAIL"


class RiskAnalyzer:
    def __init__(self, groq: GroqClient, settings: Settings) -> None:
        self.groq = groq
        self.settings = settings

    async def analyze(
        self,
        repo_label: str,
        file_reviews: list[FileReview],
        build_results: list[BuildResult],
    ) -> RiskAnalysis:
        distribution = _distribution(file_reviews)
        top = _top_issues(file_reviews)
        build_status = _build_status([b for b in build_results if b.tool != "lint"])
        test_status = _build_status([b for b in build_results if "test" in b.tool])

        # AI-driven summary
        try:
            data = await self.groq.chat_json(
                prompts.system("risk_system"),
                prompts.render(
                    "risk_user",
                    repo=repo_label,
                    file_count=len(file_reviews),
                    distribution=json.dumps(distribution, ensure_ascii=False),
                    top_issues=json.dumps(top, ensure_ascii=False),
                    build_status=build_status,
                    test_status=test_status,
                ),
            )
            return RiskAnalysis(
                overall_risk=str(data.get("overall_risk", self._fallback_overall(distribution))).upper(),
                security_summary=str(data.get("security_summary", "")),
                performance_summary=str(data.get("performance_summary", "")),
                stability_summary=str(data.get("stability_summary", "")),
                key_findings=list(data.get("key_findings") or []),
                recommended_actions=list(data.get("recommended_actions") or []),
            )
        except GroqAPIError as exc:
            log.warning("risk.groq_failed", error=str(exc))
            return self._deterministic(distribution, top, build_status, test_status)

    @staticmethod
    def _fallback_overall(distribution: dict[str, int]) -> str:
        if any(k.endswith("|CRITICAL") and v > 0 for k, v in distribution.items()):
            return "CRITICAL"
        if any(k.endswith("|HIGH") and v > 0 for k, v in distribution.items()):
            return "HIGH"
        if sum(distribution.values()) > 20:
            return "MEDIUM"
        return "LOW"

    def _deterministic(
        self,
        distribution: dict[str, int],
        top: list[dict],
        build_status: str,
        test_status: str,
    ) -> RiskAnalysis:
        sec = sum(v for k, v in distribution.items() if k.startswith("security|") or k.startswith("sql_injection|") or k.startswith("hardcoded_secret|"))
        perf = sum(v for k, v in distribution.items() if k.startswith("performance|") or k.startswith("memory_leak|"))
        return RiskAnalysis(
            overall_risk=self._fallback_overall(distribution),
            security_summary=f"{sec} security-related findings.",
            performance_summary=f"{perf} performance/memory findings.",
            stability_summary=f"Build={build_status}, Tests={test_status}.",
            key_findings=[t["title"] for t in top[:5]],
            recommended_actions=[
                "Triage CRITICAL/HIGH findings before merging.",
                "Run full integration test suite in CI.",
                "Re-scan after fixes are merged.",
            ],
        )
