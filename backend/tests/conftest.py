import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db import enable_sqlite_foreign_keys, get_db
from app.main import app
from app.models.base import Base
from app.rate_limit import login_rate_limiter


@pytest.fixture(autouse=True)
def _reset_login_rate_limiter():
    # login_rate_limiter is a module-level singleton keyed by e-mail. Now that
    # every admin-protected router test (documents/tenants/metrics, plus
    # test_admin_auth_router.py) logs in via create_logged_in_tenant — which
    # defaults to "dono@acme.com" — hits accumulate *across test files* within
    # one pytest process (a successful login counts too, since the check runs
    # before the credential check), tripping the 5-attempts/5-minutes limit
    # for unrelated later tests. Resetting here, globally, before every test
    # is the same fix Tasks 6/7 applied locally in test_admin_auth_router.py,
    # just promoted to conftest.py since the leak is no longer confined to a
    # single file.
    login_rate_limiter._hits.clear()
    yield


@pytest.fixture
async def db_session():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    enable_sqlite_foreign_keys(engine)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_maker = async_sessionmaker(engine, expire_on_commit=False)
    async with session_maker() as session:
        yield session
    await engine.dispose()


@pytest.fixture
async def client(db_session):
    async def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()
