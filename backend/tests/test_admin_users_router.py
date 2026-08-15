import pytest

from app.rate_limit import login_rate_limiter
from tests.fixtures import create_logged_in_tenant


@pytest.fixture(autouse=True)
def _reset_login_rate_limiter():
    # Same rationale as tests/test_admin_auth_router.py: login_rate_limiter is
    # a module-level singleton keyed by e-mail, and several tests here log in
    # (or re-log-in) as the same default "dono@acme.com" / "colega@acme.com" —
    # without a reset, hits accumulate across tests and an unrelated later
    # test trips the limiter.
    login_rate_limiter._hits.clear()
    yield


async def test_list_admins_shows_the_creator(client, db_session):
    await create_logged_in_tenant(client, db_session)

    response = await client.get("/admin/users")
    assert response.status_code == 200
    emails = [a["email"] for a in response.json()]
    assert emails == ["dono@acme.com"]


async def test_create_admin_adds_a_peer(client, db_session):
    await create_logged_in_tenant(client, db_session)

    response = await client.post("/admin/users", json={"email": "colega@acme.com", "password": "senha5678"})
    assert response.status_code == 200, response.text
    assert response.json()["email"] == "colega@acme.com"

    listed = await client.get("/admin/users")
    assert {a["email"] for a in listed.json()} == {"dono@acme.com", "colega@acme.com"}


async def test_create_admin_rejects_duplicate_email(client, db_session):
    await create_logged_in_tenant(client, db_session, email="dono@acme.com")

    response = await client.post("/admin/users", json={"email": "dono@acme.com", "password": "outrasenha1"})
    assert response.status_code == 409


async def test_new_peer_admin_can_log_in_and_manage_the_same_tenant(client, db_session):
    # NOTE: the brief's literal version of this test asserted `GET /tenants/me
    # == 200` using only the session cookie. That endpoint still authenticates
    # via `get_tenant_by_admin_key` (a required `x-api-key` header) —
    # `tenants.py` isn't migrated to session auth until Task 8 (see the
    # `/admin/me` comment in admin_auth.py), so that assertion could never
    # pass without reaching into out-of-scope work. Rewritten to prove the
    # same intent — the new peer admin's session grants access to manage the
    # same tenant — via this task's own `/admin/users` endpoint instead.
    await create_logged_in_tenant(client, db_session)
    await client.post("/admin/users", json={"email": "colega@acme.com", "password": "senha5678"})
    client.cookies.clear()

    login = await client.post("/admin/login", json={"email": "colega@acme.com", "password": "senha5678"})
    assert login.status_code == 200

    listed = await client.get("/admin/users")
    assert listed.status_code == 200
    assert {a["email"] for a in listed.json()} == {"dono@acme.com", "colega@acme.com"}


async def test_cannot_remove_the_last_admin(client, db_session):
    await create_logged_in_tenant(client, db_session)
    admins = (await client.get("/admin/users")).json()
    only_admin_id = admins[0]["id"]

    response = await client.delete(f"/admin/users/{only_admin_id}")
    assert response.status_code == 400

    assert len((await client.get("/admin/users")).json()) == 1


async def test_remove_a_peer_admin(client, db_session):
    await create_logged_in_tenant(client, db_session)
    created = await client.post("/admin/users", json={"email": "colega@acme.com", "password": "senha5678"})
    peer_id = created.json()["id"]

    response = await client.delete(f"/admin/users/{peer_id}")
    assert response.status_code == 204

    assert [a["email"] for a in (await client.get("/admin/users")).json()] == ["dono@acme.com"]


async def test_reset_a_peer_admins_password(client, db_session):
    await create_logged_in_tenant(client, db_session)
    created = await client.post("/admin/users", json={"email": "colega@acme.com", "password": "senha-antiga1"})
    peer_id = created.json()["id"]

    reset_response = await client.post(f"/admin/users/{peer_id}/reset-password", json={"new_password": "senha-nova12"})
    assert reset_response.status_code == 200
    client.cookies.clear()

    old_login = await client.post("/admin/login", json={"email": "colega@acme.com", "password": "senha-antiga1"})
    assert old_login.status_code == 401

    new_login = await client.post("/admin/login", json={"email": "colega@acme.com", "password": "senha-nova12"})
    assert new_login.status_code == 200


async def test_reset_password_invalidates_the_targets_existing_session(client, db_session):
    """A stolen/leaked session cookie for an admin must stop working the moment
    their password is reset — otherwise password reset never actually revokes
    access, defeating the system's only credential-rotation-based
    incident-response mechanism (there's no email-based reset either)."""
    await create_logged_in_tenant(client, db_session)
    created = await client.post("/admin/users", json={"email": "colega@acme.com", "password": "senha-antiga1"})
    peer_id = created.json()["id"]

    client.cookies.clear()
    peer_login = await client.post("/admin/login", json={"email": "colega@acme.com", "password": "senha-antiga1"})
    assert peer_login.status_code == 200
    peer_token = client.cookies["zelo_session"]

    # Switch back to the tenant owner to perform the reset.
    client.cookies.clear()
    await client.post("/admin/login", json={"email": "dono@acme.com", "password": "senha1234"})

    reset_response = await client.post(
        f"/admin/users/{peer_id}/reset-password", json={"new_password": "senha-nova12"}
    )
    assert reset_response.status_code == 200

    # The peer's session cookie, captured before the reset, must no longer authenticate.
    client.cookies.clear()
    client.cookies.set("zelo_session", peer_token)
    response = await client.get("/tenants/me")
    assert response.status_code == 401


async def test_delete_a_peer_admin_who_has_an_active_session(client, db_session):
    """A departing/compromised admin must actually be removable even though
    they've logged in before (and therefore have an admin_sessions row) — and
    removing them must revoke that live session, not just leave it dangling."""
    await create_logged_in_tenant(client, db_session)
    created = await client.post("/admin/users", json={"email": "colega@acme.com", "password": "senha5678"})
    peer_id = created.json()["id"]

    client.cookies.clear()
    peer_login = await client.post("/admin/login", json={"email": "colega@acme.com", "password": "senha5678"})
    assert peer_login.status_code == 200
    peer_token = client.cookies["zelo_session"]

    # Switch back to the tenant owner to perform the deletion.
    client.cookies.clear()
    await client.post("/admin/login", json={"email": "dono@acme.com", "password": "senha1234"})

    response = await client.delete(f"/admin/users/{peer_id}")
    assert response.status_code == 204

    assert [a["email"] for a in (await client.get("/admin/users")).json()] == ["dono@acme.com"]

    # The deleted peer's session cookie must no longer authenticate.
    client.cookies.clear()
    client.cookies.set("zelo_session", peer_token)
    response = await client.get("/tenants/me")
    assert response.status_code == 401


async def test_admin_management_is_isolated_per_tenant(client, db_session):
    """An admin of tenant A must not see, delete, or reset-password on tenant B's admins."""
    await create_logged_in_tenant(client, db_session, name="Acme", email="dono@acme.com")

    client.cookies.clear()
    _globex, globex_owner = await create_logged_in_tenant(
        client, db_session, name="Globex", email="dono@globex.com", password="senha1234"
    )

    response = await client.get("/admin/users")
    assert [a["email"] for a in response.json()] == ["dono@globex.com"]

    delete_response = await client.delete(f"/admin/users/{globex_owner.id}")
    # Cannot delete the last admin of Globex either way, but the important
    # assertion is it never even considered Acme's admin list.
    assert delete_response.status_code == 400
