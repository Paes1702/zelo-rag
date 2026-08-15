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
