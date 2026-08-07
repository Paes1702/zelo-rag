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
