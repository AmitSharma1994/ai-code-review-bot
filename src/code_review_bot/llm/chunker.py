"""AST-aware Java chunker.

Splits a Java file into semantically coherent chunks within a token budget.

Strategy:
1. Parse with `javalang`. If parsing fails, fall back to line-window chunking.
2. For each top-level type declaration, walk methods/inner-classes.
3. Greedily pack methods into a chunk until `chunk_tokens` would be exceeded; emit a chunk.
4. Each chunk carries its `line_offset` so issue line numbers map back to the original file.

Token estimation uses `tiktoken` with a generic encoding; this is approximate but sufficient
because Groq enforces its own limits on the server side.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

import javalang  # type: ignore
import tiktoken

from ..core.exceptions import JavaParseError

_ENCODING = tiktoken.get_encoding("cl100k_base")


def _count_tokens(text: str) -> int:
    return len(_ENCODING.encode(text, disallowed_special=()))


@dataclass
class JavaChunk:
    file_path: str
    code: str
    line_offset: int  # 1-based line number where chunk starts in original file
    line_end: int     # 1-based inclusive
    chunk_index: int = 0
    chunk_total: int = 0
    context_summary: str = ""

    @property
    def token_estimate(self) -> int:
        return _count_tokens(self.code)


@dataclass
class ParsedJavaFile:
    file_path: str
    package: str = ""
    imports: list[str] = field(default_factory=list)
    classes: list[str] = field(default_factory=list)
    methods: list[str] = field(default_factory=list)
    raw: str = ""
    parsed_ok: bool = True


class JavaChunker:
    """Splits Java source into chunks <= max_tokens with overlap."""

    def __init__(self, max_tokens: int = 2500, overlap_tokens: int = 200) -> None:
        self.max_tokens = max_tokens
        self.overlap_tokens = overlap_tokens

    # ---------- public API ----------
    def parse(self, file_path: str, code: str) -> ParsedJavaFile:
        info = ParsedJavaFile(file_path=file_path, raw=code)
        try:
            tree = javalang.parse.parse(code)
        except (javalang.parser.JavaSyntaxError, javalang.tokenizer.LexerError, Exception):
            info.parsed_ok = False
            return info
        if tree.package:
            info.package = tree.package.name
        info.imports = [imp.path for imp in (tree.imports or [])]
        for _, type_decl in tree.filter(javalang.tree.TypeDeclaration):
            info.classes.append(type_decl.name)
            for method in getattr(type_decl, "methods", []) or []:
                info.methods.append(method.name)
        return info

    def chunk(self, file_path: str, code: str) -> list[JavaChunk]:
        info = self.parse(file_path, code)
        if not info.parsed_ok:
            chunks = list(self._line_window_chunks(file_path, code))
        else:
            chunks = list(self._semantic_chunks(file_path, code))
            if not chunks:
                chunks = list(self._line_window_chunks(file_path, code))
        total = len(chunks)
        ctx = self._summary(info)
        for i, ch in enumerate(chunks):
            ch.chunk_index = i + 1
            ch.chunk_total = total
            ch.context_summary = ctx
        return chunks

    # ---------- internals ----------
    def _summary(self, info: ParsedJavaFile) -> str:
        parts = []
        if info.package:
            parts.append(f"package {info.package};")
        if info.classes:
            parts.append("classes: " + ", ".join(info.classes[:8]))
        if info.methods:
            parts.append("methods: " + ", ".join(info.methods[:16]))
        if info.imports:
            parts.append("imports: " + ", ".join(info.imports[:10]))
        return " | ".join(parts)

    def _semantic_chunks(self, file_path: str, code: str) -> Iterable[JavaChunk]:
        """Split on method boundaries within the source.

        We re-tokenise with javalang to find each method's start line; then we slice the raw
        source accordingly. The header (package + imports + class signatures) is prepended to
        every chunk to preserve type context.
        """
        try:
            tree = javalang.parse.parse(code)
        except Exception as exc:  # pragma: no cover - parsed_ok already False above
            raise JavaParseError(str(exc))

        lines = code.splitlines(keepends=True)
        n_lines = len(lines)

        # Build header (package + imports) — kept small so it fits in every chunk.
        header_end = 0
        for i, line in enumerate(lines, start=1):
            stripped = line.strip()
            if stripped.startswith("package ") or stripped.startswith("import "):
                header_end = i
            elif stripped.startswith("public ") or stripped.startswith("class ") or stripped.startswith("interface "):
                break
        header = "".join(lines[:header_end])

        # Extract method line ranges
        method_ranges: list[tuple[int, int, str]] = []
        for path, method in tree.filter(javalang.tree.MethodDeclaration):
            if not method.position:
                continue
            start = method.position.line
            # Heuristic end: next method's start - 1, otherwise EOF
            method_ranges.append((start, n_lines, method.name))
        method_ranges.sort()
        for i in range(len(method_ranges) - 1):
            s, _, name = method_ranges[i]
            method_ranges[i] = (s, method_ranges[i + 1][0] - 1, name)

        if not method_ranges:
            yield from self._line_window_chunks(file_path, code)
            return

        # Pack methods greedily
        current_lines: list[str] = []
        current_start = method_ranges[0][0]
        current_end = current_start
        current_tokens = _count_tokens(header)

        def emit() -> JavaChunk:
            payload = header + "".join(current_lines)
            return JavaChunk(
                file_path=file_path,
                code=payload,
                line_offset=current_start,
                line_end=current_end,
            )

        for start, end, _name in method_ranges:
            block = "".join(lines[start - 1:end])
            block_tokens = _count_tokens(block)
            if current_lines and current_tokens + block_tokens > self.max_tokens:
                yield emit()
                current_lines = []
                current_start = start
                current_tokens = _count_tokens(header)
            if not current_lines:
                current_start = start
            current_lines.append(block)
            current_end = end
            current_tokens += block_tokens

        if current_lines:
            yield emit()

    def _line_window_chunks(self, file_path: str, code: str) -> Iterable[JavaChunk]:
        """Fallback: simple sliding window over lines."""
        lines = code.splitlines(keepends=True)
        n = len(lines)
        if n == 0:
            return
        # Estimate ~4 chars per token, so window ~ max_tokens * 4 chars
        approx_chars = self.max_tokens * 4
        i = 0
        while i < n:
            buf: list[str] = []
            chars = 0
            start = i + 1
            while i < n and chars < approx_chars:
                buf.append(lines[i])
                chars += len(lines[i])
                i += 1
            yield JavaChunk(
                file_path=file_path,
                code="".join(buf),
                line_offset=start,
                line_end=i,
            )
            # overlap
            overlap_chars = self.overlap_tokens * 4
            if i < n and overlap_chars:
                back_chars = 0
                back = i
                while back > 0 and back_chars < overlap_chars:
                    back -= 1
                    back_chars += len(lines[back])
                i = max(back, i - 1)
