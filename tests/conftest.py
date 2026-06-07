"""Pytest fixtures."""
from __future__ import annotations

import os
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def _isolate_env(monkeypatch, tmp_path):
    """Each test runs with predictable env (no live API calls)."""
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    monkeypatch.setenv("GITHUB_TOKEN", "")
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/15")
    monkeypatch.setenv("WORK_DIR", str(tmp_path))
    monkeypatch.setenv("AUDIT_LOG_PATH", str(tmp_path / "audit.log"))
    # Force re-creating the cached settings
    from code_review_bot.core.config import get_settings
    get_settings.cache_clear()  # type: ignore[attr-defined]
    yield


@pytest.fixture
def sample_java(tmp_path: Path) -> Path:
    """Create a small Spring-style Java file with intentional issues."""
    src = tmp_path / "Sample.java"
    src.write_text(
        """
package com.example;

public class Sample {
    public static final String PASSWORD = "hunter2-very-secret";

    public String find(String name) {
        Statement st = null;
        return st.executeQuery("SELECT * FROM u WHERE n='" + name + "'");
    }

    public void log(String s) {
        System.out.println("got: " + s);
    }

    public void swallow() {
        try { Integer.parseInt("x"); } catch (Exception e) {}
    }
}
""".strip(),
        encoding="utf-8",
    )
    return src
