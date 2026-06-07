"""Tests for Groq client (uses respx to mock httpx)."""
from __future__ import annotations

import httpx
import pytest
import respx

from code_review_bot.core.config import GroqConfig
from code_review_bot.core.exceptions import GroqAPIError
from code_review_bot.llm.groq_client import GroqClient


@pytest.mark.asyncio
@respx.mock
async def test_chat_json_parses_response():
    cfg = GroqConfig(rate_limit_rpm=120, max_retries=2)
    body = {
        "choices": [
            {"message": {"content": '{"issues":[{"id":"x","category":"bug","severity":"LOW","title":"t","description":"d","line_start":1,"line_end":1,"confidence":0.5}]}'}}
        ]
    }
    respx.post("https://api.groq.com/openai/v1/chat/completions").mock(
        return_value=httpx.Response(200, json=body)
    )
    async with GroqClient("test-key", cfg) as client:
        data = await client.chat_json("sys", "user")
    assert data["issues"][0]["category"] == "bug"


@pytest.mark.asyncio
@respx.mock
async def test_chat_json_raises_on_4xx():
    cfg = GroqConfig(rate_limit_rpm=120, max_retries=1)
    respx.post("https://api.groq.com/openai/v1/chat/completions").mock(
        return_value=httpx.Response(400, json={"error": "bad"})
    )
    async with GroqClient("test-key", cfg) as client:
        with pytest.raises(GroqAPIError):
            await client.chat_json("sys", "user")
