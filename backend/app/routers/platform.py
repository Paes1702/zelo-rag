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
