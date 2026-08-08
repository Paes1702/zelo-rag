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
