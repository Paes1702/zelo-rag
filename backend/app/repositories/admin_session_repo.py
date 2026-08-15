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
        # Ensure expires_at is timezone-aware for comparison
        expires_at = session.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if expires_at <= datetime.now(timezone.utc):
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

    async def delete_all_for_admin(self, admin_user_id: uuid.UUID) -> None:
        """Revoke every session belonging to this admin.

        Used by both the password-reset flow (a leaked session cookie must
        stop working the moment the password is rotated) and the delete-admin
        flow (deleting an AdminUser row that still has admin_sessions rows
        pointing at it would violate the FK on Postgres — and even where it
        wouldn't, a removed admin's live sessions must not keep working).
        """
        result = await self.db.execute(
            select(AdminSession).where(AdminSession.admin_user_id == admin_user_id)
        )
        for session in result.scalars().all():
            await self.db.delete(session)
        await self.db.commit()
