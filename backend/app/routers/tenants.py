from fastapi import APIRouter, Depends, HTTPException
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
    updates = payload.model_dump(exclude_unset=True)

    # Per-field bounds cannot catch an invalid *combination*: this is a PATCH, so
    # a lone chunk_overlap can be valid on its own yet break chunk_text's
    # contract against the tenant's existing chunk_size. Validate the merged
    # result, before persisting anything.
    chunk_size = updates.get("chunk_size", tenant.chunk_size)
    chunk_overlap = updates.get("chunk_overlap", tenant.chunk_overlap)
    if chunk_overlap >= chunk_size:
        # 422 as a literal: Starlette renamed its constant for this status code,
        # so referencing either name breaks on the other version.
        raise HTTPException(422, f"chunk_overlap ({chunk_overlap}) must be smaller than chunk_size ({chunk_size})")

    for field, value in updates.items():
        setattr(tenant, field, value)
    tenant = await TenantRepository(db).update(tenant)
    return TenantConfigResponse.model_validate(tenant)
