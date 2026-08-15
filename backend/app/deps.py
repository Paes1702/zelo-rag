import hmac
from datetime import datetime, timedelta, timezone

from fastapi import Cookie, Depends, Header, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db import get_db
from app.models.admin_user import AdminUser
from app.models.tenant import Tenant
from app.rate_limit import rate_limiter
from app.repositories.admin_session_repo import AdminSessionRepository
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
    # Constant-time comparison: the master key is the platform's
    # highest-privilege credential, so a plain `!=` would leak a timing
    # side-channel on it, same rationale as `security.keys_match`.
    if not hmac.compare_digest(x_master_key, settings.master_api_key):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid master key")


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


from app.providers.factory import get_embedding_provider, get_llm_provider, get_vector_store
from app.services.ingestion_service import IngestionService


def get_ingestion_service(
    embeddings=Depends(get_embedding_provider),
    vector_store=Depends(get_vector_store),
) -> IngestionService:
    return IngestionService(embeddings, vector_store)


from app.services.rag_service import RAGService


def get_rag_service(
    llm=Depends(get_llm_provider),
    embeddings=Depends(get_embedding_provider),
    vector_store=Depends(get_vector_store),
) -> RAGService:
    return RAGService(llm, embeddings, vector_store)
