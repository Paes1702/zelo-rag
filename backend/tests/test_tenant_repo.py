import time

from sqlalchemy import event

from app.models.tenant import build_tenant
from app.repositories.tenant_repo import TenantRepository
from app.security import generate_api_key, hash_key, lookup_hash, verify_key


async def test_create_and_find_by_public_key(db_session):
    repo = TenantRepository(db_session)
    public_key = generate_api_key("pub")
    tenant = await repo.create(build_tenant("Acme", public_key))

    found = await repo.find_by_public_key(public_key)
    assert found is not None
    assert found.id == tenant.id
    assert await repo.find_by_public_key("wrong-key") is None


async def test_find_selects_the_right_tenant_among_many(db_session):
    repo = TenantRepository(db_session)
    keys = []
    for i in range(5):
        public_key = generate_api_key("pub")
        tenant = await repo.create(build_tenant(f"Tenant {i}", public_key))
        keys.append((tenant.id, public_key))

    for tenant_id, public_key in keys:
        assert (await repo.find_by_public_key(public_key)).id == tenant_id


async def test_lookup_does_not_scan_all_tenants(db_session):
    """Regression test for the O(N-tenants) argon2 scan.

    The old implementation ran `SELECT * FROM tenants` and argon2-verified every
    row. This asserts the query is a filtered lookup, not a full scan, and that
    the cost of an authentication does not grow with the number of tenants.
    """
    repo = TenantRepository(db_session)
    for i in range(30):
        await repo.create(build_tenant(f"Tenant {i}", generate_api_key("pub")))
    target_public_key = generate_api_key("pub")
    await repo.create(build_tenant("Target", target_public_key))

    statements: list[str] = []

    def record(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    sync_engine = db_session.get_bind()
    event.listen(sync_engine, "before_cursor_execute", record)
    try:
        start = time.perf_counter()
        found = await repo.find_by_public_key(target_public_key)
        hit_seconds = time.perf_counter() - start

        start = time.perf_counter()
        miss = await repo.find_by_public_key("pub_definitely-not-a-real-key")
        miss_seconds = time.perf_counter() - start
    finally:
        event.remove(sync_engine, "before_cursor_execute", record)

    assert found is not None
    assert miss is None

    selects = [s for s in statements if s.lstrip().upper().startswith("SELECT")]
    assert len(selects) == 2, selects
    for statement in selects:
        assert "WHERE" in statement.upper()
        assert "public_key_lookup" in statement

    assert hit_seconds < 0.5
    assert miss_seconds < 0.5


async def test_build_tenant_populates_hash_and_lookup_columns():
    public_key = generate_api_key("pub")
    tenant = build_tenant("Acme", public_key)

    assert tenant.public_key_lookup == lookup_hash(public_key)
    assert tenant.public_key_hash.startswith("$argon2")
    assert public_key not in tenant.public_key_hash + tenant.public_key_lookup
    assert hash_key(public_key) != tenant.public_key_hash  # argon2 is salted


def test_argon2_hash_still_verifies_the_raw_key():
    key = generate_api_key("pub")
    hashed = hash_key(key)
    assert verify_key(key, hashed) is True
    assert verify_key(generate_api_key("pub"), hashed) is False


def test_lookup_hash_is_deterministic_and_key_specific():
    key = generate_api_key("pub")
    assert lookup_hash(key) == lookup_hash(key)
    assert len(lookup_hash(key)) == 64
    assert lookup_hash(key) != lookup_hash(generate_api_key("pub"))


async def test_build_tenant_defaults_bot_scope_to_empty_string(db_session):
    tenant = await TenantRepository(db_session).create(build_tenant("Acme", generate_api_key("pub")))
    assert tenant.bot_scope == ""
