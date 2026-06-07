"""Prompt registry. Loads and formats prompts from `config/prompts.yaml`."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml


@lru_cache(maxsize=1)
def _load(path: str = "config/prompts.yaml") -> dict[str, str]:
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"Prompts file not found: {path}")
    with p.open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def render(name: str, **vars: Any) -> str:
    """Render the named prompt with positional-style {var} substitution.

    A non-strict format is used (missing values become empty string) so partial
    contexts don't blow up the pipeline.
    """
    tpl = _load()[name]
    return tpl.format_map(_SafeDict(vars))


class _SafeDict(dict):
    def __missing__(self, key: str) -> str:  # noqa: D401
        return ""


def system(name: str) -> str:
    return _load()[name]
