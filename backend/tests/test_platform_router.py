from app.config import settings


async def test_create_tenant_requires_master_key(client):
    response = await client.post("/platform/tenants", json={"name": "Acme"})
    assert response.status_code == 422  # missing header


async def test_create_tenant_rejects_wrong_master_key(client):
    response = await client.post(
        "/platform/tenants",
        json={"name": "Acme"},
        headers={"x-master-key": "wrong"},
    )
    assert response.status_code == 401


async def test_create_tenant_success(client):
    response = await client.post(
        "/platform/tenants",
        json={"name": "Acme"},
        headers={"x-master-key": settings.master_api_key},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["public_key"].startswith("pub_")
    assert body["admin_key"].startswith("adm_")
    assert body["public_key"] != body["admin_key"]
