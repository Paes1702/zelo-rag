from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.deps import get_current_tenant_from_session
from app.repositories.tenant_repo import TenantRepository
from app.schemas.tenant import TenantConfigResponse, TenantConfigUpdate, TenantPublicKeyResponse
from app.security import generate_api_key, hash_key, lookup_hash

router = APIRouter(prefix="/tenants", tags=["tenants"])


@router.get("/me", response_model=TenantConfigResponse)
async def get_my_tenant(tenant=Depends(get_current_tenant_from_session)):
    return TenantConfigResponse.model_validate(tenant)


@router.post("/me/rotate-public-key", response_model=TenantPublicKeyResponse)
async def rotate_public_key(
    tenant=Depends(get_current_tenant_from_session),
    db: AsyncSession = Depends(get_db),
):
    # public_key is only ever stored hashed (mirrors admin passwords), so
    # there is no "look up the existing key" endpoint to build instead — an
    # admin who never saved it at tenant-creation time has no way to recover
    # it. Rotating (old key stops working immediately) is the same tradeoff
    # every hashed-API-key product makes for a lost/forgotten key.
    new_key = generate_api_key("pub")
    tenant.public_key_hash = hash_key(new_key)
    tenant.public_key_lookup = lookup_hash(new_key)
    await TenantRepository(db).update(tenant)
    return TenantPublicKeyResponse(public_key=new_key)


@router.patch("/me", response_model=TenantConfigResponse)
async def update_my_tenant(
    payload: TenantConfigUpdate,
    tenant=Depends(get_current_tenant_from_session),
    db: AsyncSession = Depends(get_db),
):
    updates = payload.model_dump(exclude_unset=True)

    # Per-field bounds cannot catch an invalid *combination*: this is a PATCH, so
    # a lone chunk_overlap can be valid on its own yet break chunk_text's
    # contract against the tenant's existing chunk_size. Validate the merged
    # result, before persisting anything.
    #
    # A loose "just smaller than" check (chunk_overlap < chunk_size) still lets
    # e.g. chunk_size=100, chunk_overlap=99 through: chunk_text only advances
    # (chunk_size - chunk_overlap) per iteration, so that's ~1 char/iteration —
    # near-degenerate chunking that can block the event loop for tens of
    # seconds (or OOM the shared process) on a single upload. Require the
    # overlap to be at most half the chunk size, so every iteration advances by
    # at least half of chunk_size.
    chunk_size = updates.get("chunk_size", tenant.chunk_size)
    chunk_overlap = updates.get("chunk_overlap", tenant.chunk_overlap)
    if chunk_overlap > chunk_size // 2:
        # 422 as a literal: Starlette renamed its constant for this status code,
        # so referencing either name breaks on the other version.
        raise HTTPException(
            422,
            f"chunk_overlap ({chunk_overlap}) must be at most half of chunk_size ({chunk_size})",
        )

    for field, value in updates.items():
        setattr(tenant, field, value)
    tenant = await TenantRepository(db).update(tenant)
    return TenantConfigResponse.model_validate(tenant)
