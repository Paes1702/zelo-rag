from app.models.tenant import Tenant
from app.repositories.tenant_repo import TenantRepository
from app.security import generate_api_key, hash_key


async def test_create_and_find_by_public_key(db_session):
    repo = TenantRepository(db_session)
    public_key = generate_api_key("pub")
    admin_key = generate_api_key("adm")
    tenant = await repo.create(
        Tenant(
            name="Acme",
            public_key_hash=hash_key(public_key),
            admin_key_hash=hash_key(admin_key),
        )
    )

    found = await repo.find_by_public_key(public_key)
    assert found is not None
    assert found.id == tenant.id

    assert await repo.find_by_public_key("wrong-key") is None
    assert await repo.find_by_admin_key(admin_key) is not None
    assert await repo.find_by_admin_key(public_key) is None
