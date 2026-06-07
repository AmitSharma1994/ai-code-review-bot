"""Retry helpers using tenacity. Centralised so all callers have consistent backoff."""
from __future__ import annotations

from typing import Any, Callable

from tenacity import (
    AsyncRetrying,
    RetryError,
    Retrying,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential_jitter,
)

from .exceptions import GroqAPIError, GroqRateLimitError


def make_async_retry(max_attempts: int = 5) -> AsyncRetrying:
    return AsyncRetrying(
        stop=stop_after_attempt(max_attempts),
        wait=wait_exponential_jitter(initial=1, max=30, jitter=2),
        retry=retry_if_exception_type((GroqAPIError, GroqRateLimitError, ConnectionError, TimeoutError)),
        reraise=True,
    )


def make_sync_retry(max_attempts: int = 3) -> Retrying:
    return Retrying(
        stop=stop_after_attempt(max_attempts),
        wait=wait_exponential_jitter(initial=1, max=15, jitter=1),
        reraise=True,
    )


def safe_call(fn: Callable[..., Any], *args: Any, attempts: int = 3, **kwargs: Any) -> Any:
    """Run a sync function with retries; return None on persistent failure."""
    try:
        for attempt in make_sync_retry(attempts):
            with attempt:
                return fn(*args, **kwargs)
    except RetryError:
        return None
