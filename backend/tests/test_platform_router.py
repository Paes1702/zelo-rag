from app.config import settings
from app.repositories.admin_user_repo import AdminUserRepository
from app.repositories.tenant_repo import TenantRepository


async def test_create_tenant_requires_master_key(client):
    response = await client.post(
        "/platform/tenants",
        json={"name": "Acme", "admin_email": "dono@acme.com", "admin_password": "senha1234"},
    )
    assert response.status_code == 422  # missing header


async def test_create_tenant_rejects_wrong_master_key(client):
    response = await client.post(
        "/platform/tenants",
        json={"name": "Acme", "admin_email": "dono@acme.com", "admin_password": "senha1234"},
        headers={"x-master-key": "wrong"},
    )
    assert response.status_code == 401


async def test_create_tenant_success(client, db_session):
    response = await client.post(
        "/platform/tenants",
        json={"name": "Acme", "admin_email": "dono@acme.com", "admin_password": "senha1234"},
        headers={"x-master-key": settings.master_api_key},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["public_key"].startswith("pub_")
    assert body["admin_email"] == "dono@acme.com"
    assert "admin_key" not in body
    assert "admin_password" not in body

    created_admin = await AdminUserRepository(db_session).get_by_email("dono@acme.com")
    assert created_admin is not None


async def test_create_tenant_rejects_blank_name(client):
    response = await client.post(
        "/platform/tenants",
        json={"name": "", "admin_email": "dono@acme.com", "admin_password": "senha1234"},
        headers={"x-master-key": settings.master_api_key},
    )
    assert response.status_code == 422


async def test_create_tenant_rejects_short_admin_password(client):
    response = await client.post(
        "/platform/tenants",
        json={"name": "Acme", "admin_email": "dono@acme.com", "admin_password": "curta"},
        headers={"x-master-key": settings.master_api_key},
    )
    assert response.status_code == 422


async def test_create_tenant_rejects_admin_email_already_used_by_another_tenant(client, db_session):
    """admin_email is globally unique across tenants (not just per-tenant).
    Without a pre-check, the second AdminUser insert raises an uncaught
    IntegrityError (500) *after* the Tenant row is already committed — leaving
    an orphaned tenant with zero admins able to ever log into it. This must
    instead be rejected up front with a 409, and no new Tenant row created."""
    first_response = await client.post(
        "/platform/tenants",
        json={"name": "Acme", "admin_email": "dono@acme.com", "admin_password": "senha1234"},
        headers={"x-master-key": settings.master_api_key},
    )
    assert first_response.status_code == 200, first_response.text

    tenants_before = await TenantRepository(db_session).list_all()

    second_response = await client.post(
        "/platform/tenants",
        json={"name": "Globex", "admin_email": "dono@acme.com", "admin_password": "outrasenha1"},
        headers={"x-master-key": settings.master_api_key},
    )
    assert second_response.status_code == 409, second_response.text

    tenants_after = await TenantRepository(db_session).list_all()
    assert len(tenants_after) == len(tenants_before)
    assert "Globex" not in {t.name for t in tenants_after}


async def test_admin_created_with_mixed_case_email_can_log_in_with_different_case(client, db_session):
    """Email must be normalized (lowercase + stripped) at creation time, so an
    admin who registered as `Dono@Acme.com` can still log in typing
    `dono@acme.com` — otherwise Postgres treats them as two different rows."""
    create_response = await client.post(
        "/platform/tenants",
        json={"name": "Acme", "admin_email": "  Dono@Acme.com  ", "admin_password": "senha1234"},
        headers={"x-master-key": settings.master_api_key},
    )
    assert create_response.status_code == 200, create_response.text
    assert create_response.json()["admin_email"] == "dono@acme.com"

    created_admin = await AdminUserRepository(db_session).get_by_email("dono@acme.com")
    assert created_admin is not None

    login_response = await client.post(
        "/admin/login", json={"email": "DONO@acme.com", "password": "senha1234"}
    )
    assert login_response.status_code == 200, login_response.text


async def test_created_admin_can_log_in(client):
    await client.post(
        "/platform/tenants",
        json={"name": "Acme", "admin_email": "dono@acme.com", "admin_password": "senha1234"},
        headers={"x-master-key": settings.master_api_key},
    )

    login_response = await client.post("/admin/login", json={"email": "dono@acme.com", "password": "senha1234"})
    assert login_response.status_code == 200
