from app.config import settings
from app.repositories.admin_user_repo import AdminUserRepository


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


async def test_created_admin_can_log_in(client):
    await client.post(
        "/platform/tenants",
        json={"name": "Acme", "admin_email": "dono@acme.com", "admin_password": "senha1234"},
        headers={"x-master-key": settings.master_api_key},
    )

    login_response = await client.post("/admin/login", json={"email": "dono@acme.com", "password": "senha1234"})
    assert login_response.status_code == 200
