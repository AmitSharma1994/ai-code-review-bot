"""Lint / static analysis runner.

For Java projects, we wire in two best-effort tools if available:
- `checkstyle` via Maven plugin (`mvn checkstyle:check`)
- SpotBugs (`mvn spotbugs:check`)
For Python side, `pylint` runs on this codebase.
"""
from __future__ import annotations

from pathlib import Path

from ..core.config import Settings
from ..models import BuildResult
from .subprocess_runner import run_command


class LintRunner:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def run_java_lint(self, project_root: Path, build_tool: str) -> list[BuildResult]:
        results: list[BuildResult] = []
        if build_tool == "maven":
            results.append(await run_command(
                f"{self.settings.build.maven_cmd} -q checkstyle:check -DfailOnViolation=false",
                cwd=project_root, tool="checkstyle",
                timeout_s=600,
            ))
            results.append(await run_command(
                f"{self.settings.build.maven_cmd} -q spotbugs:check -Dspotbugs.failOnError=false",
                cwd=project_root, tool="spotbugs",
                timeout_s=900,
            ))
        elif build_tool == "gradle":
            wrapper = "./gradlew" if (project_root / "gradlew").exists() else "gradle"
            results.append(await run_command(
                f"{wrapper} --no-daemon -q check -x test",
                cwd=project_root, tool="gradle-check",
                timeout_s=900,
            ))
        return results
