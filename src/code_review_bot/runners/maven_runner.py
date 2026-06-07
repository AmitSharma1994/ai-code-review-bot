"""Maven runner."""
from __future__ import annotations

import re
from pathlib import Path

from ..core.config import Settings
from ..models import BuildResult
from .subprocess_runner import run_command

_MVN_TEST_LINE = re.compile(
    r"Tests run:\s*(\d+),\s*Failures:\s*(\d+),\s*Errors:\s*(\d+),\s*Skipped:\s*(\d+)"
)


class MavenRunner:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def compile(self, project_root: Path) -> BuildResult:
        return await run_command(
            f"{self.settings.build.maven_cmd} -DskipTests package",
            cwd=project_root, tool="maven-compile",
            timeout_s=self.settings.build.test_timeout_s,
        )

    async def test(self, project_root: Path) -> BuildResult:
        result = await run_command(
            f"{self.settings.build.maven_cmd} test",
            cwd=project_root, tool="maven-test",
            timeout_s=self.settings.build.test_timeout_s,
        )
        passed = failed = skipped = 0
        for m in _MVN_TEST_LINE.finditer(result.stdout_tail):
            run_, fail_, err_, skip_ = map(int, m.groups())
            passed += run_ - fail_ - err_
            failed += fail_ + err_
            skipped += skip_
        result.tests_passed = passed
        result.tests_failed = failed
        result.tests_skipped = skipped
        return result
