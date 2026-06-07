"""Common base for analyzers that produce Issue lists."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Sequence

from ..models import Issue


class Analyzer(ABC):
    name: str = "analyzer"

    @abstractmethod
    async def analyze(self, file_path: str, code: str) -> Sequence[Issue]:  # pragma: no cover
        ...
