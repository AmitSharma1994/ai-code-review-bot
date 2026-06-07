"""Async Groq client.

Wraps the Groq OpenAI-compatible Chat Completions API with:
- httpx.AsyncClient connection pooling
- token-bucket rate limiting (RPM)
- structured JSON response handling (response_format={"type":"json_object"})
- tenacity-powered retries (429 / 5xx / network)
- per-request timeout & jitter
"""
from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass
from typing import Any

import httpx
from tenacity import RetryError

from ..core.config import GroqConfig
from ..core.exceptions import GroqAPIError, GroqRateLimitError
from ..core.logging import get_logger
from ..core.retry import make_async_retry

log = get_logger(__name__)


@dataclass
class GroqMessage:
    role: str
    content: str

    def to_dict(self) -> dict[str, str]:
        return {"role": self.role, "content": self.content}


class _RateLimiter:
    """Simple async token-bucket: `rpm` tokens added per minute."""

    def __init__(self, rpm: int) -> None:
        self.capacity = max(1, rpm)
        self.tokens = float(self.capacity)
        self.refill_per_sec = self.capacity / 60.0
        self._last = time.monotonic()
        self._lock = asyncio.Lock()

    async def acquire(self) -> None:
        async with self._lock:
            now = time.monotonic()
            self.tokens = min(self.capacity, self.tokens + (now - self._last) * self.refill_per_sec)
            self._last = now
            if self.tokens < 1:
                wait = (1 - self.tokens) / self.refill_per_sec
                await asyncio.sleep(wait)
                self.tokens = 0.0
                self._last = time.monotonic()
            else:
                self.tokens -= 1


class GroqClient:
    """Thin async wrapper over Groq Chat Completions."""

    def __init__(self, api_key: str, config: GroqConfig) -> None:
        if not api_key:
            log.warning("groq.client.no_api_key", message="GROQ_API_KEY is empty; calls will fail")
        self.api_key = api_key
        self.config = config
        self._client = httpx.AsyncClient(
            base_url=config.base_url,
            timeout=httpx.Timeout(config.request_timeout_s, connect=10.0),
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            limits=httpx.Limits(max_connections=32, max_keepalive_connections=16),
        )
        self._limiter = _RateLimiter(config.rate_limit_rpm)

    async def aclose(self) -> None:
        await self._client.aclose()

    async def __aenter__(self) -> "GroqClient":
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        await self.aclose()

    # ------------------------------------------------------------------
    async def chat_json(
        self,
        system: str,
        user: str,
        *,
        model: str | None = None,
        max_tokens: int | None = None,
        temperature: float | None = None,
    ) -> dict[str, Any]:
        """Single chat completion that MUST return JSON. Returns the parsed dict."""
        payload = {
            "model": model or self.config.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": temperature if temperature is not None else self.config.temperature,
            "max_tokens": max_tokens or self.config.max_tokens,
            "response_format": {"type": "json_object"},
            "stream": False,
        }
        raw = await self._post("/chat/completions", payload)
        try:
            content = raw["choices"][0]["message"]["content"]
        except (KeyError, IndexError) as exc:
            raise GroqAPIError(f"Malformed Groq response: {exc}; body={raw}") from exc
        return self._parse_json(content)

    # ------------------------------------------------------------------
    async def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            async for attempt in make_async_retry(self.config.max_retries):
                with attempt:
                    await self._limiter.acquire()
                    log.debug("groq.request", path=path, model=payload.get("model"))
                    resp = await self._client.post(path, json=payload)
                    if resp.status_code == 429:
                        retry_after = float(resp.headers.get("retry-after", "1"))
                        log.warning("groq.rate_limited", retry_after=retry_after)
                        await asyncio.sleep(min(retry_after, 30))
                        raise GroqRateLimitError("Groq rate limited (429)")
                    if resp.status_code >= 500:
                        raise GroqAPIError(f"Groq server error {resp.status_code}: {resp.text[:200]}")
                    if resp.status_code >= 400:
                        # 4xx other than 429 = permanent failure
                        raise GroqAPIError(f"Groq client error {resp.status_code}: {resp.text[:500]}")
                    return resp.json()
        except RetryError as exc:
            raise GroqAPIError(f"Groq request exhausted retries: {exc}") from exc
        raise GroqAPIError("Groq request did not produce a response")  # pragma: no cover

    @staticmethod
    def _parse_json(content: str) -> dict[str, Any]:
        """Robust JSON parsing — tolerates accidental fences."""
        text = content.strip()
        if text.startswith("```"):
            # strip optional ```json / ``` fences
            text = text.strip("`")
            text = text.split("\n", 1)[1] if "\n" in text else text
            text = text.rsplit("```", 1)[0] if "```" in text else text
            text = text.strip()
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            # Last-resort: extract first {...} block
            start = text.find("{")
            end = text.rfind("}")
            if start != -1 and end > start:
                try:
                    return json.loads(text[start:end + 1])
                except json.JSONDecodeError:
                    pass
            raise GroqAPIError(f"Could not parse Groq JSON response: {exc}") from exc
