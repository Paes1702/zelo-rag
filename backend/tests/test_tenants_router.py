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

    # PATCH 1: Set system_prompt to custom, non-default value
    custom_prompt = "Prompt customizado de teste"
    patch1_response = await client.patch(
        "/tenants/me",
        headers={"x-api-key": admin_key},
        json={"system_prompt": custom_prompt}
    )
    assert patch1_response.status_code == 200
    assert patch1_response.json()["system_prompt"] == custom_prompt

    # PATCH 2: Update different fields (assistant_name, top_k)
    # If exclude_unset=True is removed, this PATCH would reset system_prompt to default
    patch2_response = await client.patch(
        "/tenants/me",
        headers={"x-api-key": admin_key},
        json={"assistant_name": "Zelo Bot", "top_k": 6}
    )
    assert patch2_response.status_code == 200
    body = patch2_response.json()

    # Verify PATCH 2's fields were updated
    assert body["assistant_name"] == "Zelo Bot"
    assert body["top_k"] == 6

    # Verify system_prompt (from PATCH 1) retained its custom value - catches if exclude_unset=True is removed
    assert body["system_prompt"] == custom_prompt


async def test_get_tenant_config_rejects_public_key(client, db_session):
    public_key, admin_key = generate_api_key("pub"), generate_api_key("adm")
    await TenantRepository(db_session).create(
        Tenant(name="Acme", public_key_hash=hash_key(public_key), admin_key_hash=hash_key(admin_key))
    )
    response = await client.get("/tenants/me", headers={"x-api-key": public_key})
    assert response.status_code == 401
