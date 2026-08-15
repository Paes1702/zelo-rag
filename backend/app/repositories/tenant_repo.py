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
