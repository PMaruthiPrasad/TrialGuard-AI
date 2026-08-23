"""Bounded retry with exponential backoff and jitter.

Deliberately bounded: there is no unlimited retry path anywhere in this codebase.
"""

from __future__ import annotations

import asyncio
import random
from collections.abc import Awaitable, Callable
from typing import TypeVar

from app.llm.base import LLMCallError, LLMConfigurationError
from app.logging_config import get_logger

log = get_logger(__name__)

T = TypeVar("T")


async def with_retries(
    operation: Callable[[], Awaitable[T]],
    *,
    max_attempts: int = 3,
    base_delay: float = 0.5,
    max_delay: float = 8.0,
    on_retry: Callable[[int, Exception], None] | None = None,
) -> T:
    """Run ``operation`` up to ``max_attempts`` times.

    Configuration errors are never retried - re-running them cannot help.
    """
    attempts = max(1, max_attempts)
    last_error: Exception | None = None

    for attempt in range(1, attempts + 1):
        try:
            return await operation()
        except LLMConfigurationError:
            raise
        except LLMCallError as exc:
            if not exc.retryable:
                raise
            last_error = exc
        except TimeoutError as exc:
            last_error = exc
        except Exception as exc:  # noqa: BLE001 - provider SDKs raise many types
            last_error = exc

        if attempt == attempts:
            break
        delay = min(max_delay, base_delay * (2 ** (attempt - 1)))
        delay += random.uniform(0, delay * 0.25)
        log.warning("llm_retry", attempt=attempt, max_attempts=attempts, error=str(last_error))
        if on_retry is not None:
            on_retry(attempt, last_error)  # type: ignore[arg-type]
        await asyncio.sleep(delay)

    assert last_error is not None
    raise LLMCallError(f"failed after {attempts} attempt(s): {last_error}") from last_error
