"""Gradle runner."""
from __future__ import annotations

import os
from pathlib import Path

from ..core.config import Settings
from ..models import BuildResult
from .subprocess_runner import run_command


class GradleRunner:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def _cmd(self, project_root: Path) -> str:
        wrapper = project_root / ("gradlew.bat" if os.name == "nt" else "gradlew")
        if wrapper.exists():
            return self.settings.build.gradle_cmd
        return "gradle --no-daemon -q"

    async def assemble(self, project_root: Path) -> BuildResult:
        cmd = f"{self._cmd(project_root)} assemble -x test"
        return await run_command(cmd, cwd=project_root, tool="gradle-assemble",
                                 timeout_s=self.settings.build.test_timeout_s)

    async def test(self, project_root: Path) -> BuildResult:
        cmd = f"{self._cmd(project_root)} test"
        result = await run_command(cmd, cwd=project_root, tool="gradle-test",
                                   timeout_s=self.settings.build.test_timeout_s)
        # Best-effort test count parsing from build/test-results not implemented here; keep zeros.
        return result
