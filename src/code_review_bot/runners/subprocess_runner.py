"""Generic subprocess runner used by Maven/Gradle/Lint runners."""
from __future__ import annotations

import asyncio
import shlex
import time
from pathlib import Path

from ..core.logging import get_logger
from ..models import BuildResult

log = get_logger(__name__)


async def run_command(
    cmd: str,
    cwd: Path,
    *,
    tool: str,
    timeout_s: int = 1800,
    env: dict[str, str] | None = None,
) -> BuildResult:
    """Run a shell command asynchronously and return a BuildResult."""
    start = time.monotonic()
    log.info("runner.start", tool=tool, cmd=cmd, cwd=str(cwd))
    args = shlex.split(cmd, posix=False) if cwd is None else cmd
    try:
        proc = await asyncio.create_subprocess_shell(
            args if isinstance(args, str) else cmd,
            cwd=str(cwd),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=env,
        )
        try:
            stdout_bytes, stderr_bytes = await asyncio.wait_for(proc.communicate(), timeout=timeout_s)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            return BuildResult(
                tool=tool,
                success=False,
                duration_s=time.monotonic() - start,
                stdout_tail="",
                stderr_tail=f"timeout after {timeout_s}s",
            )
        stdout = stdout_bytes.decode("utf-8", errors="replace")
        stderr = stderr_bytes.decode("utf-8", errors="replace")
        success = proc.returncode == 0
        result = BuildResult(
            tool=tool,
            success=success,
            duration_s=time.monotonic() - start,
            stdout_tail=stdout[-4000:],
            stderr_tail=stderr[-4000:],
        )
        log.info(
            "runner.done", tool=tool, rc=proc.returncode,
            duration_s=round(result.duration_s, 2), success=success,
        )
        return result
    except FileNotFoundError as exc:
        return BuildResult(
            tool=tool, success=False,
            duration_s=time.monotonic() - start, stderr_tail=f"executable not found: {exc}",
        )
    except Exception as exc:  # pragma: no cover
        return BuildResult(
            tool=tool, success=False,
            duration_s=time.monotonic() - start, stderr_tail=f"{type(exc).__name__}: {exc}",
        )
