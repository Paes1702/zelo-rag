"""Tests for scripts/create_admin.py — the recovery path for tenants that
existed before migration 0004 dropped admin_key with no backfill (see the
script's own module docstring for the full rationale)."""

from contextlib import asynccontextmanager

import pytest

import scripts.create_admin as create_admin_script
from app.models.tenant import build_tenant
from app.repositories.admin_user_repo import AdminUserRepository
from app.repositories.tenant_repo import TenantRepository
from app.security import generate_api_key


@pytest.fixture(autouse=True)
def _patch_session_maker(monkeypatch, db_session):
    """The script opens its own `async with async_session_maker() as db`
    scope against the app's globally-configured database. Point that at the
    test's in-memory sqlite `db_session` instead, so the script under test
    runs against the same isolated DB the assertions read from."""

    @asynccontextmanager
    async def _session_scope():
        yield db_session

    monkeypatch.setattr(create_admin_script, "async_session_maker", _session_scope)


async def test_creates_first_admin_for_an_existing_tenant_by_id(db_session):
    tenant = await TenantRepository(db_session).create(build_tenant("Acme", generate_api_key("pub")))

    exit_code = await create_admin_script.main(
        ["--tenant", str(tenant.id), "--email", "Dono@Acme.com", "--password", "senha1234"]
    )

    assert exit_code == 0
    admin = await AdminUserRepository(db_session).get_by_email("dono@acme.com")
    assert admin is not None
    assert admin.tenant_id == tenant.id


async def test_creates_admin_for_an_existing_tenant_by_name(db_session):
    tenant = await TenantRepository(db_session).create(build_tenant("Acme Unica", generate_api_key("pub")))

    exit_code = await create_admin_script.main(
        ["--tenant", "Acme Unica", "--email", "dono@acme.com", "--password", "senha1234"]
    )

    assert exit_code == 0
    admin = await AdminUserRepository(db_session).get_by_email("dono@acme.com")
    assert admin is not None
    assert admin.tenant_id == tenant.id


async def test_unknown_tenant_reference_fails_cleanly_without_creating_an_admin(db_session):
    exit_code = await create_admin_script.main(
        ["--tenant", "does-not-exist", "--email", "dono@acme.com", "--password", "senha1234"]
    )

    assert exit_code == 1
    assert await AdminUserRepository(db_session).get_by_email("dono@acme.com") is None


async def test_ambiguous_tenant_name_fails_cleanly(db_session):
    """Two tenants can legitimately share a name (nothing enforces
    uniqueness) — the script must refuse to guess rather than silently
    picking one, and point the operator at --tenant <uuid> instead."""
    repo = TenantRepository(db_session)
    await repo.create(build_tenant("Acme", generate_api_key("pub")))
    await repo.create(build_tenant("Acme", generate_api_key("pub")))

    exit_code = await create_admin_script.main(
        ["--tenant", "Acme", "--email", "dono@acme.com", "--password", "senha1234"]
    )

    assert exit_code == 1
    assert await AdminUserRepository(db_session).get_by_email("dono@acme.com") is None


async def test_duplicate_email_is_rejected(db_session):
    """admin_email is globally unique across tenants — creating a second
    admin with an already-used e-mail must fail cleanly instead of an
    uncaught IntegrityError."""
    tenant = await TenantRepository(db_session).create(build_tenant("Acme", generate_api_key("pub")))
    first = await create_admin_script.main(
        ["--tenant", str(tenant.id), "--email", "dono@acme.com", "--password", "senha1234"]
    )
    assert first == 0

    second = await create_admin_script.main(
        ["--tenant", str(tenant.id), "--email", "dono@acme.com", "--password", "outrasenha1"]
    )
    assert second == 1


async def test_short_password_is_rejected(db_session):
    tenant = await TenantRepository(db_session).create(build_tenant("Acme", generate_api_key("pub")))

    exit_code = await create_admin_script.main(
        ["--tenant", str(tenant.id), "--email", "dono@acme.com", "--password", "curta"]
    )

    assert exit_code == 1
    assert await AdminUserRepository(db_session).get_by_email("dono@acme.com") is None


async def test_created_admin_password_is_hashed_not_stored_in_plaintext(db_session):
    tenant = await TenantRepository(db_session).create(build_tenant("Acme", generate_api_key("pub")))

    await create_admin_script.main(
        ["--tenant", str(tenant.id), "--email", "dono@acme.com", "--password", "senha1234"]
    )

    admin = await AdminUserRepository(db_session).get_by_email("dono@acme.com")
    assert admin.password_hash != "senha1234"
    assert admin.password_hash.startswith("$argon2")
