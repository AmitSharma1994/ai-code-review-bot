"""Tests for the AST chunker."""
from __future__ import annotations

from code_review_bot.llm.chunker import JavaChunker


def test_chunker_handles_invalid_java():
    chunker = JavaChunker(max_tokens=200, overlap_tokens=20)
    chunks = chunker.chunk("Bad.java", "this is not java { ;;; ")
    assert len(chunks) >= 1
    assert chunks[0].chunk_index == 1
    assert chunks[0].chunk_total >= 1


def test_chunker_parses_simple_class():
    code = """
package x;

public class A {
    public int add(int a, int b) { return a + b; }

    public int mul(int a, int b) { return a * b; }
}
""".strip()
    chunker = JavaChunker(max_tokens=2000, overlap_tokens=50)
    info = chunker.parse("A.java", code)
    assert info.parsed_ok
    assert info.package == "x"
    assert "A" in info.classes
    assert {"add", "mul"} <= set(info.methods)
    chunks = chunker.chunk("A.java", code)
    assert chunks
    assert all(c.file_path == "A.java" for c in chunks)
