"""Pydantic domain models — single source of truth for data passed between stages."""
from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class Severity(str, Enum):
    CRITICAL = "CRITICAL"
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    INFO = "INFO"


class Category(str, Enum):
    BUG = "bug"
    SECURITY = "security"
    PERFORMANCE = "performance"
    MEMORY_LEAK = "memory_leak"
    BAD_PRACTICE = "bad_practice"
    CODE_SMELL = "code_smell"
    SOLID_VIOLATION = "solid_violation"
    NAMING = "naming"
    THREAD_SAFETY = "thread_safety"
    EXCEPTION_HANDLING = "exception_handling"
    DUPLICATE_CODE = "duplicate_code"
    SQL_INJECTION = "sql_injection"
    HARDCODED_SECRET = "hardcoded_secret"
    LOGGING = "logging"
    API_DESIGN = "api_design"
    TEST_COVERAGE = "test_coverage"


class Issue(BaseModel):
    id: str
    category: Category
    severity: Severity
    title: str
    description: str
    line_start: int = 0
    line_end: int = 0
    code_snippet: str = ""
    recommendation: str = ""
    confidence: float = Field(0.5, ge=0.0, le=1.0)
    file_path: str = ""


class FileReview(BaseModel):
    file_path: str
    issues: list[Issue] = Field(default_factory=list)
    chunks_reviewed: int = 0
    bytes: int = 0
    sha_before: str | None = None
    sha_after: str | None = None
    fixed: bool = False
    applied_issue_ids: list[str] = Field(default_factory=list)
    skipped_issue_ids: list[str] = Field(default_factory=list)
    re_review_verdict: str = "PENDING"  # PASS | FAIL | PENDING
    fix_confidence: float = 0.0
    fix_risk_level: str = "LOW"
    rationale: str = ""


class BuildResult(BaseModel):
    tool: str  # "maven" | "gradle" | "lint"
    success: bool
    duration_s: float
    stdout_tail: str = ""
    stderr_tail: str = ""
    tests_passed: int = 0
    tests_failed: int = 0
    tests_skipped: int = 0


class RiskAnalysis(BaseModel):
    overall_risk: str = "LOW"
    security_summary: str = ""
    performance_summary: str = ""
    stability_summary: str = ""
    key_findings: list[str] = Field(default_factory=list)
    recommended_actions: list[str] = Field(default_factory=list)


class ReviewRequest(BaseModel):
    repo_url: str
    branch: str = "main"
    auto_fix: bool = True
    open_pr: bool = True
    notify_emails: list[str] = Field(default_factory=list)
    incremental: bool = True
    human_approval: bool = False
    base_sha: Optional[str] = None  # for incremental reviews


class ReviewResult(BaseModel):
    request: ReviewRequest
    started_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    finished_at: Optional[datetime] = None
    repo: str = ""
    sha: str = ""
    branch_pushed: Optional[str] = None
    pr_url: Optional[str] = None
    file_reviews: list[FileReview] = Field(default_factory=list)
    build_results: list[BuildResult] = Field(default_factory=list)
    risk: Optional[RiskAnalysis] = None
    report_html_path: Optional[str] = None
    report_md_path: Optional[str] = None
    diff_path: Optional[str] = None
    success: bool = False
    error: Optional[str] = None

    @property
    def issue_count(self) -> int:
        return sum(len(fr.issues) for fr in self.file_reviews)

    @property
    def fixed_count(self) -> int:
        return sum(len(fr.applied_issue_ids) for fr in self.file_reviews)
