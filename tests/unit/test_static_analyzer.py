"""Tests for static analyzer (deterministic, no LLM)."""
from __future__ import annotations

import asyncio

from code_review_bot.analyzers import StaticAnalyzer
from code_review_bot.models import Category, Severity


def test_static_analyzer_detects_secrets(sample_java):
    analyzer = StaticAnalyzer()
    code = sample_java.read_text(encoding="utf-8")
    issues = asyncio.run(analyzer.analyze("Sample.java", code))
    cats = {i.category for i in issues}
    assert Category.HARDCODED_SECRET in cats
    assert Category.SQL_INJECTION in cats
    assert Category.LOGGING in cats
    assert Category.BAD_PRACTICE in cats
    sevs = {i.severity for i in issues}
    assert Severity.CRITICAL in sevs


def test_static_analyzer_clean_file():
    analyzer = StaticAnalyzer()
    code = "public class Empty { }\n"
    issues = asyncio.run(analyzer.analyze("Empty.java", code))
    assert issues == []
