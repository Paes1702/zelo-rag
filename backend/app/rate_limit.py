import time
from collections import defaultdict

from fastapi import HTTPException, status


class InMemoryRateLimiter:
    """Per-process token-bucket rate limiter, keyed by API key.

    Does not coordinate across multiple backend replicas — see README.
    """

    def __init__(self, max_requests: int, window_seconds: int):
        self._max_requests = max_requests
        self._window_seconds = window_seconds
        self._hits: dict[str, list[float]] = defaultdict(list)

    def check(self, key: str) -> None:
        now = time.monotonic()
        window_start = now - self._window_seconds
        hits = [t for t in self._hits[key] if t > window_start]
        if len(hits) >= self._max_requests:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Rate limit exceeded")
        hits.append(now)
        self._hits[key] = hits


rate_limiter = InMemoryRateLimiter(max_requests=60, window_seconds=60)
