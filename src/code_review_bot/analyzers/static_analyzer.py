"""Lightweight pattern-based static checks (a complement to the AI reviewer).

These are deterministic and fast — they catch low-hanging fruit (hardcoded secrets,
obvious SQL injection patterns, System.out logging) and act as a safety net even when
the LLM is unavailable.
"""
from __future__ import annotations

import hashlib
import re
from typing import Sequence

from ..models import Category, Issue, Severity
from .base import Analyzer

# Conservative regexes — false-positives are tolerable for an AI-bot, since each finding
# is sent through the LLM for re-review before being committed.
_SECRET_PATTERNS = [
    (re.compile(r"""(?i)(?:password|passwd|pwd)\s*=\s*["'][^"']{4,}["']"""), "Hardcoded password literal"),
    (re.compile(r"""(?i)api[_-]?key\s*=\s*["'][^"']{8,}["']"""), "Hardcoded API key literal"),
    (re.compile(r"""(?i)secret\s*=\s*["'][^"']{8,}["']"""), "Hardcoded secret literal"),
    (re.compile(r"""(?i)(?:aws|gcp|azure)[_-]?(?:access|secret)[_-]?key\s*=\s*["'][^"']{8,}["']"""),
     "Hardcoded cloud credential"),
    (re.compile(r"""eyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{10,}"""),
     "Possible hardcoded JWT token"),
]

_SQLI_PATTERNS = [
    # Heuristic: a `+` between the parens of execute/createQuery/createNativeQuery means
    # string concatenation building the SQL — likely SQL injection.
    (re.compile(r"""(?i)\.execute(?:Query|Update)\s*\([^)]*\+"""),
     "String-concatenated SQL passed to execute(Query|Update)"),
    (re.compile(r"""(?i)createQuery\s*\([^)]*\+"""),
     "String-concatenated JPA query"),
    (re.compile(r"""(?i)createNativeQuery\s*\([^)]*\+"""),
     "String-concatenated native query"),
]

_LOGGING_PATTERNS = [
    (re.compile(r"""\bSystem\.out\.print(?:ln|f)?\s*\("""), "Use of System.out instead of a logger"),
    (re.compile(r"""\bprintStackTrace\s*\(\s*\)"""), "Use of Throwable.printStackTrace()"),
]

_BAD_PRACTICE_PATTERNS = [
    (re.compile(r"""\bcatch\s*\(\s*Exception\s+\w+\s*\)\s*\{\s*\}"""),
     "Empty catch(Exception) — swallowing exceptions"),
    (re.compile(r"""\bThread\.sleep\s*\("""), "Thread.sleep used (consider scheduled executor)"),
]


class StaticAnalyzer(Analyzer):
    name = "static_analyzer"

    async def analyze(self, file_path: str, code: str) -> Sequence[Issue]:
        issues: list[Issue] = []
        for i, line in enumerate(code.splitlines(), start=1):
            for pat, msg in _SECRET_PATTERNS:
                if pat.search(line):
                    issues.append(self._make(file_path, i, line, Category.HARDCODED_SECRET,
                                             Severity.CRITICAL, msg,
                                             "Move the value to an environment variable or a secret manager."))
            for pat, msg in _SQLI_PATTERNS:
                if pat.search(line):
                    issues.append(self._make(file_path, i, line, Category.SQL_INJECTION,
                                             Severity.HIGH, msg,
                                             "Use parameterised queries / PreparedStatement / @Query with bind parameters."))
            for pat, msg in _LOGGING_PATTERNS:
                if pat.search(line):
                    issues.append(self._make(file_path, i, line, Category.LOGGING,
                                             Severity.LOW, msg,
                                             "Use SLF4J: `private static final Logger log = LoggerFactory.getLogger(...)`"))
            for pat, msg in _BAD_PRACTICE_PATTERNS:
                if pat.search(line):
                    issues.append(self._make(file_path, i, line, Category.BAD_PRACTICE,
                                             Severity.MEDIUM, msg,
                                             "Avoid silently swallowing exceptions; log or rethrow with context."))
        return issues

    @staticmethod
    def _make(
        file_path: str,
        line: int,
        snippet: str,
        category: Category,
        severity: Severity,
        title: str,
        recommendation: str,
    ) -> Issue:
        stable = hashlib.sha1(f"static|{file_path}|{category.value}|{line}|{title}".encode("utf-8")).hexdigest()[:12]
        return Issue(
            id=stable,
            category=category,
            severity=severity,
            title=title,
            description=title,
            line_start=line,
            line_end=line,
            code_snippet=snippet.strip()[:300],
            recommendation=recommendation,
            confidence=0.85,
            file_path=file_path,
        )
