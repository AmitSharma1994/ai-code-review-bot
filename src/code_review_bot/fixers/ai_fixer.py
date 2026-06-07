"""AI auto-fixer.

Sends file content + outstanding issues to Groq and receives a fully-rewritten file.
Safety nets:
- Refuse fixes whose `confidence < threshold`.
- Reject responses whose `fixed_code` doesn't compile to plausible Java (basic sanity).
- Keep originals on disk and let the orchestrator decide whether to commit/rollback.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Iterable

import javalang  # type: ignore

from ..core.config import Settings
from ..core.exceptions import FixApplyError, GroqAPIError
from ..core.logging import get_logger
from ..llm import prompts
from ..llm.groq_client import GroqClient
from ..models import FileReview, Issue

log = get_logger(__name__)


@dataclass
class FixOutcome:
    fixed_code: str | None
    applied_ids: list[str]
    skipped_ids: list[str]
    confidence: float
    risk_level: str
    breaking_change: bool
    rationale: str


class AIFixer:
    def __init__(self, groq: GroqClient, settings: Settings) -> None:
        self.groq = groq
        self.settings = settings

    async def fix(self, file_path: str, code: str, issues: Iterable[Issue]) -> FixOutcome:
        issues_list = list(issues)
        if not issues_list:
            return FixOutcome(None, [], [], 1.0, "LOW", False, "no issues")

        # Trim payload: keep top issues by severity*confidence
        issues_list.sort(
            key=lambda it: (-self._severity_weight(it.severity.value), -it.confidence)
        )
        top = issues_list[:30]

        sys_msg = prompts.system("fix_system")
        user_msg = prompts.render(
            "fix_user",
            file_path=file_path,
            issues_json=json.dumps([self._issue_payload(i) for i in top], ensure_ascii=False),
            code=code,
        )

        try:
            data = await self.groq.chat_json(
                sys_msg, user_msg,
                model=self.settings.groq.fix_model,
                max_tokens=self.settings.groq.max_tokens,
                temperature=0.05,
            )
        except GroqAPIError as exc:
            log.warning("ai_fixer.groq_failed", file=file_path, error=str(exc))
            raise FixApplyError(str(exc)) from exc

        fixed_code = data.get("fixed_code") or ""
        confidence = float(data.get("confidence", 0.0))
        risk_level = str(data.get("risk_level", "LOW")).upper()
        breaking = bool(data.get("breaking_change", False))
        applied = list(data.get("applied_issue_ids") or [])
        skipped = list(data.get("skipped_issue_ids") or [])
        rationale = str(data.get("rationale", ""))[:2000]

        if not fixed_code.strip():
            raise FixApplyError("Fixer returned empty fixed_code")

        if confidence < self.settings.pipeline.confidence_threshold:
            log.info(
                "ai_fixer.low_confidence",
                file=file_path,
                confidence=confidence,
                threshold=self.settings.pipeline.confidence_threshold,
            )
            return FixOutcome(None, [], applied + skipped, confidence, risk_level, breaking, rationale)

        if not self._looks_like_java(fixed_code):
            raise FixApplyError("Fixer output failed basic Java sanity check")

        return FixOutcome(fixed_code, applied, skipped, confidence, risk_level, breaking, rationale)

    # --------------------- re-review ---------------------
    async def re_review(
        self,
        file_path: str,
        fixed_code: str,
        original_issues: list[Issue],
    ) -> tuple[str, list[Issue]]:
        """Return (verdict, regressions+remaining)."""
        sys_msg = prompts.system("re_review_system")
        user_msg = prompts.render(
            "re_review_user",
            file_path=file_path,
            issues_json=json.dumps([self._issue_payload(i) for i in original_issues], ensure_ascii=False),
            code=fixed_code,
        )
        try:
            data = await self.groq.chat_json(sys_msg, user_msg, model=self.settings.groq.model)
        except GroqAPIError as exc:
            log.warning("ai_fixer.re_review_failed", file=file_path, error=str(exc))
            return "PENDING", original_issues
        verdict = str(data.get("verdict", "PENDING")).upper()
        residual: list[Issue] = []
        for raw in (data.get("remaining_issues") or []) + (data.get("regressions") or []):
            try:
                residual.append(
                    Issue(
                        id=str(raw.get("id") or "rr-" + str(raw.get("line_start", 0))),
                        category=raw.get("category", "code_smell"),
                        severity=raw.get("severity", "LOW"),
                        title=raw.get("title", ""),
                        description=raw.get("description", ""),
                        line_start=int(raw.get("line_start", 0) or 0),
                        line_end=int(raw.get("line_end", 0) or 0),
                        code_snippet=str(raw.get("code_snippet", ""))[:1000],
                        recommendation=str(raw.get("recommendation", ""))[:1000],
                        confidence=float(raw.get("confidence", 0.5)),
                        file_path=file_path,
                    )
                )
            except Exception:  # tolerate schema drift
                continue
        return verdict, residual

    # --------------------- helpers ---------------------
    @staticmethod
    def _issue_payload(it: Issue) -> dict:
        return {
            "id": it.id,
            "category": it.category.value,
            "severity": it.severity.value,
            "title": it.title,
            "description": it.description,
            "line_start": it.line_start,
            "line_end": it.line_end,
            "recommendation": it.recommendation,
            "confidence": it.confidence,
        }

    @staticmethod
    def _severity_weight(s: str) -> int:
        return {"CRITICAL": 5, "HIGH": 4, "MEDIUM": 3, "LOW": 2, "INFO": 1}.get(s, 0)

    @staticmethod
    def _looks_like_java(code: str) -> bool:
        if not code or len(code) < 10:
            return False
        # Try to parse; if it parses we're confident, otherwise accept if it has class/interface decl
        try:
            javalang.parse.parse(code)
            return True
        except Exception:
            keywords = ("class ", "interface ", "enum ", "record ")
            return any(k in code for k in keywords)


def update_file_review_with_fix(file_review: FileReview, outcome: FixOutcome) -> None:
    """Merge a FixOutcome into a FileReview record."""
    file_review.applied_issue_ids = outcome.applied_ids
    file_review.skipped_issue_ids = outcome.skipped_ids
    file_review.fix_confidence = outcome.confidence
    file_review.fix_risk_level = outcome.risk_level
    file_review.rationale = outcome.rationale
    file_review.fixed = outcome.fixed_code is not None
