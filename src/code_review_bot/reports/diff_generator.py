"""Before/after diff generator using the standard library."""
from __future__ import annotations

import difflib
from pathlib import Path
from typing import Iterable


def unified_diff(
    file_path: str,
    before: str,
    after: str,
    n: int = 3,
) -> str:
    diff = difflib.unified_diff(
        before.splitlines(keepends=True),
        after.splitlines(keepends=True),
        fromfile=f"a/{file_path}",
        tofile=f"b/{file_path}",
        n=n,
    )
    return "".join(diff)


def write_combined_diff(
    out_path: Path,
    diffs: Iterable[tuple[str, str, str]],
) -> Path:
    """Write a combined `.patch` from (file_path, before, after) tuples."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as fh:
        for file_path, before, after in diffs:
            d = unified_diff(file_path, before, after)
            if d:
                fh.write(d)
                if not d.endswith("\n"):
                    fh.write("\n")
    return out_path
