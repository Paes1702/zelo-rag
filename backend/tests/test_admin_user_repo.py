import uuid

from app.models.admin_user import AdminUser
from app.models.tenant import build_tenant
from app.repositories.admin_user_repo import AdminUserRepository
from app.repositories.tenant_repo import TenantRepository
from app.security import generate_api_key, hash_key


async def _make_tenant(db_session, name="Acme"):
    return await TenantRepository(db_session).create(
        build_tenant(name, generate_api_key("pub"), generate_api_key("adm"))
    )


async def test_create_and_get_by_email(db_session):
    tenant = await _make_tenant(db_session)
    repo = AdminUserRepository(db_session)

    created = await repo.create(
        AdminUser(tenant_id=tenant.id, email="dono@acme.com", password_hash=hash_key("senha1234"))
    )

    found = await repo.get_by_email("dono@acme.com")
    assert found is not None
    assert found.id == created.id
    assert await repo.get_by_email("ninguem@acme.com") is None


async def test_get_by_id_returns_none_for_unknown_id(db_session):
    repo = AdminUserRepository(db_session)
    assert await repo.get_by_id(uuid.uuid4()) is None


async def test_list_by_tenant_only_returns_that_tenants_admins(db_session):
    acme = await _make_tenant(db_session, "Acme")
    globex = await _make_tenant(db_session, "Globex")
    repo = AdminUserRepository(db_session)
    await repo.create(AdminUser(tenant_id=acme.id, email="a@acme.com", password_hash=hash_key("senha1234")))
    await repo.create(AdminUser(tenant_id=acme.id, email="b@acme.com", password_hash=hash_key("senha1234")))
    await repo.create(AdminUser(tenant_id=globex.id, email="c@globex.com", password_hash=hash_key("senha1234")))

    acme_admins = await repo.list_by_tenant(acme.id)
    assert {a.email for a in acme_admins} == {"a@acme.com", "b@acme.com"}


async def test_count_by_tenant(db_session):
    tenant = await _make_tenant(db_session)
    repo = AdminUserRepository(db_session)
    assert await repo.count_by_tenant(tenant.id) == 0

    await repo.create(AdminUser(tenant_id=tenant.id, email="a@acme.com", password_hash=hash_key("senha1234")))
    assert await repo.count_by_tenant(tenant.id) == 1


async def test_update_password(db_session):
    tenant = await _make_tenant(db_session)
    repo = AdminUserRepository(db_session)
    admin_user = await repo.create(
        AdminUser(tenant_id=tenant.id, email="a@acme.com", password_hash=hash_key("velha-senha"))
    )

    updated = await repo.update_password(admin_user, hash_key("nova-senha123"))
    assert updated.password_hash != hash_key("velha-senha")

    refetched = await repo.get_by_email("a@acme.com")
    assert refetched.password_hash == updated.password_hash


async def test_delete(db_session):
    tenant = await _make_tenant(db_session)
    repo = AdminUserRepository(db_session)
    admin_user = await repo.create(
        AdminUser(tenant_id=tenant.id, email="a@acme.com", password_hash=hash_key("senha1234"))
    )

    await repo.delete(admin_user)
    assert await repo.get_by_email("a@acme.com") is None
