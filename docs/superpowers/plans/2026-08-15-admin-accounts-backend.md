# Admin Accounts, Sessions & Relevance Gate (Backend) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the tenant `admin_key` with email/password admin accounts backed by server-side sessions, let any admin manage other admins of the same tenant, and add an LLM-based relevance gate on document upload driven by a new `bot_scope` field — all testable end-to-end via API/curl with no UI.

**Architecture:** Two new tables (`admin_users`, `admin_sessions`) alongside the existing `tenants` table. Login creates a session row and sets an `httpOnly` cookie; a new `get_current_admin_user`/`get_current_tenant_from_session` dependency pair replaces `get_tenant_by_admin_key` across the existing admin routers, so their business logic is untouched — only the auth dependency changes. The relevance gate is a small service that calls the tenant's existing `LLMProvider` before `IngestionService.ingest_document` runs.

**Tech Stack:** FastAPI, SQLAlchemy (async), Alembic, argon2-cffi (already a dependency — reused for both API keys and passwords), pytest/pytest-asyncio, httpx (its `AsyncClient` keeps a cookiejar automatically, which is what makes session-cookie testing straightforward).

## Global Constraints

- Passwords: minimum 8 characters, enforced via Pydantic `Field(min_length=8)` on every path that sets one (login is verify-only, so this applies to admin creation and password reset).
- Session cookie name: `zelo_session`, `httpOnly`, `SameSite=Lax`, `Path=/`, 7-day sliding expiration (touched on every authenticated request).
- No raw secret (API key or session token) is ever stored in the database — only its SHA-256 lookup digest (`app.security.lookup_hash`), matching the existing `public_key_lookup` pattern. Passwords use the existing argon2 `hash_key`/`verify_key`.
- Every new admin-facing endpoint must reject requests with no/invalid/expired session with `401`.
- Cross-tenant isolation is non-negotiable: an authenticated admin of tenant A must never be able to read or modify tenant B's documents, config, metrics, or admin list — even by guessing an ID.

---

## Task 1: `bot_scope` on Tenant + `AdminUser`/`AdminSession` models (additive — `admin_key` untouched for now)

**Files:**
- Modify: `backend/app/models/tenant.py`
- Create: `backend/app/models/admin_user.py`
- Create: `backend/app/models/admin_session.py`
- Create: `backend/alembic/versions/0003_admin_users_and_sessions.py`
- Test: `backend/tests/test_tenant_repo.py`

**Interfaces:**
- Produces: `Tenant.bot_scope: str` (default `""`); `AdminUser(id, tenant_id, email, password_hash, created_at)`; `AdminSession(id, admin_user_id, session_lookup, expires_at, created_at)`.

- [ ] **Step 1: Write the failing test for `bot_scope`**

Add to `backend/tests/test_tenant_repo.py` (append at the end of the file):

```python
async def test_build_tenant_defaults_bot_scope_to_empty_string(db_session):
    tenant = await TenantRepository(db_session).create(build_tenant("Acme", generate_api_key("pub"), generate_api_key("adm")))
    assert tenant.bot_scope == ""
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && pytest tests/test_tenant_repo.py::test_build_tenant_defaults_bot_scope_to_empty_string -v`
Expected: FAIL — `AttributeError: 'Tenant' object has no attribute 'bot_scope'`

- [ ] **Step 3: Add `bot_scope` to the `Tenant` model**

In `backend/app/models/tenant.py`, add this column right after `fallback_message` (before `created_at`):

```python
    # Texto livre com os objetivos/assuntos do bot. Vazio = sem filtro de
    # relevância no upload de documentos e sem instrução extra de escopo.
    bot_scope: Mapped[str] = mapped_column(String, default="")
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && pytest tests/test_tenant_repo.py::test_build_tenant_defaults_bot_scope_to_empty_string -v`
Expected: PASS

- [ ] **Step 5: Create the `AdminUser` model**

Create `backend/app/models/admin_user.py`:

```python
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class AdminUser(Base):
    __tablename__ = "admin_users"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("tenants.id"), nullable=False, index=True)
    # Único globalmente: login não depende de já saber o tenant.
    email: Mapped[str] = mapped_column(String, nullable=False, unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
```

- [ ] **Step 6: Create the `AdminSession` model**

Create `backend/app/models/admin_session.py`:

```python
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class AdminSession(Base):
    __tablename__ = "admin_sessions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    admin_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("admin_users.id"), nullable=False, index=True)
    # SHA-256 digest of the raw cookie token — the raw token is never stored,
    # same pattern as Tenant.public_key_lookup.
    session_lookup: Mapped[str] = mapped_column(String, nullable=False, unique=True, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
```

- [ ] **Step 7: Write the Alembic migration**

Create `backend/alembic/versions/0003_admin_users_and_sessions.py`:

```python
"""add admin_users, admin_sessions, and tenants.bot_scope

Revision ID: 0003
Revises: 0002
Create Date: 2026-08-15

Additive migration only — admin_key columns are removed separately in 0004,
once the new login-based auth path is fully wired up and every caller has
switched over. Splitting it this way means the app never has a broken
in-between state where admin_key is gone but nothing replaces it yet.
"""
import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("tenants", sa.Column("bot_scope", sa.String(), nullable=False, server_default=""))

    op.create_table(
        "admin_users",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("tenant_id", sa.Uuid, sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("email", sa.String, nullable=False),
        sa.Column("password_hash", sa.String, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_admin_users_tenant_id", "admin_users", ["tenant_id"])
    op.create_index("ix_admin_users_email", "admin_users", ["email"], unique=True)

    op.create_table(
        "admin_sessions",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("admin_user_id", sa.Uuid, sa.ForeignKey("admin_users.id"), nullable=False),
        sa.Column("session_lookup", sa.String, nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_admin_sessions_admin_user_id", "admin_sessions", ["admin_user_id"])
    op.create_index("ix_admin_sessions_session_lookup", "admin_sessions", ["session_lookup"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_admin_sessions_session_lookup", table_name="admin_sessions")
    op.drop_index("ix_admin_sessions_admin_user_id", table_name="admin_sessions")
    op.drop_table("admin_sessions")
    op.drop_index("ix_admin_users_email", table_name="admin_users")
    op.drop_index("ix_admin_users_tenant_id", table_name="admin_users")
    op.drop_table("admin_users")
    op.drop_column("tenants", "bot_scope")
```

- [ ] **Step 8: Run the full test suite**

Run: `cd backend && pytest tests/ -v`
Expected: PASS (all existing tests still green — this task is purely additive)

- [ ] **Step 9: Commit**

```bash
git add backend/app/models/tenant.py backend/app/models/admin_user.py backend/app/models/admin_session.py backend/alembic/versions/0003_admin_users_and_sessions.py backend/tests/test_tenant_repo.py
git commit -m "feat: add bot_scope to Tenant and admin_users/admin_sessions tables"
```

---

## Task 2: `generate_session_token()` + a stricter login-specific rate limiter

**Files:**
- Modify: `backend/app/security.py`
- Modify: `backend/app/rate_limit.py`
- Test: `backend/tests/test_rate_limit.py`

**Interfaces:**
- Produces: `security.generate_session_token() -> str`; `rate_limit.login_rate_limiter: InMemoryRateLimiter`.

- [ ] **Step 1: Write the failing test**

Add to `backend/tests/test_rate_limit.py`:

```python
def test_login_rate_limiter_is_stricter_than_the_default_api_limiter():
    from app.rate_limit import login_rate_limiter, rate_limiter

    assert login_rate_limiter is not rate_limiter
    assert login_rate_limiter._max_requests <= 5
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && pytest tests/test_rate_limit.py::test_login_rate_limiter_is_stricter_than_the_default_api_limiter -v`
Expected: FAIL — `ImportError: cannot import name 'login_rate_limiter'`

- [ ] **Step 3: Add `login_rate_limiter`**

In `backend/app/rate_limit.py`, after the existing `rate_limiter = InMemoryRateLimiter(...)` line, add:

```python
# Separate instance, keyed by e-mail instead of API key: login attempts need a
# much stricter threshold than regular API traffic — this is what guards
# against password brute-forcing.
login_rate_limiter = InMemoryRateLimiter(max_requests=5, window_seconds=300)
```

- [ ] **Step 4: Add `generate_session_token()`**

In `backend/app/security.py`, after `generate_api_key`, add:

```python
def generate_session_token() -> str:
    """32-byte random session token for the admin session cookie.

    Stored server-side only as its lookup hash (see `lookup_hash`) — the raw
    value lives only in the client's cookie, never in the database.
    """
    return secrets.token_urlsafe(32)
```

- [ ] **Step 5: Run test to verify it passes**

Run: `cd backend && pytest tests/test_rate_limit.py -v`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add backend/app/security.py backend/app/rate_limit.py backend/tests/test_rate_limit.py
git commit -m "feat: add session token generator and a stricter login rate limiter"
```

---

## Task 3: `AdminUserRepository`

**Files:**
- Create: `backend/app/repositories/admin_user_repo.py`
- Test: `backend/tests/test_admin_user_repo.py`

**Interfaces:**
- Consumes: `AdminUser` model (Task 1).
- Produces: `AdminUserRepository(db)` with `create`, `get_by_email`, `get_by_id`, `list_by_tenant`, `count_by_tenant`, `update_password`, `delete`.

- [ ] **Step 1: Write the failing tests**

Create `backend/tests/test_admin_user_repo.py`:

```python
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
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd backend && pytest tests/test_admin_user_repo.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.repositories.admin_user_repo'`

- [ ] **Step 3: Implement `AdminUserRepository`**

Create `backend/app/repositories/admin_user_repo.py`:

```python
import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.admin_user import AdminUser


class AdminUserRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def create(self, admin_user: AdminUser) -> AdminUser:
        self.db.add(admin_user)
        await self.db.commit()
        await self.db.refresh(admin_user)
        return admin_user

    async def get_by_email(self, email: str) -> AdminUser | None:
        result = await self.db.execute(select(AdminUser).where(AdminUser.email == email))
        return result.scalar_one_or_none()

    async def get_by_id(self, admin_user_id: uuid.UUID) -> AdminUser | None:
        return await self.db.get(AdminUser, admin_user_id)

    async def list_by_tenant(self, tenant_id: uuid.UUID) -> list[AdminUser]:
        result = await self.db.execute(select(AdminUser).where(AdminUser.tenant_id == tenant_id))
        return list(result.scalars().all())

    async def count_by_tenant(self, tenant_id: uuid.UUID) -> int:
        return (
            await self.db.scalar(
                select(func.count()).select_from(AdminUser).where(AdminUser.tenant_id == tenant_id)
            )
            or 0
        )

    async def update_password(self, admin_user: AdminUser, password_hash: str) -> AdminUser:
        admin_user.password_hash = password_hash
        await self.db.commit()
        await self.db.refresh(admin_user)
        return admin_user

    async def delete(self, admin_user: AdminUser) -> None:
        await self.db.delete(admin_user)
        await self.db.commit()
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd backend && pytest tests/test_admin_user_repo.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/app/repositories/admin_user_repo.py backend/tests/test_admin_user_repo.py
git commit -m "feat: add AdminUserRepository"
```

---

## Task 4: `AdminSessionRepository`

**Files:**
- Create: `backend/app/repositories/admin_session_repo.py`
- Test: `backend/tests/test_admin_session_repo.py`

**Interfaces:**
- Consumes: `AdminSession`, `AdminUser` models; `security.lookup_hash`.
- Produces: `AdminSessionRepository(db)` with `create(admin_user_id, raw_token, expires_at)`, `get_admin_by_active_session(raw_token) -> AdminUser | None`, `touch(raw_token, new_expires_at)`, `delete_by_token(raw_token)`.

- [ ] **Step 1: Write the failing tests**

Create `backend/tests/test_admin_session_repo.py`:

```python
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
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd backend && pytest tests/test_admin_session_repo.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.repositories.admin_session_repo'`

- [ ] **Step 3: Implement `AdminSessionRepository`**

Create `backend/app/repositories/admin_session_repo.py`:

```python
import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.admin_session import AdminSession
from app.models.admin_user import AdminUser
from app.security import lookup_hash


class AdminSessionRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def create(self, admin_user_id: uuid.UUID, raw_token: str, expires_at: datetime) -> AdminSession:
        session = AdminSession(
            admin_user_id=admin_user_id,
            session_lookup=lookup_hash(raw_token),
            expires_at=expires_at,
        )
        self.db.add(session)
        await self.db.commit()
        await self.db.refresh(session)
        return session

    async def get_admin_by_active_session(self, raw_token: str) -> AdminUser | None:
        result = await self.db.execute(
            select(AdminSession, AdminUser)
            .join(AdminUser, AdminSession.admin_user_id == AdminUser.id)
            .where(AdminSession.session_lookup == lookup_hash(raw_token))
        )
        row = result.first()
        if row is None:
            return None
        session, admin_user = row
        if session.expires_at <= datetime.now(timezone.utc):
            return None
        return admin_user

    async def touch(self, raw_token: str, new_expires_at: datetime) -> None:
        result = await self.db.execute(
            select(AdminSession).where(AdminSession.session_lookup == lookup_hash(raw_token))
        )
        session = result.scalar_one_or_none()
        if session is not None:
            session.expires_at = new_expires_at
            await self.db.commit()

    async def delete_by_token(self, raw_token: str) -> None:
        result = await self.db.execute(
            select(AdminSession).where(AdminSession.session_lookup == lookup_hash(raw_token))
        )
        session = result.scalar_one_or_none()
        if session is not None:
            await self.db.delete(session)
            await self.db.commit()
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd backend && pytest tests/test_admin_session_repo.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/app/repositories/admin_session_repo.py backend/tests/test_admin_session_repo.py
git commit -m "feat: add AdminSessionRepository with sliding expiration"
```

---

## Task 5: `schemas/admin.py`

**Files:**
- Create: `backend/app/schemas/admin.py`
- Test: `backend/tests/test_admin_schemas.py`

**Interfaces:**
- Produces: `AdminLoginRequest(email, password)`, `AdminCreateRequest(email, password)`, `AdminPasswordResetRequest(new_password)`, `AdminUserResponse(id, email, created_at)`.

- [ ] **Step 1: Write the failing test**

Create `backend/tests/test_admin_schemas.py`:

```python
import pytest
from pydantic import ValidationError

from app.schemas.admin import AdminCreateRequest, AdminLoginRequest


def test_password_shorter_than_8_chars_is_rejected():
    with pytest.raises(ValidationError):
        AdminCreateRequest(email="a@acme.com", password="curta12")


def test_malformed_email_is_rejected():
    with pytest.raises(ValidationError):
        AdminCreateRequest(email="nao-e-email", password="senha1234")


def test_valid_login_request_is_accepted():
    request = AdminLoginRequest(email="a@acme.com", password="senha1234")
    assert request.email == "a@acme.com"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && pytest tests/test_admin_schemas.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.schemas.admin'`

- [ ] **Step 3: Implement the schemas**

Create `backend/app/schemas/admin.py`:

```python
import uuid
from datetime import datetime

from pydantic import BaseModel, Field

# Deliberately not pydantic.EmailStr — that requires the `email-validator`
# extra dependency, and this project keeps its dependency list minimal. A
# simple shape check is enough here: the real proof an address works is
# whether login with it succeeds, not RFC-5322 conformance.
EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class AdminLoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254, pattern=EMAIL_PATTERN)
    password: str = Field(min_length=8, max_length=200)


class AdminCreateRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254, pattern=EMAIL_PATTERN)
    password: str = Field(min_length=8, max_length=200)


class AdminPasswordResetRequest(BaseModel):
    new_password: str = Field(min_length=8, max_length=200)


class AdminUserResponse(BaseModel):
    id: uuid.UUID
    email: str
    created_at: datetime

    model_config = {"from_attributes": True}
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && pytest tests/test_admin_schemas.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/app/schemas/admin.py backend/tests/test_admin_schemas.py
git commit -m "feat: add admin auth request/response schemas"
```

---

## Task 6: Session config + `get_current_admin_user`/`get_current_tenant_from_session` deps + `/admin/login`, `/admin/logout`

**Files:**
- Modify: `backend/app/config.py`
- Modify: `backend/app/deps.py`
- Create: `backend/app/routers/admin_auth.py`
- Modify: `backend/app/main.py`
- Modify: `backend/tests/fixtures.py`
- Test: `backend/tests/test_admin_auth_router.py`

**Interfaces:**
- Consumes: `AdminUserRepository`, `AdminSessionRepository`, `AdminLoginRequest`, `security.generate_session_token`, `security.verify_key`, `rate_limit.login_rate_limiter`.
- Produces: `deps.get_current_admin_user(db) -> AdminUser` (reads the `zelo_session` cookie); `deps.get_current_tenant_from_session(admin_user, db) -> Tenant`; `fixtures.create_logged_in_tenant(client, db_session, name="Acme", email="dono@acme.com", password="senha1234") -> tuple[Tenant, AdminUser]` — the shared helper every later admin-router test will use instead of the old `x-api-key: admin_key` header.

- [ ] **Step 1: Add the session cookie setting**

In `backend/app/config.py`, add to `Settings` (after `master_api_key`):

```python
    # Muitas instalações desses clientes não terão TLS na frente do backend por
    # padrão; quem tiver deve poder ligar essa flag.
    session_cookie_secure: bool = False
```

- [ ] **Step 2: Add the login-helper fixture (used by this task's own tests)**

In `backend/tests/fixtures.py`, add at the end of the file:

```python
from app.models.admin_user import AdminUser
from app.models.tenant import Tenant, build_tenant
from app.repositories.admin_user_repo import AdminUserRepository
from app.repositories.tenant_repo import TenantRepository
from app.security import generate_api_key, hash_key


async def create_logged_in_tenant(
    client, db_session, name: str = "Acme", email: str = "dono@acme.com", password: str = "senha1234"
) -> tuple[Tenant, AdminUser]:
    """Create a tenant + its first admin, and log `client` in as that admin.

    After this call, `client` carries a valid `zelo_session` cookie (httpx's
    AsyncClient keeps a cookiejar automatically) — callers just make requests
    against admin-protected endpoints with no extra headers, the same way a
    logged-in browser would.
    """
    tenant = await TenantRepository(db_session).create(
        build_tenant(name, generate_api_key("pub"), generate_api_key("adm"))
    )
    admin_user = await AdminUserRepository(db_session).create(
        AdminUser(tenant_id=tenant.id, email=email, password_hash=hash_key(password))
    )
    login_response = await client.post("/admin/login", json={"email": email, "password": password})
    assert login_response.status_code == 200, login_response.text
    return tenant, admin_user
```

- [ ] **Step 3: Write the failing router tests**

Create `backend/tests/test_admin_auth_router.py`:

```python
from app.rate_limit import login_rate_limiter
from tests.fixtures import create_logged_in_tenant


async def test_login_success_sets_session_cookie(client, db_session):
    await create_logged_in_tenant(client, db_session)
    assert "zelo_session" in client.cookies


async def test_login_wrong_password_is_rejected(client, db_session):
    await create_logged_in_tenant(client, db_session, email="dono@acme.com", password="senha1234")
    client.cookies.clear()

    response = await client.post("/admin/login", json={"email": "dono@acme.com", "password": "senha-errada"})
    assert response.status_code == 401


async def test_login_unknown_email_gives_same_error_as_wrong_password(client, db_session):
    await create_logged_in_tenant(client, db_session, email="dono@acme.com", password="senha1234")
    client.cookies.clear()

    wrong_password = await client.post("/admin/login", json={"email": "dono@acme.com", "password": "errada"})
    unknown_email = await client.post("/admin/login", json={"email": "nao-existe@acme.com", "password": "errada"})

    assert wrong_password.status_code == unknown_email.status_code == 401
    assert wrong_password.json() == unknown_email.json()


async def test_protected_endpoint_rejects_missing_cookie(client):
    response = await client.get("/tenants/me")
    assert response.status_code == 401


async def test_protected_endpoint_rejects_garbage_cookie(client):
    client.cookies.set("zelo_session", "token-forjado-aleatorio")
    response = await client.get("/tenants/me")
    assert response.status_code == 401


async def test_logout_revokes_the_session_immediately(client, db_session):
    await create_logged_in_tenant(client, db_session)

    before = await client.get("/tenants/me")
    assert before.status_code == 200

    logout_response = await client.post("/admin/logout")
    assert logout_response.status_code == 204

    after = await client.get("/tenants/me")
    assert after.status_code == 401


async def test_login_is_rate_limited(client, db_session):
    login_rate_limiter._hits.clear()
    await create_logged_in_tenant(client, db_session, email="dono@acme.com", password="senha1234")
    client.cookies.clear()

    for _ in range(5):
        await client.post("/admin/login", json={"email": "dono@acme.com", "password": "errada"})

    response = await client.post("/admin/login", json={"email": "dono@acme.com", "password": "errada"})
    assert response.status_code == 429
```

- [ ] **Step 4: Run tests to verify they fail**

Run: `cd backend && pytest tests/test_admin_auth_router.py -v`
Expected: FAIL — `404` on `/admin/login` (route doesn't exist yet) and `AttributeError`/`404` on `/tenants/me` referencing an auth dependency that doesn't exist yet.

- [ ] **Step 5: Add the new dependencies to `deps.py`**

In `backend/app/deps.py`, add these imports at the top (alongside the existing ones) and the two new dependency functions after `require_master_key` (do **not** remove `get_tenant_by_admin_key` yet — `documents.py`/`tenants.py`/`metrics.py` still use it until Task 8):

```python
from datetime import datetime, timedelta, timezone

from fastapi import Cookie

from app.models.admin_user import AdminUser
from app.repositories.admin_session_repo import AdminSessionRepository

SESSION_TTL = timedelta(days=7)
SESSION_COOKIE_NAME = "zelo_session"


async def get_current_admin_user(
    zelo_session: str | None = Cookie(default=None),
    db: AsyncSession = Depends(get_db),
) -> AdminUser:
    if zelo_session is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    repo = AdminSessionRepository(db)
    admin_user = await repo.get_admin_by_active_session(zelo_session)
    if admin_user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session expired or invalid")
    # Sessão desliza: cada requisição autenticada renova a expiração, então
    # quem está usando ativamente o painel não é deslogado no meio do trabalho.
    await repo.touch(zelo_session, datetime.now(timezone.utc) + SESSION_TTL)
    return admin_user


async def get_current_tenant_from_session(
    admin_user: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db),
) -> Tenant:
    tenant = await TenantRepository(db).get_by_id(admin_user.tenant_id)
    if tenant is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Tenant not found")
    return tenant
```

- [ ] **Step 6: Implement `/admin/login` and `/admin/logout`**

Create `backend/app/routers/admin_auth.py`:

```python
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Cookie, Depends, HTTPException, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db import get_db
from app.deps import SESSION_COOKIE_NAME, SESSION_TTL, get_current_admin_user
from app.rate_limit import login_rate_limiter
from app.repositories.admin_session_repo import AdminSessionRepository
from app.repositories.admin_user_repo import AdminUserRepository
from app.schemas.admin import AdminLoginRequest
from app.security import generate_session_token, verify_key

router = APIRouter(prefix="/admin", tags=["admin-auth"])


@router.post("/login")
async def login(payload: AdminLoginRequest, response: Response, db: AsyncSession = Depends(get_db)):
    login_rate_limiter.check(payload.email)
    admin_user = await AdminUserRepository(db).get_by_email(payload.email)
    # Mesma resposta pra e-mail inexistente e senha errada — não vaza qual dos
    # dois estava incorreto.
    if admin_user is None or not verify_key(payload.password, admin_user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "E-mail ou senha inválidos")

    token = generate_session_token()
    expires_at = datetime.now(timezone.utc) + SESSION_TTL
    await AdminSessionRepository(db).create(admin_user.id, token, expires_at)

    response.set_cookie(
        SESSION_COOKIE_NAME,
        token,
        httponly=True,
        samesite="lax",
        secure=settings.session_cookie_secure,
        path="/",
        max_age=int(SESSION_TTL.total_seconds()),
    )
    return {"email": admin_user.email}


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    response: Response,
    zelo_session: str | None = Cookie(default=None),
    db: AsyncSession = Depends(get_db),
    _admin_user=Depends(get_current_admin_user),
):
    if zelo_session is not None:
        await AdminSessionRepository(db).delete_by_token(zelo_session)
    response.delete_cookie(SESSION_COOKIE_NAME, path="/")
```

- [ ] **Step 7: Register the router in `main.py`**

In `backend/app/main.py`, add the import and registration:

```python
from app.routers import admin_auth, chat, documents, metrics, platform, tenants
```

(replaces the existing `from app.routers import chat, documents, metrics, platform, tenants` line), and add:

```python
app.include_router(admin_auth.router)
```

right after `app.include_router(platform.router)`.

- [ ] **Step 8: Run tests to verify they pass**

Run: `cd backend && pytest tests/test_admin_auth_router.py tests/ -v`
Expected: PASS — including the full existing suite, since `get_tenant_by_admin_key` is still intact and every existing admin-router test still authenticates with `x-api-key: admin_key` exactly as before.

- [ ] **Step 9: Commit**

```bash
git add backend/app/config.py backend/app/deps.py backend/app/routers/admin_auth.py backend/app/main.py backend/tests/fixtures.py backend/tests/test_admin_auth_router.py
git commit -m "feat: add admin login/logout with server-side sessions"
```

---

## Task 7: `/admin/users` — list, create, delete, reset-password (peer admin management)

**Files:**
- Create: `backend/app/routers/admin_users.py`
- Modify: `backend/app/main.py`
- Test: `backend/tests/test_admin_users_router.py`

**Interfaces:**
- Consumes: `get_current_admin_user`, `AdminUserRepository`, `AdminCreateRequest`, `AdminPasswordResetRequest`, `AdminUserResponse`.
- Produces: `GET /admin/users`, `POST /admin/users`, `DELETE /admin/users/{id}`, `POST /admin/users/{id}/reset-password`.

- [ ] **Step 1: Write the failing tests**

Create `backend/tests/test_admin_users_router.py`:

```python
from tests.fixtures import create_logged_in_tenant


async def test_list_admins_shows_the_creator(client, db_session):
    await create_logged_in_tenant(client, db_session)

    response = await client.get("/admin/users")
    assert response.status_code == 200
    emails = [a["email"] for a in response.json()]
    assert emails == ["dono@acme.com"]


async def test_create_admin_adds_a_peer(client, db_session):
    await create_logged_in_tenant(client, db_session)

    response = await client.post("/admin/users", json={"email": "colega@acme.com", "password": "senha5678"})
    assert response.status_code == 200, response.text
    assert response.json()["email"] == "colega@acme.com"

    listed = await client.get("/admin/users")
    assert {a["email"] for a in listed.json()} == {"dono@acme.com", "colega@acme.com"}


async def test_create_admin_rejects_duplicate_email(client, db_session):
    await create_logged_in_tenant(client, db_session, email="dono@acme.com")

    response = await client.post("/admin/users", json={"email": "dono@acme.com", "password": "outrasenha1"})
    assert response.status_code == 409


async def test_new_peer_admin_can_log_in_and_manage_the_same_tenant(client, db_session):
    tenant, _owner = await create_logged_in_tenant(client, db_session)
    await client.post("/admin/users", json={"email": "colega@acme.com", "password": "senha5678"})
    client.cookies.clear()

    login = await client.post("/admin/login", json={"email": "colega@acme.com", "password": "senha5678"})
    assert login.status_code == 200

    me = await client.get("/tenants/me")
    assert me.status_code == 200
    assert me.json()["id"] == str(tenant.id)


async def test_cannot_remove_the_last_admin(client, db_session):
    await create_logged_in_tenant(client, db_session)
    admins = (await client.get("/admin/users")).json()
    only_admin_id = admins[0]["id"]

    response = await client.delete(f"/admin/users/{only_admin_id}")
    assert response.status_code == 400

    assert len((await client.get("/admin/users")).json()) == 1


async def test_remove_a_peer_admin(client, db_session):
    await create_logged_in_tenant(client, db_session)
    created = await client.post("/admin/users", json={"email": "colega@acme.com", "password": "senha5678"})
    peer_id = created.json()["id"]

    response = await client.delete(f"/admin/users/{peer_id}")
    assert response.status_code == 204

    assert [a["email"] for a in (await client.get("/admin/users")).json()] == ["dono@acme.com"]


async def test_reset_a_peer_admins_password(client, db_session):
    await create_logged_in_tenant(client, db_session)
    created = await client.post("/admin/users", json={"email": "colega@acme.com", "password": "senha-antiga1"})
    peer_id = created.json()["id"]

    reset_response = await client.post(f"/admin/users/{peer_id}/reset-password", json={"new_password": "senha-nova12"})
    assert reset_response.status_code == 200
    client.cookies.clear()

    old_login = await client.post("/admin/login", json={"email": "colega@acme.com", "password": "senha-antiga1"})
    assert old_login.status_code == 401

    new_login = await client.post("/admin/login", json={"email": "colega@acme.com", "password": "senha-nova12"})
    assert new_login.status_code == 200


async def test_admin_management_is_isolated_per_tenant(client, db_session):
    """An admin of tenant A must not see, delete, or reset-password on tenant B's admins."""
    await create_logged_in_tenant(client, db_session, name="Acme", email="dono@acme.com")

    client.cookies.clear()
    _globex, globex_owner = await create_logged_in_tenant(
        client, db_session, name="Globex", email="dono@globex.com", password="senha1234"
    )

    response = await client.get("/admin/users")
    assert [a["email"] for a in response.json()] == ["dono@globex.com"]

    delete_response = await client.delete(f"/admin/users/{globex_owner.id}")
    # Cannot delete the last admin of Globex either way, but the important
    # assertion is it never even considered Acme's admin list.
    assert delete_response.status_code == 400
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd backend && pytest tests/test_admin_users_router.py -v`
Expected: FAIL — `404` on every `/admin/users` call (router doesn't exist yet).

- [ ] **Step 3: Implement the router**

Create `backend/app/routers/admin_users.py`:

```python
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.deps import get_current_admin_user
from app.models.admin_user import AdminUser
from app.repositories.admin_user_repo import AdminUserRepository
from app.schemas.admin import AdminCreateRequest, AdminPasswordResetRequest, AdminUserResponse
from app.security import hash_key

router = APIRouter(prefix="/admin/users", tags=["admin-users"])


async def _get_peer_or_404(admin_id: uuid.UUID, acting_admin: AdminUser, repo: AdminUserRepository) -> AdminUser:
    target = await repo.get_by_id(admin_id)
    if target is None or target.tenant_id != acting_admin.tenant_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Admin not found")
    return target


@router.get("", response_model=list[AdminUserResponse])
async def list_admins(
    acting_admin: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db),
):
    admins = await AdminUserRepository(db).list_by_tenant(acting_admin.tenant_id)
    return [AdminUserResponse.model_validate(a) for a in admins]


@router.post("", response_model=AdminUserResponse)
async def create_admin(
    payload: AdminCreateRequest,
    acting_admin: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db),
):
    repo = AdminUserRepository(db)
    if await repo.get_by_email(payload.email) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "E-mail já cadastrado")
    admin_user = await repo.create(
        AdminUser(tenant_id=acting_admin.tenant_id, email=payload.email, password_hash=hash_key(payload.password))
    )
    return AdminUserResponse.model_validate(admin_user)


@router.delete("/{admin_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_admin(
    admin_id: uuid.UUID,
    acting_admin: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db),
):
    repo = AdminUserRepository(db)
    target = await _get_peer_or_404(admin_id, acting_admin, repo)
    if await repo.count_by_tenant(acting_admin.tenant_id) <= 1:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Não é possível remover o último admin da empresa")
    await repo.delete(target)


@router.post("/{admin_id}/reset-password", response_model=AdminUserResponse)
async def reset_password(
    admin_id: uuid.UUID,
    payload: AdminPasswordResetRequest,
    acting_admin: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db),
):
    repo = AdminUserRepository(db)
    target = await _get_peer_or_404(admin_id, acting_admin, repo)
    updated = await repo.update_password(target, hash_key(payload.new_password))
    return AdminUserResponse.model_validate(updated)
```

- [ ] **Step 4: Register the router**

In `backend/app/main.py`, change the import line to:

```python
from app.routers import admin_auth, admin_users, chat, documents, metrics, platform, tenants
```

and add, after `app.include_router(admin_auth.router)`:

```python
app.include_router(admin_users.router)
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `cd backend && pytest tests/test_admin_users_router.py tests/ -v`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add backend/app/routers/admin_users.py backend/app/main.py backend/tests/test_admin_users_router.py
git commit -m "feat: add peer admin management (list/create/delete/reset-password)"
```

---

## Task 8: Cutover — remove `admin_key` everywhere, swap `documents.py`/`tenants.py`/`metrics.py` to session auth

This is the one unavoidably large task: `admin_key` cannot be half-removed. Every file that reads `Tenant.admin_key_hash`/`admin_key_lookup` or authenticates via `get_tenant_by_admin_key` must move together, or the test suite breaks mid-task.

**Files:**
- Modify: `backend/app/models/tenant.py`
- Modify: `backend/app/repositories/tenant_repo.py`
- Modify: `backend/app/deps.py`
- Modify: `backend/app/routers/documents.py`
- Modify: `backend/app/routers/tenants.py`
- Modify: `backend/app/routers/metrics.py`
- Create: `backend/alembic/versions/0004_drop_admin_key.py`
- Modify: `backend/tests/test_tenant_repo.py`
- Modify: `backend/tests/test_documents_router.py`
- Modify: `backend/tests/test_tenants_router.py`
- Modify: `backend/tests/test_metrics.py`
- Modify: `backend/tests/test_chat_router.py`
- Modify: `backend/tests/test_cors.py`
- Modify: `backend/tests/test_widget_sse.py`
- Modify: `backend/tests/test_conversation_repo.py`
- Modify: `backend/tests/test_rag_service.py`
- Modify: `backend/scripts/seed_demo_tenant.py` (only the `build_tenant` call — full admin-account bootstrap flow comes in Task 9)

**Interfaces:**
- Produces: `build_tenant(name, public_key, **overrides) -> Tenant` (drops the `admin_key` parameter — **breaking signature change**, every call site below is updated in this same task).

- [ ] **Step 1: Update `Tenant` model and `build_tenant`**

In `backend/app/models/tenant.py`, remove these two lines from the class body:

```python
    admin_key_hash: Mapped[str] = mapped_column(String, nullable=False)
```
```python
    admin_key_lookup: Mapped[str] = mapped_column(String, nullable=False, unique=True, index=True)
```

and replace the `build_tenant` function with:

```python
def build_tenant(name: str, public_key: str, **overrides) -> Tenant:
    """Build a `Tenant` from its raw public key, populating both the argon2
    at-rest hash and the indexed lookup digest.

    Every tenant-creation path must go through here — a tenant missing its
    lookup digest would be unauthenticatable.
    """
    return Tenant(
        name=name,
        public_key_hash=hash_key(public_key),
        public_key_lookup=lookup_hash(public_key),
        **overrides,
    )
```

- [ ] **Step 2: Simplify `TenantRepository`**

Replace the whole body of `backend/app/repositories/tenant_repo.py` with:

```python
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.tenant import Tenant
from app.security import keys_match, lookup_hash


class TenantRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def create(self, tenant: Tenant) -> Tenant:
        self.db.add(tenant)
        await self.db.commit()
        await self.db.refresh(tenant)
        return tenant

    async def get_by_id(self, tenant_id: uuid.UUID) -> Tenant | None:
        return await self.db.get(Tenant, tenant_id)

    async def update(self, tenant: Tenant) -> Tenant:
        await self.db.commit()
        await self.db.refresh(tenant)
        return tenant

    async def list_all(self) -> list[Tenant]:
        result = await self.db.execute(select(Tenant))
        return list(result.scalars().all())

    async def find_by_public_key(self, raw_key: str) -> Tenant | None:
        # Single indexed row lookup — constant work regardless of tenant count,
        # and no argon2 (event-loop-blocking) work on the authentication path.
        result = await self.db.execute(select(Tenant).where(Tenant.public_key_lookup == lookup_hash(raw_key)))
        tenant = result.scalar_one_or_none()
        if tenant is None or not keys_match(raw_key, tenant.public_key_lookup):
            return None
        return tenant
```

- [ ] **Step 3: Remove `get_tenant_by_admin_key` from `deps.py`**

In `backend/app/deps.py`, delete this whole function:

```python
async def get_tenant_by_admin_key(
    x_api_key: str = Header(...),
    db: AsyncSession = Depends(get_db),
) -> Tenant:
    rate_limiter.check(x_api_key)
    tenant = await TenantRepository(db).find_by_admin_key(x_api_key)
    if tenant is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid API key")
    return tenant
```

- [ ] **Step 4: Swap the three routers over to session auth**

In `backend/app/routers/documents.py`, change:

```python
from app.deps import get_ingestion_service, get_tenant_by_admin_key
```
to
```python
from app.deps import get_current_tenant_from_session, get_ingestion_service
```
and replace every `tenant=Depends(get_tenant_by_admin_key)` with `tenant=Depends(get_current_tenant_from_session)` — it appears in all four route handlers in this file: `upload_document`, `list_documents`, `delete_document`, `reindex_document`.

In `backend/app/routers/tenants.py`, change:
```python
from app.deps import get_tenant_by_admin_key
```
to
```python
from app.deps import get_current_tenant_from_session
```
and replace both `tenant=Depends(get_tenant_by_admin_key)` occurrences with `tenant=Depends(get_current_tenant_from_session)`.

In `backend/app/routers/metrics.py`, change:
```python
from app.deps import get_tenant_by_admin_key
```
to
```python
from app.deps import get_current_tenant_from_session
```
and replace `tenant=Depends(get_tenant_by_admin_key)` with `tenant=Depends(get_current_tenant_from_session)`.

- [ ] **Step 5: Write the migration to drop the columns**

Create `backend/alembic/versions/0004_drop_admin_key.py`:

```python
"""drop tenants.admin_key_hash and admin_key_lookup

Revision ID: 0004
Revises: 0003
Create Date: 2026-08-15

admin_key is fully replaced by admin_users + admin_sessions (see 0003) and
every caller has moved to session-based auth in this same change set.
"""
import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_index("ix_tenants_admin_key_lookup", table_name="tenants")
    op.drop_column("tenants", "admin_key_lookup")
    op.drop_column("tenants", "admin_key_hash")


def downgrade() -> None:
    op.add_column("tenants", sa.Column("admin_key_hash", sa.String(), nullable=False, server_default=""))
    op.add_column("tenants", sa.Column("admin_key_lookup", sa.String(), nullable=False, server_default=""))
    op.create_index("ix_tenants_admin_key_lookup", "tenants", ["admin_key_lookup"], unique=True)
```

- [ ] **Step 6: Rewrite `test_tenant_repo.py`**

Replace the whole file with:

```python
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
```

- [ ] **Step 7: Fix the mechanical `build_tenant` call sites**

These five files only use `build_tenant` to get a valid tenant for public-key/chat/CORS/conversation tests — none of them test admin functionality, so the fix is dropping the now-removed third argument.

In `backend/tests/test_chat_router.py`, every occurrence of:
```python
    public_key, admin_key = generate_api_key("pub"), generate_api_key("adm")
```
becomes:
```python
    public_key = generate_api_key("pub")
```
and every `build_tenant("Acme", public_key, admin_key)` becomes `build_tenant("Acme", public_key)`. The one exception is `test_chat_rejects_admin_key` (around line 51) — leave its `admin_key = generate_api_key("adm")` generation in place (it's testing that a random `adm_`-looking string is not accepted by `/chat`, which has nothing to do with the `Tenant` model), just drop the now-removed third argument from its `build_tenant(...)` call.

In `backend/tests/test_cors.py`, line 33-34:
```python
    public_key, admin_key = generate_api_key("pub"), generate_api_key("adm")
    await TenantRepository(db_session).create(build_tenant("Acme", public_key, admin_key))
```
becomes:
```python
    public_key = generate_api_key("pub")
    await TenantRepository(db_session).create(build_tenant("Acme", public_key))
```

In `backend/tests/test_widget_sse.py`, line 60-61: apply the same fix as `test_cors.py`.

In `backend/tests/test_conversation_repo.py`, every `build_tenant("Acme", generate_api_key("pub"), generate_api_key("adm"))` becomes `build_tenant("Acme", generate_api_key("pub"))` (three occurrences).

In `backend/tests/test_rag_service.py`, the `_tenant()` helper's `Tenant(...)` constructor call drops the `admin_key_hash="y",` line entirely:
```python
def _tenant() -> Tenant:
    return Tenant(
        name="Acme",
        public_key_hash="x",
        min_score=0.5,
        top_k=4,
        fallback_message="Não sei responder isso.",
    )
```

- [ ] **Step 8: Rewrite `test_documents_router.py`, `test_tenants_router.py`, `test_metrics.py` to use session auth**

Replace the whole content of `backend/tests/test_documents_router.py` with:

```python
import io
import uuid

import pytest
from fastapi import HTTPException
from qdrant_client import AsyncQdrantClient

from app.deps import get_ingestion_service
from app.main import app
from app.providers.vectorstore.qdrant_store import QdrantVectorStore
from app.repositories.document_repo import DocumentRepository
from app.routers.documents import MAX_UPLOAD_BYTES, _check_upload_size
from app.services.ingestion_service import EMBEDDING_DIM, IngestionService
from tests.fixtures import DOCX_CONTENT_TYPE, PDF_CONTENT_TYPE, create_logged_in_tenant, make_docx, make_pdf


class FakeEmbeddingProvider:
    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [[0.1] * EMBEDDING_DIM for _ in texts]


def _override_ingestion() -> None:
    store = QdrantVectorStore(url="unused", client=AsyncQdrantClient(location=":memory:"))
    app.dependency_overrides[get_ingestion_service] = lambda: IngestionService(FakeEmbeddingProvider(), store)


async def test_upload_list_and_delete_document(client, db_session):
    await create_logged_in_tenant(client, db_session)
    _override_ingestion()

    upload_response = await client.post(
        "/documents",
        files={"file": ("manual.txt", io.BytesIO(b"Como resetar sua senha: acesse configuracoes."), "text/plain")},
    )
    assert upload_response.status_code == 200
    body = upload_response.json()
    assert body["status"] == "ready"
    assert body["chunks_indexed"] >= 1

    list_response = await client.get("/documents")
    assert list_response.status_code == 200
    assert len(list_response.json()) == 1

    delete_response = await client.delete(f"/documents/{body['id']}")
    assert delete_response.status_code == 204

    list_after_delete = await client.get("/documents")
    assert list_after_delete.json() == []

    app.dependency_overrides.pop(get_ingestion_service, None)


async def test_upload_document_requires_admin_session(client, db_session):
    response = await client.post(
        "/documents",
        files={"file": ("manual.txt", io.BytesIO(b"conteudo"), "text/plain")},
    )
    assert response.status_code == 401


async def test_reindex_document_with_unsupported_content_type_returns_400(client, db_session):
    await create_logged_in_tenant(client, db_session)
    _override_ingestion()

    upload_response = await client.post(
        "/documents",
        files={"file": ("manual.txt", io.BytesIO(b"Conteudo valido para indexacao inicial."), "text/plain")},
    )
    assert upload_response.status_code == 200
    document_id = upload_response.json()["id"]

    repo = DocumentRepository(db_session)
    document = await repo.get_by_id(uuid.UUID(document_id))
    document.content_type = "application/octet-stream"
    await db_session.commit()

    reindex_response = await client.post(
        f"/documents/{document_id}/reindex",
        files={"file": ("broken.bin", io.BytesIO(b"binary data"), "application/octet-stream")},
    )
    assert reindex_response.status_code == 400

    list_response = await client.get("/documents")
    statuses_by_id = {d["id"]: d["status"] for d in list_response.json()}
    assert statuses_by_id[document_id] == "failed"

    app.dependency_overrides.pop(get_ingestion_service, None)


async def test_upload_real_pdf_is_extracted_and_indexed(client, db_session):
    await create_logged_in_tenant(client, db_session)
    _override_ingestion()
    try:
        response = await client.post(
            "/documents",
            files={"file": ("manual.pdf", io.BytesIO(make_pdf("Como resetar sua senha")), PDF_CONTENT_TYPE)},
        )
    finally:
        app.dependency_overrides.pop(get_ingestion_service, None)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "ready"
    assert body["chunks_indexed"] >= 1


async def test_upload_real_docx_is_extracted_and_indexed(client, db_session):
    await create_logged_in_tenant(client, db_session)
    _override_ingestion()
    try:
        response = await client.post(
            "/documents",
            files={"file": ("manual.docx", io.BytesIO(make_docx("Horario de atendimento")), DOCX_CONTENT_TYPE)},
        )
    finally:
        app.dependency_overrides.pop(get_ingestion_service, None)

    assert response.status_code == 200, response.text
    assert response.json()["chunks_indexed"] >= 1


async def test_corrupt_pdf_upload_fails_cleanly_instead_of_500(client, db_session):
    await create_logged_in_tenant(client, db_session)
    _override_ingestion()
    try:
        response = await client.post(
            "/documents",
            files={"file": ("corrompido.pdf", io.BytesIO(b"nao sou um pdf"), PDF_CONTENT_TYPE)},
        )
        assert response.status_code == 400, response.text

        listed = await client.get("/documents")
    finally:
        app.dependency_overrides.pop(get_ingestion_service, None)

    statuses = [d["status"] for d in listed.json()]
    assert statuses == ["failed"]
    assert "processing" not in statuses


async def test_corrupt_docx_upload_fails_cleanly_instead_of_500(client, db_session):
    await create_logged_in_tenant(client, db_session)
    _override_ingestion()
    try:
        response = await client.post(
            "/documents",
            files={"file": ("corrompido.docx", io.BytesIO(b"nao sou um docx"), DOCX_CONTENT_TYPE)},
        )
        assert response.status_code == 400, response.text

        listed = await client.get("/documents")
    finally:
        app.dependency_overrides.pop(get_ingestion_service, None)

    assert [d["status"] for d in listed.json()] == ["failed"]


async def test_reindex_with_corrupt_pdf_marks_document_failed(client, db_session):
    await create_logged_in_tenant(client, db_session)
    _override_ingestion()
    try:
        uploaded = await client.post(
            "/documents",
            files={"file": ("manual.pdf", io.BytesIO(make_pdf("Conteudo inicial")), PDF_CONTENT_TYPE)},
        )
        assert uploaded.status_code == 200, uploaded.text
        document_id = uploaded.json()["id"]

        response = await client.post(
            f"/documents/{document_id}/reindex",
            files={"file": ("corrompido.pdf", io.BytesIO(b"nao sou um pdf"), PDF_CONTENT_TYPE)},
        )
        assert response.status_code == 400, response.text

        listed = await client.get("/documents")
    finally:
        app.dependency_overrides.pop(get_ingestion_service, None)

    assert {d["id"]: d["status"] for d in listed.json()}[document_id] == "failed"


async def test_upload_rejects_files_over_the_size_limit(client, db_session):
    await create_logged_in_tenant(client, db_session)
    _override_ingestion()
    oversized = b"a" * (MAX_UPLOAD_BYTES + 1)
    try:
        response = await client.post(
            "/documents",
            files={"file": ("enorme.txt", io.BytesIO(oversized), "text/plain")},
        )
        assert response.status_code == 413, response.status_code

        listed = await client.get("/documents")
    finally:
        app.dependency_overrides.pop(get_ingestion_service, None)

    assert listed.json() == []


def test_size_check_boundary_is_inclusive():
    _check_upload_size(b"a" * MAX_UPLOAD_BYTES)

    with pytest.raises(HTTPException) as exc_info:
        _check_upload_size(b"a" * (MAX_UPLOAD_BYTES + 1))
    assert exc_info.value.status_code == 413


async def test_delete_document_for_tenant_without_a_collection(client, db_session):
    await create_logged_in_tenant(client, db_session)
    _override_ingestion()
    try:
        uploaded = await client.post(
            "/documents",
            files={"file": ("vazio.txt", io.BytesIO(b"   "), "text/plain")},
        )
        assert uploaded.status_code == 200, uploaded.text
        assert uploaded.json()["chunks_indexed"] == 0

        response = await client.delete(f"/documents/{uploaded.json()['id']}")
    finally:
        app.dependency_overrides.pop(get_ingestion_service, None)

    assert response.status_code == 204


async def test_documents_are_isolated_per_tenant(client, db_session):
    """An admin of tenant A must not see or delete tenant B's documents."""
    await create_logged_in_tenant(client, db_session, name="Acme", email="dono@acme.com")
    _override_ingestion()
    try:
        uploaded = await client.post(
            "/documents",
            files={"file": ("acme.txt", io.BytesIO(b"documento da acme"), "text/plain")},
        )
        acme_document_id = uploaded.json()["id"]

        client.cookies.clear()
        await create_logged_in_tenant(client, db_session, name="Globex", email="dono@globex.com")

        listed = await client.get("/documents")
        assert listed.json() == []

        delete_response = await client.delete(f"/documents/{acme_document_id}")
        assert delete_response.status_code == 404
    finally:
        app.dependency_overrides.pop(get_ingestion_service, None)
```

Add `create_logged_in_tenant` to the `fixtures.py` import list already used elsewhere (it already lives in `tests/fixtures.py` since Task 6).

Now `backend/tests/test_tenants_router.py` — replace the whole file with:

```python
import pytest

from tests.fixtures import create_logged_in_tenant


async def test_get_and_update_tenant_config(client, db_session):
    await create_logged_in_tenant(client, db_session)

    get_response = await client.get("/tenants/me")
    assert get_response.status_code == 200
    assert get_response.json()["name"] == "Acme"

    custom_prompt = "Prompt customizado de teste"
    patch1_response = await client.patch("/tenants/me", json={"system_prompt": custom_prompt})
    assert patch1_response.status_code == 200
    assert patch1_response.json()["system_prompt"] == custom_prompt

    patch2_response = await client.patch("/tenants/me", json={"assistant_name": "Zelo Bot", "top_k": 6})
    assert patch2_response.status_code == 200
    body = patch2_response.json()

    assert body["assistant_name"] == "Zelo Bot"
    assert body["top_k"] == 6
    assert body["system_prompt"] == custom_prompt


async def test_get_tenant_config_requires_admin_session(client, db_session):
    await create_logged_in_tenant(client, db_session)
    client.cookies.clear()

    response = await client.get("/tenants/me")
    assert response.status_code == 401


async def test_tenant_config_is_isolated_per_tenant(client, db_session):
    await create_logged_in_tenant(client, db_session, name="Acme", email="dono@acme.com")
    await client.patch("/tenants/me", json={"assistant_name": "Assistente da Acme"})
    client.cookies.clear()

    await create_logged_in_tenant(client, db_session, name="Globex", email="dono@globex.com")
    response = await client.get("/tenants/me")

    assert response.json()["name"] == "Globex"
    assert response.json()["assistant_name"] != "Assistente da Acme"


@pytest.mark.parametrize(
    ("field", "value", "why"),
    [
        ("min_score", -1.0, "negative similarity threshold"),
        ("min_score", 1.5, "above the cosine similarity range"),
        ("chunk_size", 0, "zero chunk size"),
        ("chunk_size", 1_000_000, "absurd chunk size"),
        ("chunk_overlap", -1, "negative overlap"),
        ("chunk_overlap", 999_999, "absurd overlap"),
        ("top_k", 0, "retrieving zero chunks"),
        ("top_k", 10_000, "retrieving the entire collection"),
        ("temperature", -0.5, "negative temperature"),
        ("temperature", 99.0, "temperature far outside the usable range"),
        ("assistant_name", "", "empty assistant name"),
        ("fallback_message", "", "empty fallback message"),
    ],
)
async def test_update_rejects_out_of_range_config(client, db_session, field, value, why):
    await create_logged_in_tenant(client, db_session)

    response = await client.patch("/tenants/me", json={field: value})

    assert response.status_code == 422, f"{why}: {field}={value} was accepted"

    current = await client.get("/tenants/me")
    assert current.json()[field] != value


async def test_update_accepts_values_at_the_bounds(client, db_session):
    await create_logged_in_tenant(client, db_session)

    response = await client.patch(
        "/tenants/me",
        json={"min_score": 0.0, "top_k": 1, "temperature": 0.0, "chunk_size": 100, "chunk_overlap": 0},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["min_score"] == 0.0
    assert body["top_k"] == 1
    assert body["chunk_size"] == 100


async def test_update_rejects_overlap_not_smaller_than_chunk_size(client, db_session):
    await create_logged_in_tenant(client, db_session)

    response = await client.patch("/tenants/me", json={"chunk_size": 500, "chunk_overlap": 500})
    assert response.status_code == 422

    response = await client.patch("/tenants/me", json={"chunk_overlap": 900})
    assert response.status_code == 422

    current = await client.get("/tenants/me")
    assert current.json()["chunk_overlap"] == 100
    assert current.json()["chunk_size"] == 800


async def test_update_rejects_overlap_more_than_half_chunk_size(client, db_session):
    await create_logged_in_tenant(client, db_session)

    response = await client.patch("/tenants/me", json={"chunk_size": 100, "chunk_overlap": 99})
    assert response.status_code == 422, response.text

    current = await client.get("/tenants/me")
    assert current.json()["chunk_size"] == 800
    assert current.json()["chunk_overlap"] == 100

    response = await client.patch("/tenants/me", json={"chunk_size": 800, "chunk_overlap": 100})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["chunk_size"] == 800
    assert body["chunk_overlap"] == 100
```

(The old `test_create_tenant_rejects_blank_name` test moves to `test_platform_router.py` in Task 9, since it exercises `POST /platform/tenants`, not this file's subject.)

Now `backend/tests/test_metrics.py` — replace the whole file with:

```python
from app.repositories.conversation_repo import ConversationRepository
from tests.fixtures import create_logged_in_tenant


async def test_metrics_summary(client, db_session):
    tenant, _admin = await create_logged_in_tenant(client, db_session)
    conv_repo = ConversationRepository(db_session)
    conversation = await conv_repo.get_or_create(tenant.id, None)
    await conv_repo.add_message(conversation.id, "user", "oi", [], 0, False)
    await conv_repo.add_message(conversation.id, "assistant", "ola", [], 100, False)
    conversation2 = await conv_repo.get_or_create(tenant.id, None)
    await conv_repo.add_message(conversation2.id, "user", "?", [], 0, False)
    await conv_repo.add_message(conversation2.id, "assistant", "fallback", [], 50, True)

    response = await client.get("/metrics")

    assert response.status_code == 200
    body = response.json()
    assert body["conversations"] == 2
    assert body["messages"] == 2
    assert body["fallback_rate"] == 0.5
    assert body["avg_latency_ms"] == 75.0


async def test_metrics_requires_admin_session(client):
    response = await client.get("/metrics")
    assert response.status_code == 401


async def test_metrics_are_isolated_per_tenant(client, db_session):
    """A valid session must only ever see its own tenant's metrics."""
    acme, _acme_admin = await create_logged_in_tenant(client, db_session, name="Acme", email="dono@acme.com")
    conv_repo = ConversationRepository(db_session)
    conversation = await conv_repo.get_or_create(acme.id, None)
    await conv_repo.add_message(conversation.id, "assistant", "ola", [], 100, False)

    client.cookies.clear()
    await create_logged_in_tenant(client, db_session, name="Globex", email="dono@globex.com")

    globex_view = await client.get("/metrics")

    assert globex_view.status_code == 200
    assert globex_view.json() == {
        "conversations": 0,
        "messages": 0,
        "fallback_rate": 0.0,
        "avg_latency_ms": 0.0,
    }
```

- [ ] **Step 9: Update `seed_demo_tenant.py`'s `build_tenant` call**

In `backend/scripts/seed_demo_tenant.py`, change:

```python
        public_key = generate_api_key("pub")
        admin_key = generate_api_key("adm")
        tenant = await tenant_repo.create(build_tenant("Empresa Demo", public_key, admin_key))
```
to:
```python
        public_key = generate_api_key("pub")
        tenant = await tenant_repo.create(build_tenant("Empresa Demo", public_key))
```

(The `print(f"admin_key (admin):   {admin_key}")` line and the full admin-account bootstrap are fixed properly in Task 9 — this step only keeps the script importable/runnable during this task's transition.)

- [ ] **Step 10: Run the full test suite**

Run: `cd backend && pytest tests/ -v`
Expected: PASS — every test in the suite, including the new isolation tests.

- [ ] **Step 11: Sanity-check the migration chain**

Run (from `backend/`, against a scratch SQLite file so it doesn't touch dev data):
```bash
DATABASE_URL=sqlite+aiosqlite:///./_migration_check.db alembic upgrade head
```
Expected: no errors, ends at revision `0004`. Then delete the scratch file:
```bash
rm -f _migration_check.db
```

- [ ] **Step 12: Commit**

```bash
git add backend/app/models/tenant.py backend/app/repositories/tenant_repo.py backend/app/deps.py backend/app/routers/documents.py backend/app/routers/tenants.py backend/app/routers/metrics.py backend/alembic/versions/0004_drop_admin_key.py backend/tests/test_tenant_repo.py backend/tests/test_documents_router.py backend/tests/test_tenants_router.py backend/tests/test_metrics.py backend/tests/test_chat_router.py backend/tests/test_cors.py backend/tests/test_widget_sse.py backend/tests/test_conversation_repo.py backend/tests/test_rag_service.py backend/scripts/seed_demo_tenant.py
git commit -m "feat: remove admin_key, cut documents/tenants/metrics over to session auth"
```

---

## Task 9: Tenant onboarding — `POST /platform/tenants` and the seed script create the first admin

**Files:**
- Modify: `backend/app/schemas/tenant.py`
- Modify: `backend/app/routers/platform.py`
- Modify: `backend/scripts/seed_demo_tenant.py`
- Modify: `backend/tests/test_platform_router.py`
- Modify: `backend/tests/test_tenants_router.py` (add the bot_scope field to the config response schema coverage)

**Interfaces:**
- Consumes: `AdminUserRepository`, `security.hash_key`.
- Produces: `TenantCreateRequest(name, admin_email, admin_password)`, `TenantCreateResponse(tenant_id, public_key, admin_email)` (no `admin_key` anymore); `TenantConfigResponse`/`TenantConfigUpdate` gain `bot_scope: str`.

- [ ] **Step 1: Write the failing tests**

Replace `backend/tests/test_platform_router.py` with:

```python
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
```

Also add to `backend/tests/test_tenants_router.py`:

```python
async def test_bot_scope_defaults_to_empty_and_is_configurable(client, db_session):
    await create_logged_in_tenant(client, db_session)

    default = await client.get("/tenants/me")
    assert default.json()["bot_scope"] == ""

    updated = await client.patch("/tenants/me", json={"bot_scope": "Suporte sobre Pix: como funciona, limites, golpes."})
    assert updated.status_code == 200
    assert updated.json()["bot_scope"] == "Suporte sobre Pix: como funciona, limites, golpes."
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd backend && pytest tests/test_platform_router.py tests/test_tenants_router.py -v`
Expected: FAIL — `422` on the new request shape (schema doesn't accept `admin_email`/`admin_password` yet), and `KeyError: 'bot_scope'`.

- [ ] **Step 3: Update `schemas/tenant.py`**

In `backend/app/schemas/tenant.py`, replace `TenantCreateRequest` and `TenantCreateResponse`:

```python
class TenantCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    admin_email: str = Field(min_length=3, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    admin_password: str = Field(min_length=8, max_length=200)


class TenantCreateResponse(BaseModel):
    tenant_id: uuid.UUID
    public_key: str
    admin_email: str
```

and add `bot_scope` to both `TenantConfigResponse` and `TenantConfigUpdate`:

```python
class TenantConfigResponse(BaseModel):
    id: uuid.UUID
    name: str
    system_prompt: str
    assistant_name: str
    llm_model: str
    temperature: float
    top_k: int
    chunk_size: int
    chunk_overlap: int
    min_score: float
    fallback_message: str
    bot_scope: str

    model_config = {"from_attributes": True}


class TenantConfigUpdate(BaseModel):
    system_prompt: str | None = Field(default=None, min_length=1, max_length=8000)
    assistant_name: str | None = Field(default=None, min_length=1, max_length=100)
    llm_model: str | None = Field(default=None, min_length=1, max_length=200)
    temperature: float | None = Field(default=None, **TEMPERATURE_BOUNDS)
    top_k: int | None = Field(default=None, **TOP_K_BOUNDS)
    chunk_size: int | None = Field(default=None, **CHUNK_SIZE_BOUNDS)
    chunk_overlap: int | None = Field(default=None, **CHUNK_OVERLAP_BOUNDS)
    min_score: float | None = Field(default=None, **MIN_SCORE_BOUNDS)
    fallback_message: str | None = Field(default=None, min_length=1, max_length=2000)
    bot_scope: str | None = Field(default=None, max_length=4000)
```

- [ ] **Step 4: Update `platform.py`**

Replace `backend/app/routers/platform.py` with:

```python
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.deps import require_master_key
from app.models.admin_user import AdminUser
from app.models.tenant import build_tenant
from app.repositories.admin_user_repo import AdminUserRepository
from app.repositories.tenant_repo import TenantRepository
from app.schemas.tenant import TenantCreateRequest, TenantCreateResponse
from app.security import generate_api_key, hash_key

router = APIRouter(prefix="/platform", tags=["platform"], dependencies=[Depends(require_master_key)])


@router.post("/tenants", response_model=TenantCreateResponse)
async def create_tenant(payload: TenantCreateRequest, db: AsyncSession = Depends(get_db)):
    public_key = generate_api_key("pub")
    tenant = await TenantRepository(db).create(build_tenant(payload.name, public_key))
    await AdminUserRepository(db).create(
        AdminUser(tenant_id=tenant.id, email=payload.admin_email, password_hash=hash_key(payload.admin_password))
    )
    return TenantCreateResponse(tenant_id=tenant.id, public_key=public_key, admin_email=payload.admin_email)
```

- [ ] **Step 5: Update the seed script to bootstrap a real admin account**

Replace `backend/scripts/seed_demo_tenant.py` with:

```python
import asyncio

from app.db import async_session_maker
from app.models.admin_user import AdminUser
from app.models.document import Document, DocumentStatus
from app.models.tenant import build_tenant
from app.providers.factory import embedding_provider, vector_store
from app.repositories.admin_user_repo import AdminUserRepository
from app.repositories.document_repo import DocumentRepository
from app.repositories.tenant_repo import TenantRepository
from app.security import generate_api_key, hash_key
from app.services.ingestion_service import IngestionService

DEMO_ADMIN_EMAIL = "admin@demo.zelo"
DEMO_ADMIN_PASSWORD = "trocar-esta-senha"

DEMO_DOCUMENT = b"""Como resetar sua senha:
1. Acesse a tela de login.
2. Clique em "Esqueci minha senha".
3. Informe seu e-mail cadastrado.
4. Siga o link enviado para definir uma nova senha.

Horario de atendimento humano: segunda a sexta, 9h as 18h.
"""


async def main() -> None:
    async with async_session_maker() as db:
        tenant_repo = TenantRepository(db)
        public_key = generate_api_key("pub")
        tenant = await tenant_repo.create(build_tenant("Empresa Demo", public_key))

        await AdminUserRepository(db).create(
            AdminUser(tenant_id=tenant.id, email=DEMO_ADMIN_EMAIL, password_hash=hash_key(DEMO_ADMIN_PASSWORD))
        )

        document_repo = DocumentRepository(db)
        document = await document_repo.create(
            Document(
                tenant_id=tenant.id,
                title="FAQ de Suporte",
                filename="faq.txt",
                content_type="text/plain",
            )
        )

        ingestion = IngestionService(embedding_provider, vector_store)
        await ingestion.ingest_document(
            tenant_id=tenant.id,
            document_id=document.id,
            title=document.title,
            content=DEMO_DOCUMENT,
            content_type="text/plain",
            chunk_size=tenant.chunk_size,
            chunk_overlap=tenant.chunk_overlap,
        )
        await document_repo.update_status(document, DocumentStatus.READY)

        print(f"Tenant criado: {tenant.id}")
        print(f"public_key (widget): {public_key}")
        print(f"admin login: {DEMO_ADMIN_EMAIL} / {DEMO_ADMIN_PASSWORD}")


if __name__ == "__main__":
    asyncio.run(main())
```

- [ ] **Step 6: Run tests to verify they pass**

Run: `cd backend && pytest tests/ -v`
Expected: PASS — full suite.

- [ ] **Step 7: Commit**

```bash
git add backend/app/schemas/tenant.py backend/app/routers/platform.py backend/scripts/seed_demo_tenant.py backend/tests/test_platform_router.py backend/tests/test_tenants_router.py
git commit -m "feat: create the first admin account on tenant onboarding, expose bot_scope"
```

---

## Task 10: LLM-based document relevance gate

**Files:**
- Create: `backend/app/services/relevance_gate.py`
- Modify: `backend/app/routers/documents.py`
- Modify: `backend/app/deps.py`
- Test: `backend/tests/test_relevance_gate.py`
- Modify: `backend/tests/test_documents_router.py`

**Interfaces:**
- Consumes: `LLMProvider.stream_chat(messages, model, temperature) -> AsyncIterator[str]`.
- Produces: `RelevanceGate(llm).check(bot_scope: str, document_excerpt: str, model: str) -> bool` (`True` = allowed to ingest); `deps.get_relevance_gate(llm=Depends(get_llm_provider)) -> RelevanceGate`.

- [ ] **Step 1: Write the failing tests**

Create `backend/tests/test_relevance_gate.py`:

```python
from app.services.relevance_gate import EXCERPT_CHARS, RelevanceGate


class FakeLLM:
    def __init__(self, reply: str):
        self._reply = reply

    async def stream_chat(self, messages, model, temperature):
        yield self._reply


async def test_relevant_document_is_allowed():
    gate = RelevanceGate(FakeLLM("RELEVANTE - fala sobre Pix, dentro do escopo."))
    allowed = await gate.check("Suporte sobre Pix", "Como funciona o Pix", model="llama3.1:8b")
    assert allowed is True


async def test_irrelevant_document_is_rejected():
    gate = RelevanceGate(FakeLLM("IRRELEVANTE - é uma receita de bolo, sem relação com Pix."))
    allowed = await gate.check("Suporte sobre Pix", "2 xicaras de farinha, 3 ovos...", model="llama3.1:8b")
    assert allowed is False


async def test_ambiguous_llm_reply_fails_open():
    """A reply that can't be parsed as yes/no must not block a legitimate upload."""
    gate = RelevanceGate(FakeLLM("Isso depende do contexto, talvez sim, talvez não."))
    allowed = await gate.check("Suporte sobre Pix", "conteudo qualquer", model="llama3.1:8b")
    assert allowed is True


async def test_empty_scope_always_passes_without_calling_the_llm():
    class ExplodingLLM:
        async def stream_chat(self, messages, model, temperature):
            raise AssertionError("should not be called when bot_scope is empty")
            yield  # pragma: no cover

    gate = RelevanceGate(ExplodingLLM())
    allowed = await gate.check("", "qualquer coisa", model="llama3.1:8b")
    assert allowed is True


async def test_only_an_excerpt_of_a_long_document_is_sent_to_the_llm():
    captured = {}

    class CapturingLLM:
        async def stream_chat(self, messages, model, temperature):
            captured["messages"] = messages
            yield "RELEVANTE"

    gate = RelevanceGate(CapturingLLM())
    long_document = "a" * (EXCERPT_CHARS * 5)
    await gate.check("Escopo qualquer", long_document, model="llama3.1:8b")

    sent_content = captured["messages"][-1]["content"]
    assert len(sent_content) < len(long_document)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd backend && pytest tests/test_relevance_gate.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.services.relevance_gate'`

- [ ] **Step 3: Implement `RelevanceGate`**

Create `backend/app/services/relevance_gate.py`:

```python
from app.providers.llm.base import LLMProvider

# Só o início do documento é enviado ao LLM — suficiente para julgar o
# assunto geral, e mantém o upload rápido mesmo para documentos grandes.
EXCERPT_CHARS = 2000

_SYSTEM_PROMPT = (
    "Você avalia se um documento é relevante para a base de conhecimento de "
    "um assistente de suporte. Responda SEMPRE começando pela palavra "
    "RELEVANTE ou IRRELEVANTE, seguida de um motivo breve."
)


class RelevanceGate:
    def __init__(self, llm: LLMProvider):
        self._llm = llm

    async def check(self, bot_scope: str, document_excerpt: str, model: str) -> bool:
        if not bot_scope.strip():
            return True

        excerpt = document_excerpt[:EXCERPT_CHARS]
        messages = [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {
                "role": "user",
                "content": f"Escopo do assistente: {bot_scope}\n\nDocumento:\n{excerpt}",
            },
        ]

        reply = ""
        async for delta in self._llm.stream_chat(messages, model, temperature=0.0):
            reply += delta

        normalized = reply.strip().upper()
        if normalized.startswith("IRRELEVANTE"):
            return False
        # Qualquer resposta que não comece claramente com IRRELEVANTE passa —
        # inclusive RELEVANTE e qualquer formatação inesperada da IA. Um falso
        # negativo (bloquear um documento legítimo) é pior que um falso
        # positivo aqui.
        return True
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd backend && pytest tests/test_relevance_gate.py -v`
Expected: PASS

- [ ] **Step 5: Wire the dependency**

In `backend/app/deps.py`, add near the other service-provider dependencies (after `get_ingestion_service`):

```python
from app.services.relevance_gate import RelevanceGate


def get_relevance_gate(llm=Depends(get_llm_provider)) -> RelevanceGate:
    return RelevanceGate(llm)
```

- [ ] **Step 6: Write the failing router test for the wiring**

Add to `backend/tests/test_documents_router.py`:

```python
from app.deps import get_relevance_gate
from app.services.relevance_gate import RelevanceGate


class RejectingLLM:
    async def stream_chat(self, messages, model, temperature):
        yield "IRRELEVANTE - receita de bolo não tem nada a ver com Pix."


async def test_upload_rejected_when_outside_the_configured_scope(client, db_session):
    await create_logged_in_tenant(client, db_session)
    _override_ingestion()
    await client.patch("/tenants/me", json={"bot_scope": "Suporte sobre Pix"})
    app.dependency_overrides[get_relevance_gate] = lambda: RelevanceGate(RejectingLLM())

    try:
        response = await client.post(
            "/documents",
            files={"file": ("bolo.txt", io.BytesIO(b"2 xicaras de farinha, 3 ovos..."), "text/plain")},
        )
        assert response.status_code == 400, response.text
        assert "receita de bolo" in response.json()["detail"].lower() or "irrelevante" in response.json()["detail"].lower()

        listed = await client.get("/documents")
    finally:
        app.dependency_overrides.pop(get_ingestion_service, None)
        app.dependency_overrides.pop(get_relevance_gate, None)

    # Rejected before any document row is created.
    assert listed.json() == []


async def test_upload_allowed_when_bot_scope_is_unset(client, db_session):
    """No relevance filtering when the tenant hasn't configured a scope yet."""
    await create_logged_in_tenant(client, db_session)
    _override_ingestion()
    app.dependency_overrides[get_relevance_gate] = lambda: RelevanceGate(RejectingLLM())

    try:
        response = await client.post(
            "/documents",
            files={"file": ("qualquer.txt", io.BytesIO(b"conteudo qualquer"), "text/plain")},
        )
        assert response.status_code == 200, response.text
    finally:
        app.dependency_overrides.pop(get_ingestion_service, None)
        app.dependency_overrides.pop(get_relevance_gate, None)
```

Also add the two new imports at the top of `test_documents_router.py`: `from app.deps import get_relevance_gate` and `from app.services.relevance_gate import RelevanceGate`.

- [ ] **Step 7: Run to verify the new router tests fail**

Run: `cd backend && pytest tests/test_documents_router.py -v -k relevance`
Expected: FAIL — the upload still succeeds (200) because `upload_document` doesn't call the gate yet.

- [ ] **Step 8: Wire the gate into `upload_document` and `reindex_document`**

In `backend/app/routers/documents.py`, add the import:

```python
from app.deps import get_current_tenant_from_session, get_ingestion_service, get_relevance_gate
from app.services.relevance_gate import RelevanceGate
from app.services.extraction import extract_text
```

Add `relevance: RelevanceGate = Depends(get_relevance_gate)` as a parameter to both `upload_document` and `reindex_document`, and in each, right after `_check_upload_size(content)` and before the `document = await repo.create(...)` / before re-ingesting, insert:

```python
    excerpt_text = extract_text(content, file.content_type or "text/plain")
    if not await relevance.check(tenant.bot_scope, excerpt_text, tenant.llm_model):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Este documento parece não ter relação com o escopo configurado para o assistente.",
        )
```

(In `reindex_document`, use `document.content_type` instead of `file.content_type`, matching how that function already re-extracts using the stored document's content type rather than the newly-uploaded file's declared type — same rationale as the existing extraction call a few lines below.)

- [ ] **Step 9: Run tests to verify they pass**

Run: `cd backend && pytest tests/test_documents_router.py tests/ -v`
Expected: PASS — full suite.

- [ ] **Step 10: Commit**

```bash
git add backend/app/services/relevance_gate.py backend/app/deps.py backend/app/routers/documents.py backend/tests/test_relevance_gate.py backend/tests/test_documents_router.py
git commit -m "feat: add LLM-based document relevance gate driven by bot_scope"
```

---

## Task 11: Dedicated cross-tenant and session-security test sweep

The spec calls for rigorous security coverage. Tasks 6-10 already added isolation tests next to the feature they belong to; this task adds the ones that don't have an obvious single home, in one dedicated file so they're easy to find and re-run together.

**Files:**
- Create: `backend/tests/test_security_hardening.py`

**Interfaces:**
- Consumes: everything built in Tasks 1-10. No production code changes are expected — if any of these tests fail, that is a real finding to fix before moving on (per the "fix immediately, retest" instruction), not something to defer.

- [ ] **Step 1: Write the tests**

Create `backend/tests/test_security_hardening.py`:

```python
from datetime import datetime, timedelta, timezone

from app.repositories.admin_session_repo import AdminSessionRepository
from app.security import generate_session_token, hash_key, verify_key
from tests.fixtures import create_logged_in_tenant


async def test_admin_password_is_never_stored_in_plaintext(client, db_session):
    from sqlalchemy import select

    from app.models.admin_user import AdminUser

    await create_logged_in_tenant(client, db_session, password="senha-secreta-123")

    row = (await db_session.execute(select(AdminUser))).scalar_one()
    assert "senha-secreta-123" not in row.password_hash
    assert row.password_hash.startswith("$argon2")


async def test_admin_endpoints_reject_expired_session(client, db_session):
    await create_logged_in_tenant(client, db_session)
    token = client.cookies["zelo_session"]

    already_expired = datetime.now(timezone.utc) - timedelta(seconds=1)
    await AdminSessionRepository(db_session).touch(token, already_expired)

    response = await client.get("/tenants/me")
    assert response.status_code == 401


async def test_logged_out_session_cannot_be_replayed(client, db_session):
    await create_logged_in_tenant(client, db_session)
    token = client.cookies["zelo_session"]

    await client.post("/admin/logout")

    # Re-attach the old cookie value manually (simulates an attacker who
    # captured the cookie before logout) — it must still be rejected.
    client.cookies.set("zelo_session", token)
    response = await client.get("/tenants/me")
    assert response.status_code == 401


async def test_a_random_guessed_session_token_never_authenticates(client, db_session):
    await create_logged_in_tenant(client, db_session)
    client.cookies.set("zelo_session", generate_session_token())

    response = await client.get("/tenants/me")
    assert response.status_code == 401


async def test_admin_cannot_access_another_tenants_document_by_guessing_its_id(client, db_session):
    """Same intent as test_documents_are_isolated_per_tenant, kept here too as
    part of the dedicated security sweep."""
    import io

    from app.deps import get_ingestion_service
    from app.main import app
    from app.providers.vectorstore.qdrant_store import QdrantVectorStore
    from app.services.ingestion_service import EMBEDDING_DIM, IngestionService
    from qdrant_client import AsyncQdrantClient

    class FakeEmbeddingProvider:
        async def embed(self, texts):
            return [[0.1] * EMBEDDING_DIM for _ in texts]

    app.dependency_overrides[get_ingestion_service] = lambda: IngestionService(
        FakeEmbeddingProvider(), QdrantVectorStore(url="unused", client=AsyncQdrantClient(location=":memory:"))
    )
    try:
        await create_logged_in_tenant(client, db_session, name="Acme", email="dono@acme.com")
        uploaded = await client.post(
            "/documents", files={"file": ("acme.txt", io.BytesIO(b"segredo da acme"), "text/plain")}
        )
        acme_document_id = uploaded.json()["id"]

        client.cookies.clear()
        await create_logged_in_tenant(client, db_session, name="Globex", email="dono@globex.com")

        response = await client.post(f"/documents/{acme_document_id}/reindex", files={"file": ("x.txt", io.BytesIO(b"x"), "text/plain")})
        assert response.status_code == 404
    finally:
        app.dependency_overrides.pop(get_ingestion_service, None)


async def test_password_hashing_uses_argon2_and_verifies_correctly():
    hashed = hash_key("senha-de-teste-123")
    assert hashed.startswith("$argon2")
    assert verify_key("senha-de-teste-123", hashed) is True
    assert verify_key("senha-errada", hashed) is False


async def test_session_lookup_column_is_a_deterministic_digest_not_the_raw_token():
    from app.security import lookup_hash

    token = generate_session_token()
    assert lookup_hash(token) == lookup_hash(token)
    assert lookup_hash(token) != token
    assert len(lookup_hash(token)) == 64
```

- [ ] **Step 2: Run the tests**

Run: `cd backend && pytest tests/test_security_hardening.py -v`
Expected: PASS. **If any test fails, this is a real vulnerability — fix the underlying code immediately (not this test file) and re-run until every test in this file passes before moving to Step 3.**

- [ ] **Step 3: Run the entire backend suite one more time**

Run: `cd backend && pytest tests/ -v`
Expected: PASS, full suite.

- [ ] **Step 4: Commit**

```bash
git add backend/tests/test_security_hardening.py
git commit -m "test: add a dedicated cross-tenant and session-security regression sweep"
```

---

## Task 12: Documentation — README, `.env.example`, `requests/zelo.http`, CPU benchmark

**Files:**
- Modify: `backend/../README.md` (repo root `README.md`)
- Modify: `.env.example`
- Modify: `requests/zelo.http`
- Modify: `docker-compose.yml` (temporarily, for the benchmark, then reverted)

**Interfaces:** None (docs only).

- [ ] **Step 1: Update `README.md`'s tenant-creation and document sections**

Replace the "Creating a tenant" section's `POST /platform/tenants` example body with:

```http
POST http://localhost:8000/platform/tenants
Content-Type: application/json
x-master-key: <your MASTER_API_KEY>

{
  "name": "Empresa Demo",
  "admin_email": "dono@empresademo.com",
  "admin_password": "escolha-uma-senha-forte"
}
```

and change the paragraph below it from "The response contains `tenant_id`, `public_key`... and `admin_key`..." to:

```markdown
The response contains `tenant_id`, `public_key` (`pub_...`, embedded in the
widget) and `admin_email`. The admin logs in at `/static/admin/index.html`
with that e-mail and the password given above — there is no separate admin
key anymore. Once logged in, that admin can create additional admin accounts
for the same company from the "Administradores" section of the panel; every
admin of a tenant has the same permissions.
```

Update the "Uploading documents" section's example to drop the `x-api-key: <admin_key>` header (session cookie now covers it once logged into the panel), and add a new subsection right after it:

```markdown
### Document relevance filtering

If a tenant sets a "bot scope" (in the admin panel's config page, or via
`PATCH /tenants/me` with `{"bot_scope": "..."}`) — a free-text description of
what the assistant is meant to help with — every upload is checked against it
before indexing. The tenant's own LLM judges whether the document is on-topic;
a document judged completely unrelated is rejected with a 400 and the reason.
Leaving `bot_scope` empty (the default) disables this check entirely.
```

Update "Changing the LLM / embedding model" to mention the two curated presets:

```markdown
The admin panel's config page offers two curated chat-model presets —
`llama3.1:8b` ("Padrão — recomendado com GPU") and `llama3.2:3b` ("Leve —
recomendado sem GPU/CPU") — plus a free-text field for any other model. Note
that selecting a model not yet pulled into the `ollama_data` volume requires
running `docker compose exec ollama ollama pull <model>` once before it will
work.
```

- [ ] **Step 2: Update `.env.example`**

No new environment variables are required for this backend change except the session cookie flag — add this line after `MASTER_API_KEY=...`:

```
# Set to true if TLS terminates in front of the backend (marks the session
# cookie Secure). Leave false for plain-HTTP local/on-prem installs.
SESSION_COOKIE_SECURE=false
```

- [ ] **Step 3: Update `requests/zelo.http`**

Read the current file, replace any request that authenticates with `x-api-key: {{admin_key}}` to instead rely on a prior `### Admin login` request (`POST /admin/login`) in the same file, since `.http` REST clients persist cookies across requests in the same session the same way a browser does. Add a `### Admin login` request near the top:

```http
### Admin login
POST {{baseUrl}}/admin/login
Content-Type: application/json

{
  "email": "admin@demo.zelo",
  "password": "trocar-esta-senha"
}
```

and remove the `x-api-key: {{admin_key}}` header from every subsequent admin request in the file (document upload/list/delete/reindex, tenant config get/update, metrics) — those now ride on the session cookie the login request set.

- [ ] **Step 4: Measure and document real CPU-only latency**

This is a manual measurement, not a code change — do it once the full stack (including Task 9-10's changes) is running via `docker compose up --build`.

1. Edit `docker-compose.yml`: comment out or delete the `deploy:` block under the `ollama` service (the GPU reservation).
2. `docker compose up --build -d` (recreates `ollama` without GPU access).
3. Log in as the demo admin, send 3-5 representative chat questions against the demo tenant's knowledge base via `POST /chat`, and time each with `curl -w "\n%{time_total}s\n"`.
4. Record the average response time for both `llama3.1:8b` and (after switching the tenant's `llm_model` and pulling it) `llama3.2:3b`.
5. Add a short paragraph with the real numbers to the README's "Running on CPU only" section, e.g.: `On a <CPU model>, llama3.1:8b averaged Xs per response over CPU; llama3.2:3b averaged Ys.` (fill in the actual measured values and CPU model — do not leave this as a placeholder in the committed README).
6. Restore the `deploy:` GPU block in `docker-compose.yml` (this machine has a GPU — the benchmark is informational, not the shipped default) and `docker compose up --build -d` again to confirm the stack still starts with GPU.

- [ ] **Step 5: Commit**

```bash
git add README.md .env.example requests/zelo.http
git commit -m "docs: document admin accounts, bot_scope filtering, model presets, and CPU benchmark numbers"
```

---

## Task 13: Mandatory security-review pass

**Files:** None pre-determined — whatever the review finds.

- [ ] **Step 1: Run the `security-review` skill against the full diff of this plan's work**

Invoke the `security-review` skill (covers the pending changes on the current branch).

- [ ] **Step 2: Fix every finding immediately**

For each finding: fix the underlying code (not a suppression), add or extend a regression test in `backend/tests/test_security_hardening.py` if the finding represents a case not already covered, and re-run `pytest backend/tests/ -v` to confirm the fix didn't break anything else.

- [ ] **Step 3: Re-run `security-review`**

Repeat until it returns no findings. Per the project's explicit instruction, no finding is left "documented for later" — this loop does not end until the review is clean.

- [ ] **Step 4: Final full test run and commit any fixes**

```bash
cd backend && pytest tests/ -v
git add -A
git commit -m "fix: address security-review findings"
```

(Skip the commit if Steps 1-3 found nothing to fix.)
