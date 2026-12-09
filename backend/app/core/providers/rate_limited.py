"""Throttled + retried base class for synchronous third-party SDKs."""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from collections.abc import Callable
from typing import Any

logger = logging.getLogger(__name__)


class RateLimitedSyncProvider:
    """Serialize sync SDK calls through a throttle window with retry on failure."""

    request_interval: float = 0.5
    max_retries: int = 3
    retry_backoff_seconds: float = 1.0

    def __init__(self) -> None:
        self._last_request_time, self._throttle_lock = 0.0, threading.Lock()

    def invoke_sync(self, api_name: str, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        cls = type(self).__name__
        for attempt in range(1, self.max_retries + 1):
            try:
                # Hold lock ONLY to reserve the next leaky-bucket slot (microseconds);
                # release BEFORE sleeping and network I/O so concurrent callers overlap HTTP RT.
                with self._throttle_lock:
                    now = time.monotonic()
                    target = max(now, self._last_request_time + self.request_interval)
                    self._last_request_time = target
                wait = target - now
                if wait > 0:
                    time.sleep(wait)
                res = fn(*args, **kwargs)
                return self.normalize_result(res)
            except Exception as exc:
                self.handle_error(api_name, exc)
                logger.warning(
                    "%s %s %d/%d failed: %s", cls, api_name, attempt, self.max_retries, exc
                )
                if attempt < self.max_retries:
                    time.sleep(self.retry_backoff_seconds * attempt)
        raise RuntimeError(f"{cls} API '{api_name}' failed after {self.max_retries} retries")

    async def invoke_async(
        self, api_name: str, fn: Callable[..., Any], *args: Any, **kwargs: Any
    ) -> Any:
        return await asyncio.to_thread(self.invoke_sync, api_name, fn, *args, **kwargs)

    def handle_error(self, api_name: str, exc: Exception) -> None:
        pass

    def normalize_result(self, result: Any) -> Any:
        return result
