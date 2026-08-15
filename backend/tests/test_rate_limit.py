import time

import pytest
from fastapi import HTTPException

from app.rate_limit import InMemoryRateLimiter


def test_allows_up_to_the_limit_then_raises_429():
    limiter = InMemoryRateLimiter(max_requests=3, window_seconds=60)

    for _ in range(3):
        limiter.check("pub_abc")

    with pytest.raises(HTTPException) as exc_info:
        limiter.check("pub_abc")
    assert exc_info.value.status_code == 429


def test_limit_is_per_key():
    limiter = InMemoryRateLimiter(max_requests=2, window_seconds=60)

    limiter.check("pub_a")
    limiter.check("pub_a")
    with pytest.raises(HTTPException):
        limiter.check("pub_a")

    # A different tenant's key is unaffected by the first key's exhaustion.
    limiter.check("pub_b")


def test_hits_expire_once_the_window_passes():
    limiter = InMemoryRateLimiter(max_requests=2, window_seconds=0.05)

    limiter.check("pub_a")
    limiter.check("pub_a")
    with pytest.raises(HTTPException):
        limiter.check("pub_a")

    time.sleep(0.08)
    limiter.check("pub_a")  # window has rolled over


def test_expired_keys_are_evicted_instead_of_accumulating():
    """Regression test for unbounded growth.

    `check()` runs before the key is validated, so an attacker can send a fresh
    random key on every request. The old defaultdict gained a permanent entry per
    distinct key ever seen — a slow memory-exhaustion DoS.
    """
    limiter = InMemoryRateLimiter(max_requests=60, window_seconds=0.05)

    for i in range(500):
        limiter.check(f"garbage-key-{i}")
    assert limiter.tracked_keys == 500

    time.sleep(0.08)

    # The next check sweeps everything that aged out of the window, leaving only
    # the key currently in use.
    limiter.check("pub_legit")
    assert limiter.tracked_keys == 1


def test_active_keys_survive_the_sweep():
    """Pruning must not drop keys that are still inside the window."""
    limiter = InMemoryRateLimiter(max_requests=60, window_seconds=0.05)

    limiter.check("pub_old")
    time.sleep(0.08)
    limiter.check("pub_active")
    limiter.check("pub_active")

    assert limiter.tracked_keys == 1
    # The active key kept both of its hits — the sweep did not reset its counter.
    assert len(limiter._hits["pub_active"]) == 2


def test_no_empty_entry_is_left_behind_for_a_key():
    limiter = InMemoryRateLimiter(max_requests=5, window_seconds=60)
    limiter.check("pub_a")

    assert all(hits for hits in limiter._hits.values())


def test_release_undoes_the_hit_identified_by_its_token():
    limiter = InMemoryRateLimiter(max_requests=3, window_seconds=60)

    limiter.check("pub_a")
    limiter.check("pub_a")
    third_token = limiter.check("pub_a")
    with pytest.raises(HTTPException):
        limiter.check("pub_a")

    limiter.release("pub_a", third_token)
    limiter.check("pub_a")  # budget freed up by the release


def test_release_on_an_unknown_key_is_a_no_op():
    limiter = InMemoryRateLimiter(max_requests=3, window_seconds=60)
    limiter.release("never-checked", 0)  # must not raise


def test_release_with_an_unknown_token_is_a_no_op():
    limiter = InMemoryRateLimiter(max_requests=3, window_seconds=60)

    limiter.check("pub_a")
    limiter.release("pub_a", 999999)  # not a token this key ever got — must not raise or drop the real hit

    assert limiter.tracked_keys == 1


def test_repeated_releases_of_the_same_token_do_not_go_negative():
    limiter = InMemoryRateLimiter(max_requests=3, window_seconds=60)

    token = limiter.check("pub_a")
    limiter.release("pub_a", token)
    limiter.release("pub_a", token)  # already released; must not raise or corrupt state

    for _ in range(3):
        limiter.check("pub_a")
    with pytest.raises(HTTPException):
        limiter.check("pub_a")


def test_release_cleans_up_the_dict_entry_when_no_hits_remain():
    limiter = InMemoryRateLimiter(max_requests=3, window_seconds=60)

    token = limiter.check("pub_a")
    limiter.release("pub_a", token)

    assert limiter.tracked_keys == 0


def test_release_removes_the_specific_hit_not_just_the_last_one():
    """Regression test for a race in the fix that first added release():

    it used to pop() the list's last element unconditionally, which is wrong
    under concurrency — check() and release() are separated by an `await` in
    real callers (e.g. the login endpoint does a DB lookup in between), so
    another request to the same key can record its own hit in the gap. A
    blind pop() would then release a stranger's hit instead of the caller's
    own. release() must undo the exact hit identified by the token check()
    returned, regardless of what else has been recorded since.
    """
    limiter = InMemoryRateLimiter(max_requests=5, window_seconds=60)

    first_token = limiter.check("dono@acme.com")
    # Simulates a concurrent request racing in during the gap between this
    # caller's check() and release() (e.g. another login attempt for the
    # same e-mail, while this one is still awaiting its DB lookup).
    other_token = limiter.check("dono@acme.com")

    limiter.release("dono@acme.com", first_token)

    remaining_tokens = [token for token, _ in limiter._hits["dono@acme.com"]]
    assert remaining_tokens == [other_token]


def test_login_rate_limiter_is_stricter_than_the_default_api_limiter():
    from app.rate_limit import login_rate_limiter, rate_limiter

    assert login_rate_limiter is not rate_limiter
    assert login_rate_limiter._max_requests <= 5
