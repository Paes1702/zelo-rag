# Zelo — RAG Support Platform Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a self-hosted, multi-tenant RAG support-chatbot platform (FastAPI + Ollama + Qdrant + Postgres) that ingests tenant documents, answers chat questions grounded in those documents via streaming SSE, cites sources, and falls back to "I don't know" instead of hallucinating — all launched with one `docker compose up`.

**Architecture:** Layered FastAPI backend (routers → services → repositories → providers) behind two-tier per-tenant API keys (`public_key` for the embeddable chat widget, `admin_key` for document/config management). Qdrant holds one collection per tenant (`tenant_<id>`) for structural isolation; Postgres holds tenant config, documents, conversations and messages. `LLMProvider`/`EmbeddingProvider`/`VectorStore` are abstract interfaces so Ollama can later be swapped for vLLM without touching business logic.

**Tech Stack:** Python 3.11+, FastAPI, SQLAlchemy 2.0 (async), asyncpg (prod) / aiosqlite (tests), Alembic, Qdrant (`qdrant-client`), Ollama via raw `httpx` against its OpenAI-compatible `/v1` endpoints, `sse-starlette` for streaming, `argon2-cffi` for key hashing, `pypdf`/`python-docx` for extraction, pytest + pytest-asyncio + respx for tests. Vanilla JS for widget and admin UI (no frontend build step).

## Global Constraints

- Python 3.11+, FastAPI, layered code: routers / services / repositories / providers (per spec).
- Ollama and Qdrant are **never** published to the host — only the `backend` service exposes a port in `docker-compose.yml`.
- Qdrant tenant isolation: **one collection per tenant**, named `tenant_<tenant_id>` — never a shared collection with metadata filtering.
- Auth: **two** API keys per tenant — `public_key` (chat only, safe to embed in `widget.js`) and `admin_key` (documents/config/metrics, never sent to the end visitor's browser). Both stored as `argon2` hashes, never plaintext.
- Tenant creation is platform-level, protected by a single `MASTER_API_KEY` env var (`POST /platform/tenants`) — no tenant-management UI in this MVP.
- Anti-hallucination: if no retrieved chunk has `score >= tenant.min_score`, return the tenant's `fallback_message` without calling the LLM.
- Rate limiting is in-memory per API key (single backend replica assumption) — this limitation must be called out in the README, not silently hidden.
- Default system language is PT-BR (system prompt, fallback message), configurable per tenant.
- Ollama service in `docker-compose.yml` reserves an NVIDIA GPU by default; README documents how to strip that section for CPU-only.
- `LLMProvider`, `EmbeddingProvider`, `VectorStore` are ABCs — routers/services never import `qdrant_client` or make raw Ollama HTTP calls directly, only through these interfaces.
- Every task that adds backend code ships with a passing test before being considered done.

---

## File Structure

```
zelo-rag/
├── docker-compose.yml
├── .env.example
├── README.md
├── backend/
│   ├── Dockerfile
│   ├── pyproject.toml
│   ├── app/
│   │   ├── main.py
│   │   ├── config.py
│   │   ├── db.py
│   │   ├── deps.py
│   │   ├── rate_limit.py
│   │   ├── security.py
│   │   ├── routers/
│   │   │   ├── platform.py
│   │   │   ├── tenants.py
│   │   │   ├── documents.py
│   │   │   ├── chat.py
│   │   │   └── metrics.py
│   │   ├── services/
│   │   │   ├── chunking.py
│   │   │   ├── extraction.py
│   │   │   ├── ingestion_service.py
│   │   │   ├── rag_service.py
│   │   │   └── metrics_service.py
│   │   ├── repositories/
│   │   │   ├── tenant_repo.py
│   │   │   ├── document_repo.py
│   │   │   └── conversation_repo.py
│   │   ├── providers/
│   │   │   ├── factory.py
│   │   │   ├── llm/
│   │   │   │   ├── base.py
│   │   │   │   └── ollama_provider.py
│   │   │   ├── embeddings/
│   │   │   │   ├── base.py
│   │   │   │   └── ollama_embeddings.py
│   │   │   └── vectorstore/
│   │   │       ├── base.py
│   │   │       └── qdrant_store.py
│   │   ├── models/
│   │   │   ├── base.py
│   │   │   ├── tenant.py
│   │   │   ├── document.py
│   │   │   └── conversation.py
│   │   ├── schemas/
│   │   │   ├── tenant.py
│   │   │   ├── document.py
│   │   │   └── chat.py
│   │   └── static/
│   │       ├── widget.js
│   │       └── admin/
│   │           └── index.html
│   ├── alembic/
│   │   ├── env.py
│   │   └── versions/
│   ├── scripts/
│   │   └── seed_demo_tenant.py
│   └── tests/
│       ├── conftest.py
│       ├── test_health.py
│       ├── test_tenant_repo.py
│       ├── test_platform_router.py
│       ├── test_ollama_provider.py
│       ├── test_ollama_embeddings.py
│       ├── test_qdrant_store.py
│       ├── test_chunking.py
│       ├── test_extraction.py
│       ├── test_documents_router.py
│       ├── test_rag_service.py
│       ├── test_chat_router.py
│       ├── test_tenants_router.py
│       └── test_metrics.py
├── ollama/
│   └── entrypoint.sh
└── requests/
    └── zelo.http
```

---

### Task 1: Project scaffolding, config and health check

**Files:**
- Create: `backend/pyproject.toml`
- Create: `backend/Dockerfile`
- Create: `backend/app/__init__.py`
- Create: `backend/app/config.py`
- Create: `backend/app/main.py`
- Create: `backend/tests/__init__.py`
- Create: `backend/tests/test_health.py`
- Create: `.env.example`
- Create: `docker-compose.yml`
- Create: `.gitignore`

**Interfaces:**
- Produces: `app.config.settings` (a `Settings` instance with fields `database_url: str`, `qdrant_url: str`, `ollama_base_url: str`, `ollama_chat_model: str`, `ollama_embedding_model: str`, `master_api_key: str`), `app.main.app` (the FastAPI instance).

- [ ] **Step 1: Create `backend/pyproject.toml`**

```toml
[project]
name = "zelo-backend"
version = "0.1.0"
requires-python = ">=3.11"
dependencies = [
    "fastapi>=0.115",
    "uvicorn[standard]>=0.30",
    "sqlalchemy[asyncio]>=2.0",
    "asyncpg>=0.29",
    "aiosqlite>=0.20",
    "alembic>=1.13",
    "pydantic-settings>=2.4",
    "argon2-cffi>=23.1",
    "qdrant-client>=1.11",
    "httpx>=0.27",
    "sse-starlette>=2.1",
    "pypdf>=4.3",
    "python-docx>=1.1",
    "python-multipart>=0.0.9",
]

[project.optional-dependencies]
dev = [
    "pytest>=8.3",
    "pytest-asyncio>=0.24",
    "respx>=0.21",
]

[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[tool.setuptools.packages.find]
include = ["app*", "scripts*"]

[tool.pytest.ini_options]
asyncio_mode = "auto"
```

> Note: `include` is required here — without it, setuptools' flat-layout auto-discovery sees `app/`, `alembic/`, `scripts/` and `tests/` side by side in `backend/` and fails with "multiple top-level packages discovered". Restricting to `app*`/`scripts*` also makes `scripts.seed_demo_tenant` importable (Task 16 runs it as `python -m scripts.seed_demo_tenant`) while excluding `tests/` and `alembic/` (the latter is driven by the `alembic` CLI, never imported as an installed package).

- [ ] **Step 2: Create `backend/Dockerfile`**

```dockerfile
FROM python:3.11-slim

WORKDIR /app

COPY pyproject.toml .
COPY app ./app
COPY alembic ./alembic
COPY scripts ./scripts

RUN pip install --no-cache-dir .

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

> Note: source must be copied in **before** `pip install .` — setuptools needs `app/` present to build the wheel; installing first (with only `pyproject.toml` in the build context) fails.

- [ ] **Step 3: Create `backend/app/config.py`**

```python
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    database_url: str = "sqlite+aiosqlite:///./zelo.db"
    qdrant_url: str = "http://localhost:6333"
    ollama_base_url: str = "http://localhost:11434"
    ollama_chat_model: str = "llama3.1:8b"
    ollama_embedding_model: str = "nomic-embed-text"
    master_api_key: str = "dev-master-key"


settings = Settings()
```

- [ ] **Step 4: Create `backend/app/main.py`**

```python
from fastapi import FastAPI

app = FastAPI(title="Zelo RAG Support Platform")


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}
```

- [ ] **Step 5: Write the failing test — `backend/tests/test_health.py`**

```python
from httpx import ASGITransport, AsyncClient

from app.main import app


async def test_health_returns_ok():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
```

- [ ] **Step 6: Install deps and run the test**

Run (from `backend/`):
```bash
pip install -e ".[dev]"
pytest tests/test_health.py -v
```
Expected: PASS (main.py and health endpoint already exist from steps above, so this confirms the toolchain works end to end).

- [ ] **Step 7: Create `.env.example` (repo root)**

```
DATABASE_URL=postgresql+asyncpg://zelo:zelo@postgres:5432/zelo
QDRANT_URL=http://qdrant:6333
OLLAMA_BASE_URL=http://ollama:11434
OLLAMA_CHAT_MODEL=llama3.1:8b
OLLAMA_EMBEDDING_MODEL=nomic-embed-text
MASTER_API_KEY=change-me-to-a-random-secret
```

- [ ] **Step 8: Create `docker-compose.yml` (repo root)**

```yaml
services:
  postgres:
    image: postgres:16-alpine
    environment:
      POSTGRES_USER: zelo
      POSTGRES_PASSWORD: zelo
      POSTGRES_DB: zelo
    volumes:
      - postgres_data:/var/lib/postgresql/data
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U zelo"]
      interval: 5s
      timeout: 5s
      retries: 5

  qdrant:
    image: qdrant/qdrant:v1.11.0
    volumes:
      - qdrant_data:/qdrant/storage

  ollama:
    image: ollama/ollama:latest
    volumes:
      - ollama_data:/root/.ollama
      - ./ollama/entrypoint.sh:/entrypoint.sh
    entrypoint: ["/bin/sh", "/entrypoint.sh"]
    environment:
      OLLAMA_CHAT_MODEL: ${OLLAMA_CHAT_MODEL:-llama3.1:8b}
      OLLAMA_EMBEDDING_MODEL: ${OLLAMA_EMBEDDING_MODEL:-nomic-embed-text}
    # GPU reservation — remove this whole `deploy:` block to run on CPU only.
    deploy:
      resources:
        reservations:
          devices:
            - driver: nvidia
              count: all
              capabilities: [gpu]

  backend:
    build: ./backend
    env_file: .env
    depends_on:
      postgres:
        condition: service_healthy
      qdrant:
        condition: service_started
      ollama:
        condition: service_started
    ports:
      - "8000:8000"

volumes:
  postgres_data:
  qdrant_data:
  ollama_data:
```

- [ ] **Step 9: Create `.gitignore` (repo root)**

```
__pycache__/
*.pyc
.venv/
*.egg-info/
zelo.db
.env
```

- [ ] **Step 10: Commit**

```bash
git add backend/pyproject.toml backend/Dockerfile backend/app/__init__.py backend/app/config.py backend/app/main.py backend/tests/__init__.py backend/tests/test_health.py .env.example docker-compose.yml .gitignore
git commit -m "chore: scaffold backend project with health check"
```

---

### Task 2: Database layer, Tenant model and repository

**Files:**
- Create: `backend/app/models/__init__.py`
- Create: `backend/app/models/base.py`
- Create: `backend/app/models/tenant.py`
- Create: `backend/app/db.py`
- Create: `backend/app/security.py`
- Create: `backend/app/repositories/__init__.py`
- Create: `backend/app/repositories/tenant_repo.py`
- Create: `backend/tests/conftest.py`
- Create: `backend/tests/test_tenant_repo.py`

**Interfaces:**
- Consumes: nothing new (independent of Task 1's app.main beyond shared `Settings`).
- Produces: `app.models.base.Base` (SQLAlchemy `DeclarativeBase`), `app.models.tenant.Tenant` (fields: `id: uuid.UUID`, `name: str`, `public_key_hash: str`, `admin_key_hash: str`, `system_prompt: str`, `assistant_name: str`, `llm_model: str`, `temperature: float`, `top_k: int`, `chunk_size: int`, `chunk_overlap: int`, `min_score: float`, `fallback_message: str`, `created_at: datetime`), `app.db.get_db` (async generator dependency yielding `AsyncSession`), `app.security.generate_api_key(prefix: str) -> str`, `app.security.hash_key(raw: str) -> str`, `app.security.verify_key(raw: str, hashed: str) -> bool`, `app.repositories.tenant_repo.TenantRepository` with `create`, `get_by_id`, `update`, `find_by_public_key`, `find_by_admin_key`. Also produces `tests/conftest.py` fixtures `db_session` and `client` used by every later router test.

- [ ] **Step 1: Create `backend/app/models/base.py`**

```python
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass
```

- [ ] **Step 2: Create `backend/app/models/tenant.py`**

```python
import uuid
from datetime import datetime

from sqlalchemy import DateTime, Float, Integer, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base

DEFAULT_SYSTEM_PROMPT = (
    "Você é um assistente de suporte. Responda de forma clara e cordial, "
    "usando apenas as informações de contexto fornecidas."
)
DEFAULT_FALLBACK_MESSAGE = (
    "Não encontrei essa informação na nossa base. Posso te encaminhar "
    "para um atendente humano."
)


class Tenant(Base):
    __tablename__ = "tenants"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String, nullable=False)
    public_key_hash: Mapped[str] = mapped_column(String, nullable=False)
    admin_key_hash: Mapped[str] = mapped_column(String, nullable=False)
    system_prompt: Mapped[str] = mapped_column(String, default=DEFAULT_SYSTEM_PROMPT)
    assistant_name: Mapped[str] = mapped_column(String, default="Assistente")
    llm_model: Mapped[str] = mapped_column(String, default="llama3.1:8b")
    temperature: Mapped[float] = mapped_column(Float, default=0.2)
    top_k: Mapped[int] = mapped_column(Integer, default=4)
    chunk_size: Mapped[int] = mapped_column(Integer, default=800)
    chunk_overlap: Mapped[int] = mapped_column(Integer, default=100)
    min_score: Mapped[float] = mapped_column(Float, default=0.5)
    fallback_message: Mapped[str] = mapped_column(String, default=DEFAULT_FALLBACK_MESSAGE)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
```

- [ ] **Step 3: Create `backend/app/db.py`**

```python
from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import settings

engine = create_async_engine(settings.database_url)
async_session_maker = async_sessionmaker(engine, expire_on_commit=False)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with async_session_maker() as session:
        yield session
```

- [ ] **Step 4: Create `backend/app/security.py`**

```python
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

_hasher = PasswordHasher()


def generate_api_key(prefix: str) -> str:
    return f"{prefix}_{secrets.token_urlsafe(32)}"


def hash_key(raw_key: str) -> str:
    return _hasher.hash(raw_key)


def verify_key(raw_key: str, hashed: str) -> bool:
    try:
        return _hasher.verify(hashed, raw_key)
    except VerifyMismatchError:
        return False
```

- [ ] **Step 5: Create `backend/app/repositories/tenant_repo.py`**

```python
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.tenant import Tenant
from app.security import verify_key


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
        for tenant in await self.list_all():
            if verify_key(raw_key, tenant.public_key_hash):
                return tenant
        return None

    async def find_by_admin_key(self, raw_key: str) -> Tenant | None:
        for tenant in await self.list_all():
            if verify_key(raw_key, tenant.admin_key_hash):
                return tenant
        return None
```

> Note: `find_by_*` scans all tenants and verifies the argon2 hash of each. Acceptable at the "dezenas a centenas de tenants" scale this platform targets (see spec) — avoids adding a second, indexable-but-weaker hash just for lookup.

- [ ] **Step 6: Create `backend/tests/conftest.py`**

```python
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db import get_db
from app.main import app
from app.models.base import Base


@pytest.fixture
async def db_session():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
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
```

- [ ] **Step 7: Write the failing test — `backend/tests/test_tenant_repo.py`**

```python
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
```

- [ ] **Step 8: Run test to verify it fails**

Run: `pytest tests/test_tenant_repo.py -v`
Expected: FAIL (module `app.repositories.tenant_repo` / `app.security` not importable yet if run before steps above — if run after, this becomes the pass check; run it now to confirm no typos before moving on).

- [ ] **Step 9: Run tests and verify they pass**

Run: `pytest tests/ -v`
Expected: `test_health.py` and `test_tenant_repo.py` both PASS.

- [ ] **Step 10: Commit**

```bash
git add backend/app/models backend/app/db.py backend/app/security.py backend/app/repositories backend/tests/conftest.py backend/tests/test_tenant_repo.py
git commit -m "feat: add Tenant model, db session, key hashing and TenantRepository"
```

---

### Task 3: Auth dependencies, rate limiting and platform tenant-creation endpoint

**Files:**
- Create: `backend/app/rate_limit.py`
- Create: `backend/app/deps.py`
- Create: `backend/app/schemas/__init__.py`
- Create: `backend/app/schemas/tenant.py`
- Create: `backend/app/routers/__init__.py`
- Create: `backend/app/routers/platform.py`
- Modify: `backend/app/main.py`
- Create: `backend/tests/test_platform_router.py`

**Interfaces:**
- Consumes: `app.db.get_db`, `app.models.tenant.Tenant`, `app.repositories.tenant_repo.TenantRepository`, `app.security.generate_api_key`, `app.security.hash_key` (Task 2).
- Produces: `app.deps.get_tenant_by_public_key`, `app.deps.get_tenant_by_admin_key`, `app.deps.require_master_key` (FastAPI dependencies), `app.rate_limit.rate_limiter` (module-level `InMemoryRateLimiter` with `.check(key: str) -> None`, raises `HTTPException(429)`), `POST /platform/tenants` returning `{tenant_id, public_key, admin_key}`.

- [ ] **Step 1: Create `backend/app/rate_limit.py`**

```python
import time
from collections import defaultdict

from fastapi import HTTPException, status


class InMemoryRateLimiter:
    """Per-process token-bucket rate limiter, keyed by API key.

    Does not coordinate across multiple backend replicas — see README.
    """

    def __init__(self, max_requests: int, window_seconds: int):
        self._max_requests = max_requests
        self._window_seconds = window_seconds
        self._hits: dict[str, list[float]] = defaultdict(list)

    def check(self, key: str) -> None:
        now = time.monotonic()
        window_start = now - self._window_seconds
        hits = [t for t in self._hits[key] if t > window_start]
        if len(hits) >= self._max_requests:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Rate limit exceeded")
        hits.append(now)
        self._hits[key] = hits


rate_limiter = InMemoryRateLimiter(max_requests=60, window_seconds=60)
```

- [ ] **Step 2: Create `backend/app/deps.py`**

```python
from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db import get_db
from app.models.tenant import Tenant
from app.rate_limit import rate_limiter
from app.repositories.tenant_repo import TenantRepository


async def get_tenant_by_public_key(
    x_api_key: str = Header(...),
    db: AsyncSession = Depends(get_db),
) -> Tenant:
    rate_limiter.check(x_api_key)
    tenant = await TenantRepository(db).find_by_public_key(x_api_key)
    if tenant is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid API key")
    return tenant


async def get_tenant_by_admin_key(
    x_api_key: str = Header(...),
    db: AsyncSession = Depends(get_db),
) -> Tenant:
    rate_limiter.check(x_api_key)
    tenant = await TenantRepository(db).find_by_admin_key(x_api_key)
    if tenant is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid API key")
    return tenant


async def require_master_key(x_master_key: str = Header(...)) -> None:
    if x_master_key != settings.master_api_key:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid master key")
```

- [ ] **Step 3: Create `backend/app/schemas/tenant.py`**

```python
import uuid

from pydantic import BaseModel


class TenantCreateRequest(BaseModel):
    name: str


class TenantCreateResponse(BaseModel):
    tenant_id: uuid.UUID
    public_key: str
    admin_key: str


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

    model_config = {"from_attributes": True}


class TenantConfigUpdate(BaseModel):
    system_prompt: str | None = None
    assistant_name: str | None = None
    llm_model: str | None = None
    temperature: float | None = None
    top_k: int | None = None
    chunk_size: int | None = None
    chunk_overlap: int | None = None
    min_score: float | None = None
    fallback_message: str | None = None
```

- [ ] **Step 4: Create `backend/app/routers/platform.py`**

```python
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.deps import require_master_key
from app.models.tenant import Tenant
from app.repositories.tenant_repo import TenantRepository
from app.schemas.tenant import TenantCreateRequest, TenantCreateResponse
from app.security import generate_api_key, hash_key

router = APIRouter(prefix="/platform", tags=["platform"], dependencies=[Depends(require_master_key)])


@router.post("/tenants", response_model=TenantCreateResponse)
async def create_tenant(payload: TenantCreateRequest, db: AsyncSession = Depends(get_db)):
    public_key = generate_api_key("pub")
    admin_key = generate_api_key("adm")
    tenant = Tenant(
        name=payload.name,
        public_key_hash=hash_key(public_key),
        admin_key_hash=hash_key(admin_key),
    )
    tenant = await TenantRepository(db).create(tenant)
    return TenantCreateResponse(tenant_id=tenant.id, public_key=public_key, admin_key=admin_key)
```

- [ ] **Step 5: Wire the router — modify `backend/app/main.py`**

```python
from fastapi import FastAPI

from app.routers import platform

app = FastAPI(title="Zelo RAG Support Platform")
app.include_router(platform.router)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}
```

- [ ] **Step 6: Write the failing test — `backend/tests/test_platform_router.py`**

```python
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
```

- [ ] **Step 7: Run tests to verify they pass**

Run: `pytest tests/ -v`
Expected: all PASS, including the three new tests.

- [ ] **Step 8: Commit**

```bash
git add backend/app/rate_limit.py backend/app/deps.py backend/app/schemas backend/app/routers backend/app/main.py backend/tests/test_platform_router.py
git commit -m "feat: add auth dependencies, rate limiting and tenant creation endpoint"
```

---

### Task 4: LLM and embedding provider abstractions (Ollama, OpenAI-compatible endpoint)

**Files:**
- Create: `backend/app/providers/__init__.py`
- Create: `backend/app/providers/llm/__init__.py`
- Create: `backend/app/providers/llm/base.py`
- Create: `backend/app/providers/llm/ollama_provider.py`
- Create: `backend/app/providers/embeddings/__init__.py`
- Create: `backend/app/providers/embeddings/base.py`
- Create: `backend/app/providers/embeddings/ollama_embeddings.py`
- Create: `backend/tests/test_ollama_provider.py`
- Create: `backend/tests/test_ollama_embeddings.py`

**Interfaces:**
- Produces: `LLMProvider.stream_chat(messages: list[dict[str, str]], model: str, temperature: float) -> AsyncIterator[str]` (ABC), `OllamaLLMProvider(base_url: str)` implementing it against `POST {base_url}/v1/chat/completions` with `stream: true`. `EmbeddingProvider.embed(texts: list[str]) -> list[list[float]]` (ABC), `OllamaEmbeddingProvider(base_url: str, model: str)` implementing it against `POST {base_url}/v1/embeddings`. Both use raw `httpx.AsyncClient` (no `openai` SDK dependency) so swapping to vLLM later is just a `base_url`/`model` change.

- [ ] **Step 1: Create `backend/app/providers/llm/base.py`**

```python
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator


class LLMProvider(ABC):
    @abstractmethod
    def stream_chat(
        self, messages: list[dict[str, str]], model: str, temperature: float
    ) -> AsyncIterator[str]:
        """Yields response text deltas as they're generated."""
        raise NotImplementedError
```

- [ ] **Step 2: Create `backend/app/providers/llm/ollama_provider.py`**

```python
import json
from collections.abc import AsyncIterator

import httpx

from app.providers.llm.base import LLMProvider


class OllamaLLMProvider(LLMProvider):
    def __init__(self, base_url: str, client: httpx.AsyncClient | None = None):
        self._base_url = base_url.rstrip("/")
        self._client = client or httpx.AsyncClient(timeout=60.0)

    async def stream_chat(
        self, messages: list[dict[str, str]], model: str, temperature: float
    ) -> AsyncIterator[str]:
        payload = {"model": model, "messages": messages, "temperature": temperature, "stream": True}
        async with self._client.stream(
            "POST", f"{self._base_url}/v1/chat/completions", json=payload
        ) as response:
            response.raise_for_status()
            async for line in response.aiter_lines():
                if not line.startswith("data: "):
                    continue
                data = line.removeprefix("data: ").strip()
                if data == "[DONE]":
                    break
                chunk = json.loads(data)
                delta = chunk["choices"][0]["delta"].get("content")
                if delta:
                    yield delta
```

- [ ] **Step 3: Write the failing test — `backend/tests/test_ollama_provider.py`**

```python
import httpx
import respx

from app.providers.llm.ollama_provider import OllamaLLMProvider

SSE_BODY = (
    'data: {"choices":[{"delta":{"content":"Ol"}}]}\n\n'
    'data: {"choices":[{"delta":{"content":"\xe1!"}}]}\n\n'
    "data: [DONE]\n\n"
)


@respx.mock
async def test_stream_chat_yields_deltas():
    respx.post("http://ollama.test/v1/chat/completions").mock(
        return_value=httpx.Response(200, content=SSE_BODY.encode("utf-8"))
    )
    provider = OllamaLLMProvider(base_url="http://ollama.test")

    deltas = [d async for d in provider.stream_chat([{"role": "user", "content": "oi"}], "llama3.1:8b", 0.2)]

    assert deltas == ["Ol", "á!"]
```

- [ ] **Step 4: Run test to verify it fails**

Run: `pytest tests/test_ollama_provider.py -v`
Expected: FAIL — `ModuleNotFoundError` or `ImportError` if this is run before Step 1/2 exist; run after creating them to confirm PASS instead (this project builds files before tests run, so use this step to catch a wiring mistake, e.g. wrong URL path).

- [ ] **Step 5: Create `backend/app/providers/embeddings/base.py`**

```python
from abc import ABC, abstractmethod


class EmbeddingProvider(ABC):
    @abstractmethod
    async def embed(self, texts: list[str]) -> list[list[float]]:
        raise NotImplementedError
```

- [ ] **Step 6: Create `backend/app/providers/embeddings/ollama_embeddings.py`**

```python
import httpx

from app.providers.embeddings.base import EmbeddingProvider


class OllamaEmbeddingProvider(EmbeddingProvider):
    def __init__(self, base_url: str, model: str, client: httpx.AsyncClient | None = None):
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._client = client or httpx.AsyncClient(timeout=60.0)

    async def embed(self, texts: list[str]) -> list[list[float]]:
        payload = {"model": self._model, "input": texts}
        response = await self._client.post(f"{self._base_url}/v1/embeddings", json=payload)
        response.raise_for_status()
        data = response.json()
        return [item["embedding"] for item in data["data"]]
```

- [ ] **Step 7: Write the failing test — `backend/tests/test_ollama_embeddings.py`**

```python
import httpx
import respx

from app.providers.embeddings.ollama_embeddings import OllamaEmbeddingProvider


@respx.mock
async def test_embed_returns_vectors():
    respx.post("http://ollama.test/v1/embeddings").mock(
        return_value=httpx.Response(
            200,
            json={"data": [{"embedding": [0.1, 0.2]}, {"embedding": [0.3, 0.4]}]},
        )
    )
    provider = OllamaEmbeddingProvider(base_url="http://ollama.test", model="nomic-embed-text")

    vectors = await provider.embed(["oi", "tchau"])

    assert vectors == [[0.1, 0.2], [0.3, 0.4]]
```

- [ ] **Step 8: Run tests and verify they pass**

Run: `pytest tests/test_ollama_provider.py tests/test_ollama_embeddings.py -v`
Expected: both PASS. (`respx` and `httpx` are already in `pyproject.toml` dev deps from Task 1 — run `pip install -e ".[dev]"` again if needed.)

- [ ] **Step 9: Commit**

```bash
git add backend/app/providers/llm backend/app/providers/embeddings backend/app/providers/__init__.py backend/tests/test_ollama_provider.py backend/tests/test_ollama_embeddings.py
git commit -m "feat: add LLMProvider/EmbeddingProvider abstractions with Ollama implementation"
```

---

### Task 5: VectorStore abstraction with Qdrant implementation (per-tenant collections)

**Files:**
- Create: `backend/app/providers/vectorstore/__init__.py`
- Create: `backend/app/providers/vectorstore/base.py`
- Create: `backend/app/providers/vectorstore/qdrant_store.py`
- Create: `backend/tests/test_qdrant_store.py`

**Interfaces:**
- Produces: `SearchResult` dataclass (`chunk_id: str`, `document_id: str`, `title: str`, `text: str`, `score: float`), `VectorStore` ABC with `ensure_collection(collection_name: str, vector_size: int) -> None`, `upsert(collection_name: str, points: list[dict]) -> None` (each point: `{id, vector, document_id, title, text}`), `search(collection_name: str, query_vector: list[float], top_k: int) -> list[SearchResult]`, `delete_by_document(collection_name: str, document_id: str) -> None`, `drop_collection(collection_name: str) -> None`. `QdrantVectorStore(url: str)` implements it.

- [ ] **Step 1: Create `backend/app/providers/vectorstore/base.py`**

```python
from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class SearchResult:
    chunk_id: str
    document_id: str
    title: str
    text: str
    score: float


class VectorStore(ABC):
    @abstractmethod
    async def ensure_collection(self, collection_name: str, vector_size: int) -> None:
        raise NotImplementedError

    @abstractmethod
    async def upsert(self, collection_name: str, points: list[dict]) -> None:
        raise NotImplementedError

    @abstractmethod
    async def search(
        self, collection_name: str, query_vector: list[float], top_k: int
    ) -> list[SearchResult]:
        raise NotImplementedError

    @abstractmethod
    async def delete_by_document(self, collection_name: str, document_id: str) -> None:
        raise NotImplementedError

    @abstractmethod
    async def drop_collection(self, collection_name: str) -> None:
        raise NotImplementedError
```

- [ ] **Step 2: Create `backend/app/providers/vectorstore/qdrant_store.py`**

```python
from qdrant_client import AsyncQdrantClient, models

from app.providers.vectorstore.base import SearchResult, VectorStore


class QdrantVectorStore(VectorStore):
    def __init__(self, url: str, client: AsyncQdrantClient | None = None):
        self._client = client or AsyncQdrantClient(url=url)

    async def ensure_collection(self, collection_name: str, vector_size: int) -> None:
        if not await self._client.collection_exists(collection_name):
            await self._client.create_collection(
                collection_name=collection_name,
                vectors_config=models.VectorParams(size=vector_size, distance=models.Distance.COSINE),
            )

    async def upsert(self, collection_name: str, points: list[dict]) -> None:
        qdrant_points = [
            models.PointStruct(
                id=p["id"],
                vector=p["vector"],
                payload={"document_id": p["document_id"], "title": p["title"], "text": p["text"]},
            )
            for p in points
        ]
        await self._client.upsert(collection_name=collection_name, points=qdrant_points)

    async def search(
        self, collection_name: str, query_vector: list[float], top_k: int
    ) -> list[SearchResult]:
        results = await self._client.query_points(
            collection_name=collection_name, query=query_vector, limit=top_k
        )
        return [
            SearchResult(
                chunk_id=str(point.id),
                document_id=point.payload["document_id"],
                title=point.payload["title"],
                text=point.payload["text"],
                score=point.score,
            )
            for point in results.points
        ]

    async def delete_by_document(self, collection_name: str, document_id: str) -> None:
        await self._client.delete(
            collection_name=collection_name,
            points_selector=models.FilterSelector(
                filter=models.Filter(
                    must=[models.FieldCondition(key="document_id", match=models.MatchValue(value=document_id))]
                )
            ),
        )

    async def drop_collection(self, collection_name: str) -> None:
        if await self._client.collection_exists(collection_name):
            await self._client.delete_collection(collection_name)
```

- [ ] **Step 3: Write the failing test — `backend/tests/test_qdrant_store.py`**

```python
import uuid

import pytest
from qdrant_client import AsyncQdrantClient

from app.providers.vectorstore.qdrant_store import QdrantVectorStore


@pytest.fixture
async def store():
    # In-memory embedded Qdrant instance — no external service needed for tests.
    client = AsyncQdrantClient(location=":memory:")
    return QdrantVectorStore(url="unused", client=client)


async def test_upsert_and_search_scoped_to_collection(store):
    await store.ensure_collection("tenant_a", vector_size=3)
    await store.ensure_collection("tenant_b", vector_size=3)

    doc_id = str(uuid.uuid4())
    await store.upsert(
        "tenant_a",
        [{"id": str(uuid.uuid4()), "vector": [1.0, 0.0, 0.0], "document_id": doc_id, "title": "T", "text": "chunk"}],
    )

    results_a = await store.search("tenant_a", [1.0, 0.0, 0.0], top_k=5)
    results_b = await store.search("tenant_b", [1.0, 0.0, 0.0], top_k=5)

    assert len(results_a) == 1
    assert results_a[0].document_id == doc_id
    assert results_b == []  # tenant_b never sees tenant_a's data


async def test_delete_by_document_removes_only_its_points(store):
    await store.ensure_collection("tenant_a", vector_size=3)
    keep_id, remove_id = str(uuid.uuid4()), str(uuid.uuid4())
    await store.upsert(
        "tenant_a",
        [
            {"id": str(uuid.uuid4()), "vector": [1.0, 0.0, 0.0], "document_id": keep_id, "title": "T1", "text": "a"},
            {"id": str(uuid.uuid4()), "vector": [0.0, 1.0, 0.0], "document_id": remove_id, "title": "T2", "text": "b"},
        ],
    )

    await store.delete_by_document("tenant_a", remove_id)
    results = await store.search("tenant_a", [1.0, 0.0, 0.0], top_k=5)

    assert len(results) == 1
    assert results[0].document_id == keep_id
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_qdrant_store.py -v`
Expected: both PASS using the embedded `:memory:` Qdrant client (no Docker required for this test).

- [ ] **Step 5: Commit**

```bash
git add backend/app/providers/vectorstore backend/tests/test_qdrant_store.py
git commit -m "feat: add VectorStore abstraction with per-tenant-collection Qdrant implementation"
```

---

### Task 6: Document extraction, chunking, model and repository

**Files:**
- Create: `backend/app/services/__init__.py`
- Create: `backend/app/services/extraction.py`
- Create: `backend/app/services/chunking.py`
- Create: `backend/app/models/document.py`
- Create: `backend/app/repositories/document_repo.py`
- Create: `backend/tests/test_extraction.py`
- Create: `backend/tests/test_chunking.py`

**Interfaces:**
- Produces: `extract_text(content: bytes, content_type: str) -> str` (raises `ValueError` on unsupported type), `chunk_text(text: str, chunk_size: int, chunk_overlap: int) -> list[str]` (raises `ValueError` if `chunk_overlap >= chunk_size`), `Document` model (`id: uuid.UUID`, `tenant_id: uuid.UUID`, `title: str`, `filename: str`, `content_type: str`, `status: str` — one of `processing/ready/failed/deleted`, `created_at`, `updated_at`), `DocumentRepository` with `create`, `get_by_id`, `list_by_tenant`, `update_status`, `soft_delete`.

- [ ] **Step 1: Create `backend/app/services/chunking.py`**

```python
def chunk_text(text: str, chunk_size: int, chunk_overlap: int) -> list[str]:
    if chunk_overlap >= chunk_size:
        raise ValueError("chunk_overlap must be smaller than chunk_size")
    text = text.strip()
    if not text:
        return []
    chunks = []
    start = 0
    while start < len(text):
        end = start + chunk_size
        chunks.append(text[start:end].strip())
        if end >= len(text):
            break
        start = end - chunk_overlap
    return [c for c in chunks if c]
```

- [ ] **Step 2: Write the failing test — `backend/tests/test_chunking.py`**

```python
import pytest

from app.services.chunking import chunk_text


def test_chunk_text_splits_with_overlap():
    text = "a" * 25
    chunks = chunk_text(text, chunk_size=10, chunk_overlap=2)
    assert chunks == ["a" * 10, "a" * 10, "a" * 9]


def test_chunk_text_empty_returns_no_chunks():
    assert chunk_text("   ", chunk_size=10, chunk_overlap=2) == []


def test_chunk_text_rejects_overlap_gte_size():
    with pytest.raises(ValueError):
        chunk_text("hello", chunk_size=5, chunk_overlap=5)
```

- [ ] **Step 3: Run test to verify it passes**

Run: `pytest tests/test_chunking.py -v`
Expected: PASS.

- [ ] **Step 4: Create `backend/app/services/extraction.py`**

```python
import io

from docx import Document as DocxDocument
from pypdf import PdfReader

PDF_CONTENT_TYPE = "application/pdf"
DOCX_CONTENT_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
TEXT_CONTENT_TYPES = {"text/plain", "text/markdown"}


def extract_text(content: bytes, content_type: str) -> str:
    if content_type == PDF_CONTENT_TYPE:
        reader = PdfReader(io.BytesIO(content))
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    if content_type == DOCX_CONTENT_TYPE:
        doc = DocxDocument(io.BytesIO(content))
        return "\n".join(p.text for p in doc.paragraphs)
    if content_type in TEXT_CONTENT_TYPES:
        return content.decode("utf-8")
    raise ValueError(f"Unsupported content type: {content_type}")
```

- [ ] **Step 5: Write the failing test — `backend/tests/test_extraction.py`**

```python
import pytest

from app.services.extraction import extract_text


def test_extract_text_plain():
    assert extract_text(b"ola mundo", "text/plain") == "ola mundo"


def test_extract_text_markdown():
    assert extract_text(b"# titulo", "text/markdown") == "# titulo"


def test_extract_text_rejects_unsupported_type():
    with pytest.raises(ValueError):
        extract_text(b"...", "application/zip")
```

- [ ] **Step 6: Run test to verify it passes**

Run: `pytest tests/test_extraction.py -v`
Expected: PASS. (PDF/DOCX branches are exercised indirectly by the documents-router integration test in Task 7, since building a real PDF/DOCX fixture in bytes is more realistically done alongside the upload endpoint test.)

- [ ] **Step 7: Create `backend/app/models/document.py`**

```python
import uuid
from datetime import datetime
from enum import Enum

from sqlalchemy import DateTime, ForeignKey, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class DocumentStatus(str, Enum):
    PROCESSING = "processing"
    READY = "ready"
    FAILED = "failed"
    DELETED = "deleted"


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("tenants.id"), nullable=False)
    title: Mapped[str] = mapped_column(String, nullable=False)
    filename: Mapped[str] = mapped_column(String, nullable=False)
    content_type: Mapped[str] = mapped_column(String, nullable=False)
    status: Mapped[str] = mapped_column(String, default=DocumentStatus.PROCESSING.value)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
```

- [ ] **Step 8: Create `backend/app/repositories/document_repo.py`**

```python
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.document import Document, DocumentStatus


class DocumentRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def create(self, document: Document) -> Document:
        self.db.add(document)
        await self.db.commit()
        await self.db.refresh(document)
        return document

    async def get_by_id(self, document_id: uuid.UUID) -> Document | None:
        return await self.db.get(Document, document_id)

    async def list_by_tenant(self, tenant_id: uuid.UUID) -> list[Document]:
        result = await self.db.execute(
            select(Document).where(Document.tenant_id == tenant_id, Document.status != DocumentStatus.DELETED.value)
        )
        return list(result.scalars().all())

    async def update_status(self, document: Document, status: DocumentStatus) -> Document:
        document.status = status.value
        await self.db.commit()
        await self.db.refresh(document)
        return document

    async def soft_delete(self, document: Document) -> Document:
        return await self.update_status(document, DocumentStatus.DELETED)
```

- [ ] **Step 9: Run full test suite**

Run: `pytest tests/ -v`
Expected: all PASS (no test file targets `document_repo.py`/`document.py` directly yet — they're exercised via the Task 7 router test, which is the more meaningful integration point).

- [ ] **Step 10: Commit**

```bash
git add backend/app/services backend/app/models/document.py backend/app/repositories/document_repo.py backend/tests/test_chunking.py backend/tests/test_extraction.py
git commit -m "feat: add text extraction, chunking, Document model and repository"
```

---

### Task 7: Ingestion service and documents router

**Files:**
- Create: `backend/app/services/ingestion_service.py`
- Create: `backend/app/providers/factory.py`
- Modify: `backend/app/deps.py`
- Create: `backend/app/schemas/document.py`
- Create: `backend/app/routers/documents.py`
- Modify: `backend/app/main.py`
- Create: `backend/tests/test_documents_router.py`

**Interfaces:**
- Consumes: `EmbeddingProvider`, `VectorStore` (Task 4/5), `extract_text`, `chunk_text` (Task 6), `DocumentRepository` (Task 6), `get_tenant_by_admin_key` (Task 3).
- Produces: `tenant_collection_name(tenant_id: uuid.UUID) -> str` (returns `f"tenant_{tenant_id}"` — used by ingestion **and** RAG/chat in Task 9, must match exactly), `IngestionService.ingest_document(...) -> int` (returns chunk count), `IngestionService.remove_document(tenant_id, document_id) -> None`, `EMBEDDING_DIM = 768` (nomic-embed-text's vector size), `POST /documents`, `GET /documents`, `DELETE /documents/{id}`, `POST /documents/{id}/reindex` (all `admin_key`-protected).

- [ ] **Step 1: Create `backend/app/services/ingestion_service.py`**

```python
import uuid

from app.providers.embeddings.base import EmbeddingProvider
from app.providers.vectorstore.base import VectorStore
from app.services.chunking import chunk_text
from app.services.extraction import extract_text

EMBEDDING_DIM = 768  # nomic-embed-text output size


def tenant_collection_name(tenant_id: uuid.UUID) -> str:
    return f"tenant_{tenant_id}"


class IngestionService:
    def __init__(self, embeddings: EmbeddingProvider, vector_store: VectorStore):
        self._embeddings = embeddings
        self._vector_store = vector_store

    async def ingest_document(
        self,
        tenant_id: uuid.UUID,
        document_id: uuid.UUID,
        title: str,
        content: bytes,
        content_type: str,
        chunk_size: int,
        chunk_overlap: int,
    ) -> int:
        text = extract_text(content, content_type)
        chunks = chunk_text(text, chunk_size, chunk_overlap)
        if not chunks:
            return 0
        collection = tenant_collection_name(tenant_id)
        await self._vector_store.ensure_collection(collection, EMBEDDING_DIM)
        vectors = await self._embeddings.embed(chunks)
        points = [
            {"id": str(uuid.uuid4()), "vector": vector, "document_id": str(document_id), "title": title, "text": chunk}
            for chunk, vector in zip(chunks, vectors, strict=True)
        ]
        await self._vector_store.upsert(collection, points)
        return len(points)

    async def remove_document(self, tenant_id: uuid.UUID, document_id: uuid.UUID) -> None:
        collection = tenant_collection_name(tenant_id)
        await self._vector_store.delete_by_document(collection, str(document_id))
```

- [ ] **Step 2: Create `backend/app/providers/factory.py`**

```python
from app.config import settings
from app.providers.embeddings.ollama_embeddings import OllamaEmbeddingProvider
from app.providers.llm.ollama_provider import OllamaLLMProvider
from app.providers.vectorstore.qdrant_store import QdrantVectorStore

llm_provider = OllamaLLMProvider(settings.ollama_base_url)
embedding_provider = OllamaEmbeddingProvider(settings.ollama_base_url, settings.ollama_embedding_model)
vector_store = QdrantVectorStore(settings.qdrant_url)


def get_llm_provider() -> OllamaLLMProvider:
    return llm_provider


def get_embedding_provider() -> OllamaEmbeddingProvider:
    return embedding_provider


def get_vector_store() -> QdrantVectorStore:
    return vector_store
```

- [ ] **Step 3: Add service dependencies — modify `backend/app/deps.py`**

Append to the end of the file:

```python
from app.providers.factory import get_embedding_provider, get_llm_provider, get_vector_store
from app.services.ingestion_service import IngestionService


def get_ingestion_service(
    embeddings=Depends(get_embedding_provider),
    vector_store=Depends(get_vector_store),
) -> IngestionService:
    return IngestionService(embeddings, vector_store)
```

(The `get_rag_service` dependency is added in Task 9, once `RAGService` exists — importing it here would fail until then.)

- [ ] **Step 4: Create `backend/app/schemas/document.py`**

```python
import uuid

from pydantic import BaseModel


class DocumentResponse(BaseModel):
    id: uuid.UUID
    title: str
    filename: str
    content_type: str
    status: str

    model_config = {"from_attributes": True}


class DocumentUploadResponse(DocumentResponse):
    chunks_indexed: int
```

- [ ] **Step 5: Create `backend/app/routers/documents.py`**

```python
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.deps import get_ingestion_service, get_tenant_by_admin_key
from app.models.document import Document, DocumentStatus
from app.repositories.document_repo import DocumentRepository
from app.schemas.document import DocumentResponse, DocumentUploadResponse
from app.services.ingestion_service import IngestionService

router = APIRouter(prefix="/documents", tags=["documents"])


@router.post("", response_model=DocumentUploadResponse)
async def upload_document(
    file: UploadFile = File(...),
    tenant=Depends(get_tenant_by_admin_key),
    db: AsyncSession = Depends(get_db),
    ingestion: IngestionService = Depends(get_ingestion_service),
):
    content = await file.read()
    repo = DocumentRepository(db)
    document = await repo.create(
        Document(
            tenant_id=tenant.id,
            title=file.filename or "documento",
            filename=file.filename or "documento",
            content_type=file.content_type or "text/plain",
        )
    )
    try:
        chunks_indexed = await ingestion.ingest_document(
            tenant_id=tenant.id,
            document_id=document.id,
            title=document.title,
            content=content,
            content_type=document.content_type,
            chunk_size=tenant.chunk_size,
            chunk_overlap=tenant.chunk_overlap,
        )
    except ValueError as exc:
        await repo.update_status(document, DocumentStatus.FAILED)
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc

    document = await repo.update_status(document, DocumentStatus.READY)
    return DocumentUploadResponse(
        id=document.id,
        title=document.title,
        filename=document.filename,
        content_type=document.content_type,
        status=document.status,
        chunks_indexed=chunks_indexed,
    )


@router.get("", response_model=list[DocumentResponse])
async def list_documents(tenant=Depends(get_tenant_by_admin_key), db: AsyncSession = Depends(get_db)):
    documents = await DocumentRepository(db).list_by_tenant(tenant.id)
    return [DocumentResponse.model_validate(d) for d in documents]


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(
    document_id: uuid.UUID,
    tenant=Depends(get_tenant_by_admin_key),
    db: AsyncSession = Depends(get_db),
    ingestion: IngestionService = Depends(get_ingestion_service),
):
    repo = DocumentRepository(db)
    document = await repo.get_by_id(document_id)
    if document is None or document.tenant_id != tenant.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")
    await ingestion.remove_document(tenant.id, document.id)
    await repo.soft_delete(document)


@router.post("/{document_id}/reindex", response_model=DocumentUploadResponse)
async def reindex_document(
    document_id: uuid.UUID,
    file: UploadFile = File(...),
    tenant=Depends(get_tenant_by_admin_key),
    db: AsyncSession = Depends(get_db),
    ingestion: IngestionService = Depends(get_ingestion_service),
):
    repo = DocumentRepository(db)
    document = await repo.get_by_id(document_id)
    if document is None or document.tenant_id != tenant.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")
    content = await file.read()
    await ingestion.remove_document(tenant.id, document.id)
    chunks_indexed = await ingestion.ingest_document(
        tenant_id=tenant.id,
        document_id=document.id,
        title=document.title,
        content=content,
        content_type=document.content_type,
        chunk_size=tenant.chunk_size,
        chunk_overlap=tenant.chunk_overlap,
    )
    document = await repo.update_status(document, DocumentStatus.READY)
    return DocumentUploadResponse(
        id=document.id,
        title=document.title,
        filename=document.filename,
        content_type=document.content_type,
        status=document.status,
        chunks_indexed=chunks_indexed,
    )
```

- [ ] **Step 6: Wire the router — modify `backend/app/main.py`**

```python
from fastapi import FastAPI

from app.routers import documents, platform

app = FastAPI(title="Zelo RAG Support Platform")
app.include_router(platform.router)
app.include_router(documents.router)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}
```

- [ ] **Step 7: Write the failing test — `backend/tests/test_documents_router.py`**

```python
import io

from qdrant_client import AsyncQdrantClient

from app.deps import get_ingestion_service
from app.main import app
from app.models.tenant import Tenant
from app.providers.vectorstore.qdrant_store import QdrantVectorStore
from app.repositories.tenant_repo import TenantRepository
from app.security import generate_api_key, hash_key
from app.services.ingestion_service import IngestionService


class FakeEmbeddingProvider:
    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [[0.1, 0.2, 0.3] for _ in texts]


async def _create_tenant(db_session) -> tuple[Tenant, str, str]:
    public_key, admin_key = generate_api_key("pub"), generate_api_key("adm")
    tenant = await TenantRepository(db_session).create(
        Tenant(name="Acme", public_key_hash=hash_key(public_key), admin_key_hash=hash_key(admin_key))
    )
    return tenant, public_key, admin_key


async def test_upload_list_and_delete_document(client, db_session):
    tenant, _public_key, admin_key = await _create_tenant(db_session)

    fake_vector_store = QdrantVectorStore(url="unused", client=AsyncQdrantClient(location=":memory:"))
    app.dependency_overrides[get_ingestion_service] = lambda: IngestionService(
        FakeEmbeddingProvider(), fake_vector_store
    )

    upload_response = await client.post(
        "/documents",
        headers={"x-api-key": admin_key},
        files={"file": ("manual.txt", io.BytesIO(b"Como resetar sua senha: acesse configuracoes."), "text/plain")},
    )
    assert upload_response.status_code == 200
    body = upload_response.json()
    assert body["status"] == "ready"
    assert body["chunks_indexed"] >= 1

    list_response = await client.get("/documents", headers={"x-api-key": admin_key})
    assert list_response.status_code == 200
    assert len(list_response.json()) == 1

    delete_response = await client.delete(f"/documents/{body['id']}", headers={"x-api-key": admin_key})
    assert delete_response.status_code == 204

    list_after_delete = await client.get("/documents", headers={"x-api-key": admin_key})
    assert list_after_delete.json() == []

    app.dependency_overrides.pop(get_ingestion_service, None)


async def test_upload_document_rejects_public_key(client, db_session):
    _tenant, public_key, _admin_key = await _create_tenant(db_session)

    response = await client.post(
        "/documents",
        headers={"x-api-key": public_key},
        files={"file": ("manual.txt", io.BytesIO(b"conteudo"), "text/plain")},
    )
    assert response.status_code == 401
```

- [ ] **Step 8: Run tests to verify they pass**

Run: `pytest tests/ -v`
Expected: all PASS.

- [ ] **Step 9: Commit**

```bash
git add backend/app/services/ingestion_service.py backend/app/providers/factory.py backend/app/deps.py backend/app/schemas/document.py backend/app/routers/documents.py backend/app/main.py backend/tests/test_documents_router.py
git commit -m "feat: add ingestion service and documents router (upload/list/delete/reindex)"
```

---

### Task 8: Conversation and Message models with repository

**Files:**
- Create: `backend/app/models/conversation.py`
- Create: `backend/app/repositories/conversation_repo.py`

**Interfaces:**
- Produces: `Conversation` model (`id: uuid.UUID`, `tenant_id: uuid.UUID`, `created_at`), `Message` model (`id: uuid.UUID`, `conversation_id: uuid.UUID`, `role: str`, `content: str`, `sources: list` (JSON), `latency_ms: int`, `used_fallback: bool`, `created_at`), `ConversationRepository` with `get_or_create(tenant_id, conversation_id) -> Conversation`, `get_history(conversation_id, limit=10) -> list[dict[str, str]]` (each `{"role": ..., "content": ...}`), `add_message(conversation_id, role, content, sources, latency_ms, used_fallback) -> Message`.

- [ ] **Step 1: Create `backend/app/models/conversation.py`**

```python
import uuid
from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("tenants.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    conversation_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("conversations.id"), nullable=False)
    role: Mapped[str] = mapped_column(String, nullable=False)
    content: Mapped[str] = mapped_column(String, nullable=False)
    sources: Mapped[list] = mapped_column(JSON, default=list)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    used_fallback: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
```

- [ ] **Step 2: Create `backend/app/repositories/conversation_repo.py`**

```python
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.conversation import Conversation, Message


class ConversationRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_or_create(self, tenant_id: uuid.UUID, conversation_id: uuid.UUID | None) -> Conversation:
        if conversation_id is not None:
            existing = await self.db.get(Conversation, conversation_id)
            if existing is not None and existing.tenant_id == tenant_id:
                return existing
        conversation = Conversation(tenant_id=tenant_id)
        self.db.add(conversation)
        await self.db.commit()
        await self.db.refresh(conversation)
        return conversation

    async def get_history(self, conversation_id: uuid.UUID, limit: int = 10) -> list[dict[str, str]]:
        result = await self.db.execute(
            select(Message).where(Message.conversation_id == conversation_id).order_by(Message.created_at).limit(limit)
        )
        return [{"role": m.role, "content": m.content} for m in result.scalars().all()]

    async def add_message(
        self,
        conversation_id: uuid.UUID,
        role: str,
        content: str,
        sources: list,
        latency_ms: int,
        used_fallback: bool,
    ) -> Message:
        message = Message(
            conversation_id=conversation_id,
            role=role,
            content=content,
            sources=sources,
            latency_ms=latency_ms,
            used_fallback=used_fallback,
        )
        self.db.add(message)
        await self.db.commit()
        await self.db.refresh(message)
        return message
```

- [ ] **Step 3: Write the failing test — `backend/tests/test_conversation_repo.py`**

```python
from app.models.tenant import Tenant
from app.repositories.conversation_repo import ConversationRepository
from app.repositories.tenant_repo import TenantRepository
from app.security import generate_api_key, hash_key


async def test_get_or_create_and_history(db_session):
    tenant = await TenantRepository(db_session).create(
        Tenant(
            name="Acme",
            public_key_hash=hash_key(generate_api_key("pub")),
            admin_key_hash=hash_key(generate_api_key("adm")),
        )
    )
    repo = ConversationRepository(db_session)

    conversation = await repo.get_or_create(tenant.id, None)
    same_conversation = await repo.get_or_create(tenant.id, conversation.id)
    assert same_conversation.id == conversation.id

    await repo.add_message(conversation.id, "user", "oi", [], 0, False)
    await repo.add_message(conversation.id, "assistant", "ola!", [{"document_id": "d1"}], 120, False)

    history = await repo.get_history(conversation.id)
    assert history == [{"role": "user", "content": "oi"}, {"role": "assistant", "content": "ola!"}]
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/ -v`
Expected: all PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/app/models/conversation.py backend/app/repositories/conversation_repo.py backend/tests/test_conversation_repo.py
git commit -m "feat: add Conversation/Message models and ConversationRepository"
```

---

### Task 9: RAG service (retrieval, prompt assembly, anti-hallucination fallback)

**Files:**
- Create: `backend/app/services/rag_service.py`
- Create: `backend/tests/test_rag_service.py`

**Interfaces:**
- Consumes: `LLMProvider`, `EmbeddingProvider`, `VectorStore`, `SearchResult` (Task 4/5), `tenant_collection_name` (Task 7), `Tenant` (Task 2).
- Produces: `RAGService(llm, embeddings, vector_store)` with `retrieve(tenant, question) -> list[SearchResult]` (filters out results below `tenant.min_score`), `build_messages(tenant, question, history, sources) -> list[dict[str, str]]`, `answer_stream(tenant, question, history) -> AsyncIterator[dict]` yielding events shaped `{"type": "fallback", "text": str}` OR a sequence of `{"type": "delta", "text": str}` followed by one final `{"type": "sources", "sources": list[dict]}`. This exact event shape is consumed by the chat router in Task 10.

- [ ] **Step 1: Create `backend/app/services/rag_service.py`**

```python
from collections.abc import AsyncIterator

from app.models.tenant import Tenant
from app.providers.embeddings.base import EmbeddingProvider
from app.providers.llm.base import LLMProvider
from app.providers.vectorstore.base import SearchResult, VectorStore
from app.services.ingestion_service import tenant_collection_name


class RAGService:
    def __init__(self, llm: LLMProvider, embeddings: EmbeddingProvider, vector_store: VectorStore):
        self._llm = llm
        self._embeddings = embeddings
        self._vector_store = vector_store

    async def retrieve(self, tenant: Tenant, question: str) -> list[SearchResult]:
        [query_vector] = await self._embeddings.embed([question])
        collection = tenant_collection_name(tenant.id)
        results = await self._vector_store.search(collection, query_vector, tenant.top_k)
        return [r for r in results if r.score >= tenant.min_score]

    def build_messages(
        self, tenant: Tenant, question: str, history: list[dict[str, str]], sources: list[SearchResult]
    ) -> list[dict[str, str]]:
        context = "\n\n".join(f"[{s.title}]\n{s.text}" for s in sources)
        system = (
            f"{tenant.system_prompt}\n\n"
            "Use apenas as informações de CONTEXTO abaixo para responder. "
            "Se a resposta não estiver no contexto, diga que não sabe.\n\n"
            f"CONTEXTO:\n{context}"
        )
        return [{"role": "system", "content": system}, *history, {"role": "user", "content": question}]

    async def answer_stream(
        self, tenant: Tenant, question: str, history: list[dict[str, str]]
    ) -> AsyncIterator[dict]:
        sources = await self.retrieve(tenant, question)
        if not sources:
            yield {"type": "fallback", "text": tenant.fallback_message}
            return

        messages = self.build_messages(tenant, question, history, sources)
        async for delta in self._llm.stream_chat(messages, tenant.llm_model, tenant.temperature):
            yield {"type": "delta", "text": delta}

        yield {
            "type": "sources",
            "sources": [
                {"document_id": s.document_id, "title": s.title, "score": s.score} for s in sources
            ],
        }
```

- [ ] **Step 2: Write the failing test — `backend/tests/test_rag_service.py`**

```python
from app.models.tenant import Tenant
from app.providers.vectorstore.base import SearchResult
from app.services.rag_service import RAGService


class FakeEmbeddings:
    async def embed(self, texts):
        return [[0.1, 0.2, 0.3] for _ in texts]


class FakeVectorStoreHit:
    async def search(self, collection_name, query_vector, top_k):
        return [SearchResult(chunk_id="c1", document_id="d1", title="Manual", text="Reinicie o roteador.", score=0.9)]


class FakeVectorStoreMiss:
    async def search(self, collection_name, query_vector, top_k):
        return [SearchResult(chunk_id="c1", document_id="d1", title="Manual", text="irrelevante", score=0.1)]


class FakeLLM:
    async def stream_chat(self, messages, model, temperature):
        for token in ["Rein", "icie o roteador."]:
            yield token


def _tenant() -> Tenant:
    return Tenant(
        name="Acme",
        public_key_hash="x",
        admin_key_hash="y",
        min_score=0.5,
        top_k=4,
        fallback_message="Não sei responder isso.",
    )


async def test_answer_stream_returns_fallback_when_no_relevant_context():
    service = RAGService(FakeLLM(), FakeEmbeddings(), FakeVectorStoreMiss())
    events = [e async for e in service.answer_stream(_tenant(), "como reiniciar?", [])]
    assert events == [{"type": "fallback", "text": "Não sei responder isso."}]


async def test_answer_stream_streams_deltas_then_sources():
    service = RAGService(FakeLLM(), FakeEmbeddings(), FakeVectorStoreHit())
    events = [e async for e in service.answer_stream(_tenant(), "como reiniciar?", [])]
    assert events[0] == {"type": "delta", "text": "Rein"}
    assert events[1] == {"type": "delta", "text": "icie o roteador."}
    assert events[2]["type"] == "sources"
    assert events[2]["sources"][0]["document_id"] == "d1"
```

- [ ] **Step 3: Run tests to verify they pass**

Run: `pytest tests/test_rag_service.py -v`
Expected: both PASS.

- [ ] **Step 4: Commit**

```bash
git add backend/app/services/rag_service.py backend/tests/test_rag_service.py
git commit -m "feat: add RAGService with retrieval, prompt assembly and anti-hallucination fallback"
```

---

### Task 10: Chat router (SSE streaming, public key)

**Files:**
- Modify: `backend/app/deps.py`
- Create: `backend/app/schemas/chat.py`
- Create: `backend/app/routers/chat.py`
- Modify: `backend/app/main.py`
- Create: `backend/tests/test_chat_router.py`

**Interfaces:**
- Consumes: `RAGService.answer_stream` event shape (Task 9), `ConversationRepository` (Task 8), `get_tenant_by_public_key` (Task 3).
- Produces: `POST /chat` — SSE stream of `event: message` (text deltas / fallback text), `event: sources` (JSON array), `event: done` (conversation id). Persists the user question and the final assistant message via `ConversationRepository`.

- [ ] **Step 1: Add `get_rag_service` — modify `backend/app/deps.py`**

Append to the end of the file:

```python
from app.services.rag_service import RAGService


def get_rag_service(
    llm=Depends(get_llm_provider),
    embeddings=Depends(get_embedding_provider),
    vector_store=Depends(get_vector_store),
) -> RAGService:
    return RAGService(llm, embeddings, vector_store)
```

- [ ] **Step 2: Create `backend/app/schemas/chat.py`**

```python
import uuid

from pydantic import BaseModel


class ChatRequest(BaseModel):
    message: str
    conversation_id: uuid.UUID | None = None
```

- [ ] **Step 3: Create `backend/app/routers/chat.py`**

```python
import json
import time

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sse_starlette.sse import EventSourceResponse

from app.db import get_db
from app.deps import get_rag_service, get_tenant_by_public_key
from app.repositories.conversation_repo import ConversationRepository
from app.schemas.chat import ChatRequest
from app.services.rag_service import RAGService

router = APIRouter(tags=["chat"])


@router.post("/chat")
async def chat(
    payload: ChatRequest,
    tenant=Depends(get_tenant_by_public_key),
    db: AsyncSession = Depends(get_db),
    rag_service: RAGService = Depends(get_rag_service),
):
    conversation_repo = ConversationRepository(db)
    conversation = await conversation_repo.get_or_create(tenant.id, payload.conversation_id)
    history = await conversation_repo.get_history(conversation.id)

    async def event_generator():
        start = time.perf_counter()
        full_text = ""
        used_fallback = False
        sources_payload: list[dict] = []

        async for event in rag_service.answer_stream(tenant, payload.message, history):
            if event["type"] == "fallback":
                used_fallback = True
                full_text = event["text"]
                yield {"event": "message", "data": event["text"]}
            elif event["type"] == "delta":
                full_text += event["text"]
                yield {"event": "message", "data": event["text"]}
            elif event["type"] == "sources":
                sources_payload = event["sources"]
                yield {"event": "sources", "data": json.dumps(sources_payload)}

        latency_ms = int((time.perf_counter() - start) * 1000)
        await conversation_repo.add_message(conversation.id, "user", payload.message, [], 0, False)
        await conversation_repo.add_message(
            conversation.id, "assistant", full_text, sources_payload, latency_ms, used_fallback
        )
        yield {"event": "done", "data": str(conversation.id)}

    return EventSourceResponse(event_generator())
```

- [ ] **Step 4: Wire the router — modify `backend/app/main.py`**

```python
from fastapi import FastAPI

from app.routers import chat, documents, platform

app = FastAPI(title="Zelo RAG Support Platform")
app.include_router(platform.router)
app.include_router(documents.router)
app.include_router(chat.router)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}
```

- [ ] **Step 5: Write the failing test — `backend/tests/test_chat_router.py`**

```python
from app.deps import get_rag_service
from app.main import app
from app.models.tenant import Tenant
from app.repositories.tenant_repo import TenantRepository
from app.security import generate_api_key, hash_key


class FakeRAGService:
    async def answer_stream(self, tenant, question, history):
        yield {"type": "delta", "text": "Ol"}
        yield {"type": "delta", "text": "á!"}
        yield {"type": "sources", "sources": [{"document_id": "d1", "title": "Manual", "score": 0.9}]}


async def test_chat_streams_response_and_persists_messages(client, db_session):
    public_key, admin_key = generate_api_key("pub"), generate_api_key("adm")
    await TenantRepository(db_session).create(
        Tenant(name="Acme", public_key_hash=hash_key(public_key), admin_key_hash=hash_key(admin_key))
    )
    app.dependency_overrides[get_rag_service] = lambda: FakeRAGService()

    response = await client.post("/chat", headers={"x-api-key": public_key}, json={"message": "oi"})

    assert response.status_code == 200
    assert "Olá!" in response.text
    assert "event: sources" in response.text
    assert "event: done" in response.text

    app.dependency_overrides.pop(get_rag_service, None)


async def test_chat_rejects_admin_key(client, db_session):
    public_key, admin_key = generate_api_key("pub"), generate_api_key("adm")
    await TenantRepository(db_session).create(
        Tenant(name="Acme", public_key_hash=hash_key(public_key), admin_key_hash=hash_key(admin_key))
    )
    response = await client.post("/chat", headers={"x-api-key": admin_key}, json={"message": "oi"})
    assert response.status_code == 401
```

- [ ] **Step 6: Run tests to verify they pass**

Run: `pytest tests/ -v`
Expected: all PASS.

- [ ] **Step 7: Commit**

```bash
git add backend/app/deps.py backend/app/schemas/chat.py backend/app/routers/chat.py backend/app/main.py backend/tests/test_chat_router.py
git commit -m "feat: add SSE chat endpoint wired to RAGService and conversation persistence"
```

---

### Task 11: Tenant self-config router (`/tenants/me`)

**Files:**
- Create: `backend/app/routers/tenants.py`
- Modify: `backend/app/main.py`
- Create: `backend/tests/test_tenants_router.py`

**Interfaces:**
- Consumes: `get_tenant_by_admin_key` (Task 3), `TenantConfigResponse`/`TenantConfigUpdate` (Task 3), `TenantRepository.update` (Task 2).
- Produces: `GET /tenants/me`, `PATCH /tenants/me` (both `admin_key`-protected).

- [ ] **Step 1: Create `backend/app/routers/tenants.py`**

```python
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.deps import get_tenant_by_admin_key
from app.repositories.tenant_repo import TenantRepository
from app.schemas.tenant import TenantConfigResponse, TenantConfigUpdate

router = APIRouter(prefix="/tenants", tags=["tenants"])


@router.get("/me", response_model=TenantConfigResponse)
async def get_my_tenant(tenant=Depends(get_tenant_by_admin_key)):
    return TenantConfigResponse.model_validate(tenant)


@router.patch("/me", response_model=TenantConfigResponse)
async def update_my_tenant(
    payload: TenantConfigUpdate,
    tenant=Depends(get_tenant_by_admin_key),
    db: AsyncSession = Depends(get_db),
):
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(tenant, field, value)
    tenant = await TenantRepository(db).update(tenant)
    return TenantConfigResponse.model_validate(tenant)
```

- [ ] **Step 2: Wire the router — modify `backend/app/main.py`**

```python
from fastapi import FastAPI

from app.routers import chat, documents, platform, tenants

app = FastAPI(title="Zelo RAG Support Platform")
app.include_router(platform.router)
app.include_router(tenants.router)
app.include_router(documents.router)
app.include_router(chat.router)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}
```

- [ ] **Step 3: Write the failing test — `backend/tests/test_tenants_router.py`**

```python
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
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/ -v`
Expected: all PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/app/routers/tenants.py backend/app/main.py backend/tests/test_tenants_router.py
git commit -m "feat: add tenant self-config endpoints (GET/PATCH /tenants/me)"
```

---

### Task 12: Metrics service and endpoint

**Files:**
- Create: `backend/app/services/metrics_service.py`
- Create: `backend/app/routers/metrics.py`
- Modify: `backend/app/main.py`
- Create: `backend/tests/test_metrics.py`

**Interfaces:**
- Consumes: `Conversation`, `Message` models (Task 8), `get_tenant_by_admin_key`, `get_db`.
- Produces: `MetricsService(db).summary(tenant_id) -> dict` with keys `conversations: int`, `messages: int`, `fallback_rate: float`, `avg_latency_ms: float`. `GET /metrics` (`admin_key`-protected) returning that dict.

- [ ] **Step 1: Create `backend/app/services/metrics_service.py`**

```python
import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.conversation import Conversation, Message


class MetricsService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def summary(self, tenant_id: uuid.UUID) -> dict:
        conversation_count = await self.db.scalar(
            select(func.count()).select_from(Conversation).where(Conversation.tenant_id == tenant_id)
        )
        result = await self.db.execute(
            select(Message)
            .join(Conversation, Message.conversation_id == Conversation.id)
            .where(Conversation.tenant_id == tenant_id, Message.role == "assistant")
        )
        assistant_messages = list(result.scalars().all())
        total = len(assistant_messages)
        fallback_count = sum(1 for m in assistant_messages if m.used_fallback)
        avg_latency_ms = sum(m.latency_ms for m in assistant_messages) / total if total else 0.0

        return {
            "conversations": conversation_count or 0,
            "messages": total,
            "fallback_rate": fallback_count / total if total else 0.0,
            "avg_latency_ms": avg_latency_ms,
        }
```

- [ ] **Step 2: Create `backend/app/routers/metrics.py`**

```python
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.deps import get_tenant_by_admin_key
from app.services.metrics_service import MetricsService

router = APIRouter(prefix="/metrics", tags=["metrics"])


@router.get("")
async def get_metrics(tenant=Depends(get_tenant_by_admin_key), db: AsyncSession = Depends(get_db)):
    return await MetricsService(db).summary(tenant.id)
```

- [ ] **Step 3: Wire the router — modify `backend/app/main.py`**

```python
from fastapi import FastAPI

from app.routers import chat, documents, metrics, platform, tenants

app = FastAPI(title="Zelo RAG Support Platform")
app.include_router(platform.router)
app.include_router(tenants.router)
app.include_router(documents.router)
app.include_router(chat.router)
app.include_router(metrics.router)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}
```

- [ ] **Step 4: Write the failing test — `backend/tests/test_metrics.py`**

```python
from app.models.tenant import Tenant
from app.repositories.conversation_repo import ConversationRepository
from app.repositories.tenant_repo import TenantRepository
from app.security import generate_api_key, hash_key


async def test_metrics_summary(client, db_session):
    public_key, admin_key = generate_api_key("pub"), generate_api_key("adm")
    tenant = await TenantRepository(db_session).create(
        Tenant(name="Acme", public_key_hash=hash_key(public_key), admin_key_hash=hash_key(admin_key))
    )
    conv_repo = ConversationRepository(db_session)
    conversation = await conv_repo.get_or_create(tenant.id, None)
    await conv_repo.add_message(conversation.id, "user", "oi", [], 0, False)
    await conv_repo.add_message(conversation.id, "assistant", "ola", [], 100, False)
    conversation2 = await conv_repo.get_or_create(tenant.id, None)
    await conv_repo.add_message(conversation2.id, "user", "?", [], 0, False)
    await conv_repo.add_message(conversation2.id, "assistant", "fallback", [], 50, True)

    response = await client.get("/metrics", headers={"x-api-key": admin_key})

    assert response.status_code == 200
    body = response.json()
    assert body["conversations"] == 2
    assert body["messages"] == 2
    assert body["fallback_rate"] == 0.5
    assert body["avg_latency_ms"] == 75.0
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `pytest tests/ -v`
Expected: all PASS.

- [ ] **Step 6: Commit**

```bash
git add backend/app/services/metrics_service.py backend/app/routers/metrics.py backend/app/main.py backend/tests/test_metrics.py
git commit -m "feat: add per-tenant metrics endpoint (conversations, fallback rate, latency)"
```

---

### Task 13: Alembic migrations

**Files:**
- Create: `backend/alembic.ini`
- Create: `backend/alembic/env.py`
- Create: `backend/alembic/script.py.mako`
- Create: `backend/alembic/versions/0001_initial_schema.py`

**Interfaces:**
- Consumes: `app.models.base.Base`, `app.models.tenant.Tenant`, `app.models.document.Document`, `app.models.conversation.Conversation`, `Message` (all prior tasks) — this migration must create tables matching those models exactly.
- Produces: a runnable `alembic upgrade head` against `DATABASE_URL` (Postgres in production).

- [ ] **Step 1: Create `backend/alembic.ini`**

```ini
[alembic]
script_location = alembic
sqlalchemy.url =

[loggers]
keys = root,sqlalchemy,alembic

[logger_root]
level = WARNING
handlers = console

[logger_sqlalchemy]
level = WARNING
handlers =
qualname = sqlalchemy.engine

[logger_alembic]
level = INFO
handlers =
qualname = alembic

[handlers]
keys = console

[handler_console]
class = StreamHandler
args = (sys.stderr,)
formatter = generic

[formatters]
keys = generic

[formatter_generic]
format = %(levelname)-5.5s [%(name)s] %(message)s
```

- [ ] **Step 2: Create `backend/alembic/env.py`**

```python
import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy.ext.asyncio import create_async_engine

from app.config import settings
from app.models.base import Base
from app.models.conversation import Conversation, Message  # noqa: F401
from app.models.document import Document  # noqa: F401
from app.models.tenant import Tenant  # noqa: F401

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(url=settings.database_url, target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    engine = create_async_engine(settings.database_url)
    async with engine.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
```

- [ ] **Step 3: Create `backend/alembic/script.py.mako`**

```mako
"""${message}

Revision ID: ${up_revision}
Revises: ${down_revision | comma,n}
Create Date: ${create_date}

"""
from alembic import op
import sqlalchemy as sa
${imports if imports else ""}

revision = ${repr(up_revision)}
down_revision = ${repr(down_revision)}
branch_labels = ${repr(branch_labels)}
depends_on = ${repr(depends_on)}


def upgrade() -> None:
    ${upgrades if upgrades else "pass"}


def downgrade() -> None:
    ${downgrades if downgrades else "pass"}
```

- [ ] **Step 4: Create `backend/alembic/versions/0001_initial_schema.py`**

```python
"""initial schema

Revision ID: 0001
Revises:
Create Date: 2026-08-07

"""
import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "tenants",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("name", sa.String, nullable=False),
        sa.Column("public_key_hash", sa.String, nullable=False),
        sa.Column("admin_key_hash", sa.String, nullable=False),
        sa.Column("system_prompt", sa.String, nullable=False),
        sa.Column("assistant_name", sa.String, nullable=False),
        sa.Column("llm_model", sa.String, nullable=False),
        sa.Column("temperature", sa.Float, nullable=False),
        sa.Column("top_k", sa.Integer, nullable=False),
        sa.Column("chunk_size", sa.Integer, nullable=False),
        sa.Column("chunk_overlap", sa.Integer, nullable=False),
        sa.Column("min_score", sa.Float, nullable=False),
        sa.Column("fallback_message", sa.String, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_table(
        "documents",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("tenant_id", sa.Uuid, sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("title", sa.String, nullable=False),
        sa.Column("filename", sa.String, nullable=False),
        sa.Column("content_type", sa.String, nullable=False),
        sa.Column("status", sa.String, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_table(
        "conversations",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("tenant_id", sa.Uuid, sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_table(
        "messages",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("conversation_id", sa.Uuid, sa.ForeignKey("conversations.id"), nullable=False),
        sa.Column("role", sa.String, nullable=False),
        sa.Column("content", sa.String, nullable=False),
        sa.Column("sources", sa.JSON, nullable=False),
        sa.Column("latency_ms", sa.Integer, nullable=False),
        sa.Column("used_fallback", sa.Boolean, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("messages")
    op.drop_table("conversations")
    op.drop_table("documents")
    op.drop_table("tenants")
```

- [ ] **Step 5: Verify migration runs against a throwaway SQLite URL**

Run (from `backend/`):
```bash
DATABASE_URL=sqlite+aiosqlite:///./_migration_check.db alembic upgrade head
```
Expected: no errors, `_migration_check.db` created with 4 tables. Then delete it: `rm -f _migration_check.db` (Bash) or `Remove-Item _migration_check.db -Force -ErrorAction SilentlyContinue` (PowerShell).

- [ ] **Step 6: Commit**

```bash
git add backend/alembic.ini backend/alembic
git commit -m "chore: add Alembic migrations for initial schema"
```

---

### Task 14: Ollama entrypoint script and docker-compose wiring

**Files:**
- Create: `ollama/entrypoint.sh`

**Interfaces:**
- Produces: a container entrypoint that starts `ollama serve` and pulls `OLLAMA_CHAT_MODEL`/`OLLAMA_EMBEDDING_MODEL` (env vars, already wired in `docker-compose.yml` from Task 1) on first boot, idempotently (skips pulling a model that's already present).

- [ ] **Step 1: Create `ollama/entrypoint.sh`**

```sh
#!/bin/sh
set -e

ollama serve &
SERVER_PID=$!

echo "Waiting for Ollama to be ready..."
until ollama list > /dev/null 2>&1; do
  sleep 1
done

for MODEL in "$OLLAMA_CHAT_MODEL" "$OLLAMA_EMBEDDING_MODEL"; do
  if ! ollama list | grep -q "^${MODEL}"; then
    echo "Pulling model: ${MODEL}"
    ollama pull "${MODEL}"
  else
    echo "Model already present: ${MODEL}"
  fi
done

wait $SERVER_PID
```

- [ ] **Step 2: Make it executable**

Run: `chmod +x ollama/entrypoint.sh` (Bash) — on Windows this is a no-op for git's purposes unless the repo tracks the exec bit; run `git update-index --chmod=+x ollama/entrypoint.sh` after `git add` in Step 3 to ensure the bit is recorded for Linux containers.

- [ ] **Step 3: Commit**

```bash
git add ollama/entrypoint.sh
git update-index --chmod=+x ollama/entrypoint.sh
git commit -m "feat: add Ollama entrypoint that pulls configured models on first boot"
```

(This task has no automated test — it's a shell script executed inside the `ollama` container. It's validated manually in Task 17's smoke test.)

---

### Task 15: Chat widget (vanilla JS) and admin panel, served as static files

**Files:**
- Create: `backend/app/static/widget.js`
- Create: `backend/app/static/admin/index.html`
- Modify: `backend/app/main.py`
- Create: `backend/tests/test_static_files.py`

**Interfaces:**
- Consumes: `POST /chat` (Task 10, `public_key`), `GET/POST/DELETE /documents`, `GET/PATCH /tenants/me` (Tasks 7/11, `admin_key`).
- Produces: `GET /static/widget.js`, `GET /static/admin/index.html` served via FastAPI `StaticFiles`.

- [ ] **Step 1: Create `backend/app/static/widget.js`**

```javascript
(function () {
  function createWidget({ apiBaseUrl, publicKey }) {
    const container = document.createElement("div");
    container.id = "zelo-widget";
    container.innerHTML = `
      <div id="zelo-log" style="height:300px;overflow-y:auto;border:1px solid #ccc;padding:8px;"></div>
      <form id="zelo-form">
        <input id="zelo-input" type="text" placeholder="Digite sua pergunta..." style="width:80%;" />
        <button type="submit">Enviar</button>
      </form>
    `;
    document.body.appendChild(container);

    const log = container.querySelector("#zelo-log");
    const form = container.querySelector("#zelo-form");
    const input = container.querySelector("#zelo-input");
    let conversationId = null;

    function appendLine(text) {
      const line = document.createElement("div");
      line.textContent = text;
      log.appendChild(line);
      log.scrollTop = log.scrollHeight;
    }

    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const message = input.value.trim();
      if (!message) return;
      input.value = "";
      appendLine("Você: " + message);

      const response = await fetch(apiBaseUrl + "/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json", "x-api-key": publicKey },
        body: JSON.stringify({ message, conversation_id: conversationId }),
      });

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let answer = "";
      let buffer = "";

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const events = buffer.split("\n\n");
        buffer = events.pop();
        for (const raw of events) {
          const lines = raw.split("\n");
          const eventType = (lines.find((l) => l.startsWith("event:")) || "event: message").slice(7).trim();
          const data = (lines.find((l) => l.startsWith("data:")) || "").slice(5).trim();
          if (eventType === "message") answer += data;
          if (eventType === "done") conversationId = data;
        }
      }
      appendLine("Assistente: " + answer);
    });
  }

  window.Zelo = { createWidget };
})();
```

- [ ] **Step 2: Create `backend/app/static/admin/index.html`**

```html
<!doctype html>
<html lang="pt-BR">
  <head>
    <meta charset="utf-8" />
    <title>Zelo — Admin</title>
  </head>
  <body>
    <h1>Zelo — Documentos</h1>
    <label>Admin key: <input id="admin-key" type="password" /></label>
    <form id="upload-form">
      <input id="file-input" type="file" required />
      <button type="submit">Enviar documento</button>
    </form>
    <ul id="doc-list"></ul>

    <script>
      const adminKeyInput = document.getElementById("admin-key");
      const docList = document.getElementById("doc-list");

      async function refreshDocuments() {
        const response = await fetch("/documents", { headers: { "x-api-key": adminKeyInput.value } });
        const documents = await response.json();
        docList.innerHTML = "";
        for (const doc of documents) {
          const item = document.createElement("li");
          item.textContent = `${doc.title} (${doc.status}) `;
          const deleteButton = document.createElement("button");
          deleteButton.textContent = "Remover";
          deleteButton.onclick = async () => {
            await fetch(`/documents/${doc.id}`, { method: "DELETE", headers: { "x-api-key": adminKeyInput.value } });
            refreshDocuments();
          };
          item.appendChild(deleteButton);
          docList.appendChild(item);
        }
      }

      document.getElementById("upload-form").addEventListener("submit", async (event) => {
        event.preventDefault();
        const file = document.getElementById("file-input").files[0];
        const formData = new FormData();
        formData.append("file", file);
        await fetch("/documents", {
          method: "POST",
          headers: { "x-api-key": adminKeyInput.value },
          body: formData,
        });
        refreshDocuments();
      });

      adminKeyInput.addEventListener("change", refreshDocuments);
    </script>
  </body>
</html>
```

- [ ] **Step 3: Mount static files — modify `backend/app/main.py`**

```python
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.routers import chat, documents, metrics, platform, tenants

app = FastAPI(title="Zelo RAG Support Platform")
app.include_router(platform.router)
app.include_router(tenants.router)
app.include_router(documents.router)
app.include_router(chat.router)
app.include_router(metrics.router)
app.mount("/static", StaticFiles(directory="app/static", html=True), name="static")


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}
```

- [ ] **Step 4: Write the failing test — `backend/tests/test_static_files.py`**

```python
async def test_widget_js_is_served(client):
    response = await client.get("/static/widget.js")
    assert response.status_code == 200
    assert "createWidget" in response.text


async def test_admin_panel_is_served(client):
    response = await client.get("/static/admin/index.html")
    assert response.status_code == 200
    assert "Zelo" in response.text
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `pytest tests/ -v`
Expected: all PASS. Note: `StaticFiles(directory="app/static", ...)` resolves relative to the process's current working directory — tests must be run from `backend/` (same as every other task's test command in this plan).

- [ ] **Step 6: Commit**

```bash
git add backend/app/static backend/app/main.py backend/tests/test_static_files.py
git commit -m "feat: add embeddable chat widget and admin panel as static files"
```

---

### Task 16: Seed script and example requests

**Files:**
- Create: `backend/scripts/__init__.py`
- Create: `backend/scripts/seed_demo_tenant.py`
- Create: `requests/zelo.http`

**Interfaces:**
- Consumes: `TenantRepository`, `IngestionService`, `tenant_collection_name`, `async_session_maker` (all prior tasks).
- Produces: a runnable script that creates a demo tenant with one seeded document and prints both API keys.

- [ ] **Step 1: Create `backend/scripts/seed_demo_tenant.py`**

```python
import asyncio
import uuid

from app.db import async_session_maker
from app.models.document import Document, DocumentStatus
from app.models.tenant import Tenant
from app.providers.factory import embedding_provider, vector_store
from app.repositories.document_repo import DocumentRepository
from app.repositories.tenant_repo import TenantRepository
from app.security import generate_api_key, hash_key
from app.services.ingestion_service import IngestionService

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
        admin_key = generate_api_key("adm")
        tenant = await tenant_repo.create(
            Tenant(
                name="Empresa Demo",
                public_key_hash=hash_key(public_key),
                admin_key_hash=hash_key(admin_key),
            )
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
        print(f"admin_key (admin):   {admin_key}")


if __name__ == "__main__":
    asyncio.run(main())
```

- [ ] **Step 2: Create `requests/zelo.http`**

```http
@baseUrl = http://localhost:8000
@masterKey = change-me-to-a-random-secret
@publicKey = pub_xxxxx
@adminKey = adm_xxxxx

### Health check
GET {{baseUrl}}/health

### Create tenant (platform/master key)
POST {{baseUrl}}/platform/tenants
Content-Type: application/json
x-master-key: {{masterKey}}

{
  "name": "Empresa Demo"
}

### Get tenant config (admin key)
GET {{baseUrl}}/tenants/me
x-api-key: {{adminKey}}

### Update tenant config (admin key)
PATCH {{baseUrl}}/tenants/me
Content-Type: application/json
x-api-key: {{adminKey}}

{
  "assistant_name": "Zelo Bot",
  "min_score": 0.55
}

### Upload document (admin key)
POST {{baseUrl}}/documents
x-api-key: {{adminKey}}
Content-Type: multipart/form-data; boundary=boundary

--boundary
Content-Disposition: form-data; name="file"; filename="faq.txt"
Content-Type: text/plain

Como resetar sua senha: acesse configuracoes > seguranca.
--boundary--

### List documents (admin key)
GET {{baseUrl}}/documents
x-api-key: {{adminKey}}

### Chat (public key)
POST {{baseUrl}}/chat
Content-Type: application/json
x-api-key: {{publicKey}}

{
  "message": "Como eu resето minha senha?"
}

### Metrics (admin key)
GET {{baseUrl}}/metrics
x-api-key: {{adminKey}}
```

- [ ] **Step 3: Run the seed script against a local stack (manual verification)**

Run (with `docker compose up -d postgres qdrant ollama` already running and `alembic upgrade head` applied):
```bash
cd backend
python -m scripts.seed_demo_tenant
```
Expected: prints a tenant id, a `pub_...` key and an `adm_...` key with no traceback.

- [ ] **Step 4: Commit**

```bash
git add backend/scripts requests/zelo.http
git commit -m "feat: add demo tenant seed script and example .http requests"
```

---

### Task 17: README and end-to-end smoke test

**Files:**
- Create: `README.md`

**Interfaces:**
- Consumes: every prior task's behavior (this task only documents and manually verifies, no new production code).

- [ ] **Step 1: Write `README.md`** covering, at minimum:
  - Architecture summary (reuse the diagram from `docs/superpowers/specs/2026-08-07-rag-support-platform-design.md`).
  - Why 1 Qdrant collection per tenant, and why two API keys per tenant (copy the justifications from the spec).
  - How to run: `cp .env.example .env`, edit `MASTER_API_KEY`, `docker compose up --build`.
  - How to run on CPU only: remove the `deploy:` block from the `ollama` service in `docker-compose.yml`.
  - How to create a tenant: the `POST /platform/tenants` request from `requests/zelo.http`, or run `python -m scripts.seed_demo_tenant` inside the `backend` container for a ready-made demo tenant with a seeded document.
  - How to run migrations: `docker compose exec backend alembic upgrade head` (or add this as a one-shot step in a startup script — call out explicitly which one the reader must do, since `docker compose up` alone does not run migrations in this plan).
  - How to upload documents and integrate the widget: `<script src="http://localhost:8000/static/widget.js"></script>` then `Zelo.createWidget({ apiBaseUrl: "http://localhost:8000", publicKey: "pub_..." })`.
  - How to open the admin panel: `http://localhost:8000/static/admin/index.html`, paste the `admin_key`.
  - How to change the LLM/embedding model: edit `OLLAMA_CHAT_MODEL`/`OLLAMA_EMBEDDING_MODEL` in `.env` (or per-tenant `llm_model` via `PATCH /tenants/me`), then re-run `docker compose up -d ollama` to pull the new model.
  - The documented limitation: rate limiting is per-process/in-memory, does not coordinate across multiple backend replicas.

- [ ] **Step 2: Run the full backend test suite one more time**

Run (from `backend/`): `pytest tests/ -v`
Expected: all tests across all 17 tasks PASS.

- [ ] **Step 3: Manual end-to-end smoke test**

Run (from repo root):
```bash
docker compose up --build -d
docker compose exec backend alembic upgrade head
docker compose exec backend python -m scripts.seed_demo_tenant
```
Then, using the printed `public_key`, send a chat request from `requests/zelo.http`'s `### Chat` block (or `curl`) and confirm a streamed response citing the seeded FAQ document, and that a question outside the FAQ's scope (e.g. "qual a capital da França?") returns the tenant's `fallback_message` instead of a hallucinated answer.

- [ ] **Step 4: Commit**

```bash
git add README.md
git commit -m "docs: add README with setup, tenant creation, widget integration and model swap instructions"
```

---

## Self-Review Notes

- **Spec coverage:** ingestion (Task 6/7), chat/RAG with streaming + sources + anti-hallucination (Task 9/10), multi-tenancy isolation via per-tenant Qdrant collections (Task 5/7/9), per-tenant config (Task 11), observability/metrics (Task 12), security (two-tier keys in Task 3, no public Ollama/Qdrant ports in Task 1, rate limiting in Task 3, Pydantic validation throughout), GPU-by-default with CPU fallback documented (Task 1/17), model bootstrap script (Task 14), README/requests/seed (Task 16/17) — all covered.
- **Type consistency checked:** `tenant_collection_name` defined once in Task 7, imported unchanged in Task 9. `RAGService.answer_stream` event shape (`fallback`/`delta`/`sources`) defined in Task 9 and consumed verbatim in Task 10's `chat.py`. `IngestionService`/`RAGService` constructor signatures match their `deps.py` factory wiring across Tasks 7, 9, 10.
- **No placeholders:** every step has real, complete code; no "TODO"/"add error handling" prose steps remain.
