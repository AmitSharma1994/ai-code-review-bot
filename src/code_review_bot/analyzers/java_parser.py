"""Filesystem helpers to discover Java files inside a (multi-module) project."""
from __future__ import annotations

import fnmatch
from pathlib import Path
from typing import Iterable

DEFAULT_SKIP = (
    "**/target/**", "**/build/**", "**/out/**", "**/.gradle/**",
    "**/generated-sources/**", "**/generated/**",
    "**/node_modules/**", "**/.git/**",
)


def discover_java_files(root: Path, skip_globs: Iterable[str] = ()) -> list[Path]:
    """Walk `root` and return all `.java` files, honouring skip globs."""
    skip = list(DEFAULT_SKIP) + list(skip_globs)
    results: list[Path] = []
    for path in root.rglob("*.java"):
        rel = str(path.relative_to(root)).replace("\\", "/")
        if any(fnmatch.fnmatch(rel, pat) or fnmatch.fnmatch("/" + rel, pat) for pat in skip):
            continue
        results.append(path)
    results.sort()
    return results


def detect_build_tool(root: Path) -> str:
    """Return 'maven', 'gradle' or 'unknown'."""
    if (root / "pom.xml").exists():
        return "maven"
    if (root / "build.gradle").exists() or (root / "build.gradle.kts").exists() or (root / "settings.gradle").exists():
        return "gradle"
    # multi-module: search one level deeper
    for child in root.iterdir():
        if child.is_dir():
            if (child / "pom.xml").exists():
                return "maven"
            if (child / "build.gradle").exists() or (child / "build.gradle.kts").exists():
                return "gradle"
    return "unknown"
