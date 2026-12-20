"""In-process sliding-window IP rate limiter for public API endpoints."""

from __future__ import annotations

import math
import time
from collections import defaultdict, deque
from threading import Lock

from fastapi import Request

from andaaz.errors import RateLimitError


def extract_client_ip(request: Request) -> str:
    """Resolve caller IP from X-Forwarded-For (first hop) or direct socket address."""
    forwarded = request.headers.get("x-forwarded-for", "").strip()
    if forwarded:
        first = forwarded.split(",", 1)[0].strip()
        if first:
            return first
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


class SlidingWindowLimiter:
    """Thread-safe per-key sliding-window rate limiter."""

    def __init__(self, max_requests: int, window_seconds: float = 60.0) -> None:
        self._max_requests = max(1, max_requests)
        self._window_seconds = window_seconds
        self._buckets: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def check(self, key: str) -> None:
        """Record a request for ``key`` or raise RateLimitError if the window is full."""
        now = time.monotonic()
        cutoff = now - self._window_seconds
        with self._lock:
            bucket = self._buckets[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self._max_requests:
                retry_after = max(1, math.ceil(bucket[0] + self._window_seconds - now))
                raise RateLimitError(
                    f"Rate limit exceeded ({self._max_requests} requests per minute). "
                    f"Try again in {retry_after}s.",
                    retry_after_s=retry_after,
                )
            bucket.append(now)
