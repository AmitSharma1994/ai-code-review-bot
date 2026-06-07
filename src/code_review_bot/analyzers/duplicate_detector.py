"""Cheap duplicate-code detector using sliding hash windows over normalized lines."""
from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from typing import Iterable

from ..models import Category, Issue, Severity

_NORMALIZE = re.compile(r"\s+")


def _normalize(line: str) -> str:
    s = line.strip()
    if not s or s.startswith("//") or s.startswith("*") or s.startswith("/*"):
        return ""
    s = _NORMALIZE.sub(" ", s)
    return s


def detect_duplicates(files: Iterable[tuple[str, str]], window: int = 6) -> list[Issue]:
    """Find code blocks of `window` non-empty normalized lines that repeat across the corpus."""
    fingerprints: dict[str, list[tuple[str, int]]] = defaultdict(list)
    file_index: dict[str, list[str]] = {}
    for file_path, code in files:
        norm: list[str] = []
        line_no: list[int] = []
        for i, line in enumerate(code.splitlines(), start=1):
            n = _normalize(line)
            if n:
                norm.append(n)
                line_no.append(i)
        file_index[file_path] = norm
        for i in range(len(norm) - window + 1):
            block = "\n".join(norm[i:i + window])
            digest = hashlib.sha1(block.encode("utf-8")).hexdigest()
            fingerprints[digest].append((file_path, line_no[i]))

    issues: list[Issue] = []
    for digest, occurrences in fingerprints.items():
        if len(occurrences) < 2:
            continue
        # Group by file for nicer reporting
        by_file: dict[str, list[int]] = defaultdict(list)
        for fp, ln in occurrences:
            by_file[fp].append(ln)
        if len(by_file) < 2 and all(len(v) < 2 for v in by_file.values()):
            continue
        first_file, first_lines = next(iter(by_file.items()))
        ln = first_lines[0]
        issues.append(
            Issue(
                id=f"dup-{digest[:10]}",
                category=Category.DUPLICATE_CODE,
                severity=Severity.MEDIUM,
                title=f"Duplicated block of {window} lines (across {len(occurrences)} locations)",
                description=(
                    "Duplicated logic detected. Consider extracting a method/util to remove "
                    "the repeated block. Locations: "
                    + "; ".join(f"{f}:{','.join(map(str, ls))}" for f, ls in by_file.items())
                ),
                line_start=ln,
                line_end=ln + window - 1,
                code_snippet="",
                recommendation="Extract the duplicated block into a shared helper.",
                confidence=0.75,
                file_path=first_file,
            )
        )
    return issues
