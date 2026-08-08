from app.models.tenant import Tenant
from app.repositories.tenant_repo import TenantRepository
from app.security import generate_api_key, hash_key


async def test_get_and_update_tenant_config(client, db_session):
    public_key, admin_key = generate_api_key("pub"), generate_api_key("adm")
    await TenantRepository(db_session).create(
        Tenant(name="Acme", public_key_hash=hash_key(public_key), admin_key_hash=hash_key(admin_key))
    )

    get_response = await client.get("/tenants/me", headers={"x-api-key": admin_key})
    assert get_response.status_code == 200
    assert get_response.json()["name"] == "Acme"

    patch_response = await client.patch(
        "/tenants/me", headers={"x-api-key": admin_key}, json={"assistant_name": "Zelo Bot", "top_k": 6}
    )
    assert patch_response.status_code == 200
    body = patch_response.json()
    assert body["assistant_name"] == "Zelo Bot"
    assert body["top_k"] == 6


async def test_get_tenant_config_rejects_public_key(client, db_session):
    public_key, admin_key = generate_api_key("pub"), generate_api_key("adm")
    await TenantRepository(db_session).create(
        Tenant(name="Acme", public_key_hash=hash_key(public_key), admin_key_hash=hash_key(admin_key))
    )
    response = await client.get("/tenants/me", headers={"x-api-key": public_key})
    assert response.status_code == 401
