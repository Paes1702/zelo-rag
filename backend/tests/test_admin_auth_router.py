import pytest

from app.rate_limit import login_rate_limiter
from app.routers import admin_auth
from tests.fixtures import create_logged_in_tenant


@pytest.fixture(autouse=True)
def _reset_login_rate_limiter():
    # login_rate_limiter is a module-level singleton keyed by e-mail, and
    # every test in this file logs in as the same default "dono@acme.com" —
    # without a reset, hits accumulate *across* tests (a successful login
    # counts too, since the check runs before the credential check) and an
    # unrelated later test trips the limiter meant only for
    # test_login_is_rate_limited.
    login_rate_limiter._hits.clear()
    yield


async def test_login_success_sets_session_cookie(client, db_session):
    await create_logged_in_tenant(client, db_session)
    assert "zelo_session" in client.cookies


async def test_login_wrong_password_is_rejected(client, db_session):
    await create_logged_in_tenant(client, db_session, email="dono@acme.com", password="senha1234")
    client.cookies.clear()

    response = await client.post("/admin/login", json={"email": "dono@acme.com", "password": "senha-errada"})
    assert response.status_code == 401


async def test_login_unknown_email_gives_same_error_as_wrong_password(client, db_session):
    await create_logged_in_tenant(client, db_session, email="dono@acme.com", password="senha1234")
    client.cookies.clear()

    # "errada" (6 chars) trips AdminLoginRequest's min_length=8 and returns a
    # 422 before the handler even runs, which would defeat the point of this
    # test (comparing the *auth-rejection* response, not a validation error).
    wrong_password = await client.post("/admin/login", json={"email": "dono@acme.com", "password": "senha-errada"})
    unknown_email = await client.post(
        "/admin/login", json={"email": "nao-existe@acme.com", "password": "senha-errada"}
    )

    assert wrong_password.status_code == unknown_email.status_code == 401
    assert wrong_password.json() == unknown_email.json()


async def test_login_calls_verify_key_even_when_email_is_unknown(client, db_session, monkeypatch):
    # Guards against a timing side-channel: if verify_key (the slow argon2
    # check) only runs when the e-mail exists, an attacker can enumerate
    # registered admin e-mails by measuring response latency, since a
    # non-existent e-mail would short-circuit and return almost instantly.
    # This doesn't measure timing directly (unreliable in a unit test) — it
    # asserts the behavioral property that makes the timing attack
    # impossible: verify_key must be invoked unconditionally, even for an
    # e-mail that was never registered.
    calls = []
    original_verify_key = admin_auth.verify_key

    def spy_verify_key(raw_key, hashed):
        calls.append((raw_key, hashed))
        return original_verify_key(raw_key, hashed)

    monkeypatch.setattr(admin_auth, "verify_key", spy_verify_key)

    response = await client.post(
        "/admin/login", json={"email": "nao-existe@acme.com", "password": "senha-qualquer"}
    )

    assert response.status_code == 401
    assert calls, "verify_key was never called for an unknown e-mail — the login path short-circuits and leaks a timing side-channel"


# NOTE: the plan's Task 6 draft of these tests targets `/tenants/me`, but that
# route is still gated by `get_tenant_by_admin_key` (x-api-key header) until
# Task 8 does the cutover — Task 6 is explicitly forbidden from touching
# tenants.py (it would also break the existing x-api-key-based
# test_tenants_router.py suite). `/admin/me` is the equivalent
# session-protected endpoint added in this task for exactly this purpose.
async def test_protected_endpoint_rejects_missing_cookie(client):
    response = await client.get("/admin/me")
    assert response.status_code == 401


async def test_protected_endpoint_rejects_garbage_cookie(client):
    client.cookies.set("zelo_session", "token-forjado-aleatorio")
    response = await client.get("/admin/me")
    assert response.status_code == 401


async def test_logout_revokes_the_session_immediately(client, db_session):
    await create_logged_in_tenant(client, db_session)

    before = await client.get("/admin/me")
    assert before.status_code == 200

    logout_response = await client.post("/admin/logout")
    assert logout_response.status_code == 204

    after = await client.get("/admin/me")
    assert after.status_code == 401


async def test_login_is_rate_limited(client, db_session):
    await create_logged_in_tenant(client, db_session, email="dono@acme.com", password="senha1234")
    client.cookies.clear()

    for _ in range(5):
        await client.post("/admin/login", json={"email": "dono@acme.com", "password": "senha-errada"})

    response = await client.post("/admin/login", json={"email": "dono@acme.com", "password": "senha-errada"})
    assert response.status_code == 429


async def test_repeated_successful_logins_do_not_exhaust_the_rate_limit(client, db_session):
    """A successful login must not count against the same budget that guards
    against brute-forcing an admin's password — otherwise anyone who knows an
    admin's e-mail could lock that admin out indefinitely without ever
    guessing the password, just by sending 5 requests every 5 minutes with
    any password. `login_rate_limiter` allows only 5 attempts/5 minutes, so 6
    consecutive *successful* logins would trip a limiter that (incorrectly)
    counted them."""
    await create_logged_in_tenant(client, db_session, email="dono@acme.com", password="senha1234")
    client.cookies.clear()

    for _ in range(6):
        response = await client.post(
            "/admin/login", json={"email": "dono@acme.com", "password": "senha1234"}
        )
        assert response.status_code == 200, response.text
        client.cookies.clear()


async def test_a_successful_login_does_not_release_a_concurrent_requests_hit(client, db_session):
    """Regression test: release() used to undo "whichever hit is most recent"
    for the key, which is wrong under concurrency — check() and release() in
    login() are separated by an `await` (the DB lookup), so another request
    for the same e-mail can record its own hit in that gap. A naive release()
    would then forgive that other request's hit instead of this login's own.
    Simulates the interleaving directly on the shared limiter, since real
    concurrency isn't reliably reproducible in a single test."""
    await create_logged_in_tenant(client, db_session, email="dono@acme.com", password="senha1234")
    client.cookies.clear()

    concurrent_token = login_rate_limiter.check("dono@acme.com")

    successful = await client.post(
        "/admin/login", json={"email": "dono@acme.com", "password": "senha1234"}
    )
    assert successful.status_code == 200
    client.cookies.clear()

    remaining_tokens = [token for token, _ in login_rate_limiter._hits["dono@acme.com"]]
    assert remaining_tokens == [concurrent_token]


async def test_failed_logins_still_exhaust_the_rate_limit_even_after_a_success(client, db_session):
    """Failed attempts must still count, even interleaved with a successful
    one — the fix must not accidentally exempt the key entirely."""
    await create_logged_in_tenant(client, db_session, email="dono@acme.com", password="senha1234")
    client.cookies.clear()

    successful = await client.post(
        "/admin/login", json={"email": "dono@acme.com", "password": "senha1234"}
    )
    assert successful.status_code == 200
    client.cookies.clear()

    for _ in range(5):
        await client.post("/admin/login", json={"email": "dono@acme.com", "password": "senha-errada"})

    response = await client.post("/admin/login", json={"email": "dono@acme.com", "password": "senha-errada"})
    assert response.status_code == 429
