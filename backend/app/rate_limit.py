import itertools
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
        # Each hit is (token, timestamp). `token` is a monotonically increasing
        # id assigned at check()-time, independent of the timestamp — it's what
        # lets release() undo the exact hit a caller recorded (see release()).
        self._hits: dict[str, list[tuple[int, float]]] = {}
        self._last_prune = time.monotonic()
        self._next_token = itertools.count()

    def _prune(self, window_start: float) -> None:
        """Drop keys whose most recent hit has aged out of the window."""
        expired = [key for key, hits in self._hits.items() if not hits or hits[-1][1] <= window_start]
        for key in expired:
            del self._hits[key]

    def check(self, key: str) -> int:
        """Record a hit for `key` and return a token identifying it.

        The token is only useful as an argument to `release()` — callers that
        don't need to release don't need to keep it.
        """
        now = time.monotonic()
        window_start = now - self._window_seconds

        # Opportunistic sweep, at most once per window: no background task, and
        # the cost is amortised to well under one comparison per request.
        if now - self._last_prune >= self._window_seconds:
            self._last_prune = now
            self._prune(window_start)

        hits = [h for h in self._hits.get(key, ()) if h[1] > window_start]
        if len(hits) >= self._max_requests:
            self._hits[key] = hits
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Rate limit exceeded")
        if not hits:
            # Never leave an empty list keyed here; the append below re-adds it.
            self._hits.pop(key, None)
        token = next(self._next_token)
        hits.append((token, now))
        self._hits[key] = hits
        return token

    def release(self, key: str, token: int) -> None:
        """Undo one specific hit previously recorded by `check()`, identified
        by the token it returned.

        Used when an attempt turns out not to count against the budget after
        all — e.g. a *successful* login shouldn't consume the same budget
        that guards against brute-forcing this admin's password, since only
        failed attempts represent an actual guess. `check()` must still run
        up front (before any DB/argon2 work) so a flood of attempts is
        rejected cheaply either way; this just un-counts the one that turned
        out to be legitimate.

        Undoing "whichever hit is last in the list" instead of this specific
        token would be wrong under concurrency: real callers separate check()
        and release() with an `await` (e.g. a DB lookup), so another request
        for the same key can record its own hit in that gap. Releasing by
        token — not list position — is what keeps this caller from
        accidentally forgiving someone else's attempt.
        """
        hits = self._hits.get(key)
        if not hits:
            return
        remaining = [h for h in hits if h[0] != token]
        if not remaining:
            del self._hits[key]
        else:
            self._hits[key] = remaining

    @property
    def tracked_keys(self) -> int:
        """Number of keys currently held in memory (for tests/diagnostics)."""
        return len(self._hits)


rate_limiter = InMemoryRateLimiter(max_requests=60, window_seconds=60)

# Separate instance, keyed by e-mail instead of API key: login attempts need a
# much stricter threshold than regular API traffic — this is what guards
# against password brute-forcing.
login_rate_limiter = InMemoryRateLimiter(max_requests=5, window_seconds=300)
