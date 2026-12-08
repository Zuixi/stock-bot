"""Shared HTTP/parsing primitives for external data providers."""

from __future__ import annotations

import asyncio
import time
from functools import cache as singleton
from typing import Any

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"


def safe_float(v: Any) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def safe_int(v: Any) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


class AsyncThrottle:
    def __init__(self, interval: float = 0.3) -> None:
        self._interval, self._last, self._lock = interval, 0.0, asyncio.Lock()

    async def wait(self) -> None:
        async with self._lock:
            if (gap := self._interval - (time.monotonic() - self._last)) > 0:
                await asyncio.sleep(gap)
            self._last = time.monotonic()


__all__ = ["UA", "AsyncThrottle", "safe_float", "safe_int", "singleton"]
