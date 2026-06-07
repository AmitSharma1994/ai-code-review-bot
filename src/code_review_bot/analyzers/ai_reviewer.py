"""AI-powered Java reviewer.

Uses the Groq client to review chunks and aggregate issues per file. Each issue line number
is mapped from chunk-relative back to file-relative.
"""
from __future__ import annotations

import asyncio
import hashlib
from typing import Sequence

from ..core.config import Settings
from ..core.exceptions import GroqAPIError
from ..core.logging import get_logger
from ..llm import prompts
from ..llm.chunker import JavaChunk, JavaChunker
from ..llm.groq_client import GroqClient
from ..models import Category, Issue, Severity
from .base import Analyzer

log = get_logger(__name__)


class AIReviewer(Analyzer):
    name = "ai_reviewer"

    def __init__(self, groq: GroqClient, settings: Settings, repo_label: str = "") -> None:
        self.groq = groq
        self.settings = settings
        self.repo_label = repo_label
        self.chunker = JavaChunker(
            max_tokens=settings.pipeline.chunk_tokens,
            overlap_tokens=settings.pipeline.chunk_overlap_tokens,
        )

    async def analyze(self, file_path: str, code: str) -> Sequence[Issue]:
        chunks = self.chunker.chunk(file_path, code)
        if not chunks:
            return []
        sem = asyncio.Semaphore(self.settings.pipeline.max_concurrent_files)

        async def _review_chunk(chunk: JavaChunk) -> list[Issue]:
            async with sem:
                return await self._review_one(chunk)

        results = await asyncio.gather(*(_review_chunk(c) for c in chunks), return_exceptions=True)
        issues: list[Issue] = []
        for r in results:
            if isinstance(r, BaseException):
                log.warning("ai_reviewer.chunk_failed", file=file_path, error=str(r))
                continue
            issues.extend(r)
        return self._dedup(issues)

    # -------------------- internals --------------------
    async def _review_one(self, chunk: JavaChunk) -> list[Issue]:
        sys_msg = prompts.system("review_system")
        user_msg = prompts.render(
            "review_user",
            repo=self.repo_label,
            file_path=chunk.file_path,
            chunk_index=chunk.chunk_index,
            chunk_total=chunk.chunk_total,
            line_offset=chunk.line_offset,
            line_end_offset=chunk.line_end,
            context_summary=chunk.context_summary,
            code=chunk.code,
        )
        try:
            data = await self.groq.chat_json(sys_msg, user_msg, model=self.settings.groq.model)
        except GroqAPIError as exc:
            log.warning("ai_reviewer.groq_failed", file=chunk.file_path, error=str(exc))
            return []
        return self._parse_issues(data, chunk)

    def _parse_issues(self, data: dict, chunk: JavaChunk) -> list[Issue]:
        out: list[Issue] = []
        for raw in data.get("issues", []) or []:
            try:
                category = Category(raw.get("category", "code_smell"))
            except ValueError:
                category = Category.CODE_SMELL
            try:
                severity = Severity(raw.get("severity", "LOW"))
            except ValueError:
                severity = Severity.LOW
            line_start = int(raw.get("line_start") or 0)
            line_end = int(raw.get("line_end") or line_start)
            # The model is instructed to use absolute line numbers, but tolerate chunk-local
            # responses too: if reported lines are below the chunk's start, treat them as
            # 1-based relative to the chunk and shift into the chunk's absolute range.
            if 0 < line_start < chunk.line_offset:
                shift = chunk.line_offset - 1
                line_start += shift
                line_end += shift
            line_end = max(line_end, line_start)

            title = (raw.get("title") or "").strip()
            description = (raw.get("description") or "").strip()
            stable = hashlib.sha1(
                f"{chunk.file_path}|{category.value}|{line_start}|{title}".encode("utf-8")
            ).hexdigest()[:12]
            out.append(
                Issue(
                    id=raw.get("id") or stable,
                    category=category,
                    severity=severity,
                    title=title or f"{category.value} issue",
                    description=description,
                    line_start=line_start,
                    line_end=line_end,
                    code_snippet=str(raw.get("code_snippet", ""))[:2000],
                    recommendation=str(raw.get("recommendation", ""))[:2000],
                    confidence=float(raw.get("confidence", 0.5)),
                    file_path=chunk.file_path,
                )
            )
        return out

    @staticmethod
    def _dedup(issues: list[Issue]) -> list[Issue]:
        seen: dict[str, Issue] = {}
        for it in issues:
            key = it.id
            if key not in seen or seen[key].confidence < it.confidence:
                seen[key] = it
        return list(seen.values())
