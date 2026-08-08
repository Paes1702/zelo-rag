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
