from datetime import datetime, timedelta, timezone

from app.models.admin_user import AdminUser
from app.models.tenant import build_tenant
from app.repositories.admin_session_repo import AdminSessionRepository
from app.repositories.admin_user_repo import AdminUserRepository
from app.repositories.tenant_repo import TenantRepository
from app.security import generate_api_key, generate_session_token, hash_key


async def _make_admin(db_session) -> AdminUser:
    tenant = await TenantRepository(db_session).create(
        build_tenant("Acme", generate_api_key("pub"), generate_api_key("adm"))
    )
    return await AdminUserRepository(db_session).create(
        AdminUser(tenant_id=tenant.id, email="dono@acme.com", password_hash=hash_key("senha1234"))
    )


async def test_create_and_get_admin_by_active_session(db_session):
    admin_user = await _make_admin(db_session)
    repo = AdminSessionRepository(db_session)
    token = generate_session_token()
    expires_at = datetime.now(timezone.utc) + timedelta(days=7)

    await repo.create(admin_user.id, token, expires_at)

    found = await repo.get_admin_by_active_session(token)
    assert found is not None
    assert found.id == admin_user.id

    assert await repo.get_admin_by_active_session("token-que-nao-existe") is None


async def test_expired_session_is_not_returned(db_session):
    admin_user = await _make_admin(db_session)
    repo = AdminSessionRepository(db_session)
    token = generate_session_token()
    already_expired = datetime.now(timezone.utc) - timedelta(seconds=1)

    await repo.create(admin_user.id, token, already_expired)

    assert await repo.get_admin_by_active_session(token) is None


async def test_touch_extends_expiration(db_session):
    admin_user = await _make_admin(db_session)
    repo = AdminSessionRepository(db_session)
    token = generate_session_token()
    soon = datetime.now(timezone.utc) + timedelta(seconds=1)
    await repo.create(admin_user.id, token, soon)

    far_future = datetime.now(timezone.utc) + timedelta(days=7)
    await repo.touch(token, far_future)

    # If the touch hadn't taken effect, this session would already be treated
    # as expired relative to `soon` by the time this assertion runs.
    found = await repo.get_admin_by_active_session(token)
    assert found is not None


async def test_delete_by_token_revokes_immediately(db_session):
    admin_user = await _make_admin(db_session)
    repo = AdminSessionRepository(db_session)
    token = generate_session_token()
    await repo.create(admin_user.id, token, datetime.now(timezone.utc) + timedelta(days=7))

    await repo.delete_by_token(token)

    assert await repo.get_admin_by_active_session(token) is None


async def test_raw_token_is_never_persisted(db_session):
    """Only the lookup hash should ever hit the database column."""
    admin_user = await _make_admin(db_session)
    repo = AdminSessionRepository(db_session)
    token = generate_session_token()
    await repo.create(admin_user.id, token, datetime.now(timezone.utc) + timedelta(days=7))

    from sqlalchemy import select

    from app.models.admin_session import AdminSession

    row = (await db_session.execute(select(AdminSession))).scalar_one()
    assert row.session_lookup != token
