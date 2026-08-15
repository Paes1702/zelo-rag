import time

from fastapi import HTTPException, status


class InMemoryRateLimiter:
    """Per-process sliding-window rate limiter, keyed by API key.

    Does not coordinate across multiple backend replicas — see README.

    `check()` runs *before* the key is validated against the database, so the
    key is attacker-controlled: an attacker sending a fresh random key on every
    request would otherwise add a permanent dict entry each time (an unbounded
    memory-exhaustion DoS). Entries are therefore pruned as they expire, keeping
    the dict bounded to keys actually seen within the current window.
    """

    def __init__(self, max_requests: int, window_seconds: float):
        self._max_requests = max_requests
        self._window_seconds = window_seconds
        self._hits: dict[str, list[float]] = {}
        self._last_prune = time.monotonic()

    def _prune(self, window_start: float) -> None:
        """Drop keys whose most recent hit has aged out of the window."""
        expired = [key for key, hits in self._hits.items() if not hits or hits[-1] <= window_start]
        for key in expired:
            del self._hits[key]

    def check(self, key: str) -> None:
        now = time.monotonic()
        window_start = now - self._window_seconds

        # Opportunistic sweep, at most once per window: no background task, and
        # the cost is amortised to well under one comparison per request.
        if now - self._last_prune >= self._window_seconds:
            self._last_prune = now
            self._prune(window_start)

        hits = [t for t in self._hits.get(key, ()) if t > window_start]
        if len(hits) >= self._max_requests:
            self._hits[key] = hits
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Rate limit exceeded")
        if not hits:
            # Never leave an empty list keyed here; the append below re-adds it.
            self._hits.pop(key, None)
        hits.append(now)
        self._hits[key] = hits

    @property
    def tracked_keys(self) -> int:
        """Number of keys currently held in memory (for tests/diagnostics)."""
        return len(self._hits)


rate_limiter = InMemoryRateLimiter(max_requests=60, window_seconds=60)

# Separate instance, keyed by e-mail instead of API key: login attempts need a
# much stricter threshold than regular API traffic — this is what guards
# against password brute-forcing.
login_rate_limiter = InMemoryRateLimiter(max_requests=5, window_seconds=300)
