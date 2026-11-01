"""In-process sliding-window rate limiter.

Limitation (documented in SECURITY.md): counters live in one process. With several
API instances, move this to Redis so limits are shared.
"""

from __future__ import annotations

import time
from collections import deque
from collections.abc import Callable
from threading import Lock

from app.core.errors import AppError


class RateLimitedError(AppError):
    status_code = 429
    code = "RATE_LIMITED"
    title = "Too many requests"

    def __init__(self, retry_after: int) -> None:
        super().__init__("Too many attempts. Please wait and try again.")
        self.retry_after = retry_after
        self.headers = {"Retry-After": str(retry_after)}


class RateLimiter:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._events: dict[str, deque[float]] = {}
        self._lock = Lock()
        self._clock = clock

    def hit(self, key: str, limit: int, window_seconds: int) -> None:
        """Record an attempt; raise RateLimitedError when the limit is exceeded."""
        now = self._clock()
        with self._lock:
            events = self._events.setdefault(key, deque())
            while events and events[0] <= now - window_seconds:
                events.popleft()
            if len(events) >= limit:
                retry_after = int(events[0] + window_seconds - now) + 1
                raise RateLimitedError(retry_after)
            events.append(now)
            if len(self._events) > 50_000:  # bound memory under abuse
                self._evict(now, window_seconds)

    def reset(self, key: str) -> None:
        with self._lock:
            self._events.pop(key, None)

    def _evict(self, now: float, window_seconds: int) -> None:
        for k in [k for k, v in self._events.items() if not v or v[-1] <= now - window_seconds]:
            del self._events[k]
