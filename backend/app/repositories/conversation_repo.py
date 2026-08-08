import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.conversation import Conversation, Message


class ConversationRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_or_create(self, tenant_id: uuid.UUID, conversation_id: uuid.UUID | None) -> Conversation:
        if conversation_id is not None:
            existing = await self.db.get(Conversation, conversation_id)
            if existing is not None and existing.tenant_id == tenant_id:
                return existing
        conversation = Conversation(tenant_id=tenant_id)
        self.db.add(conversation)
        await self.db.commit()
        await self.db.refresh(conversation)
        return conversation

    async def get_history(self, conversation_id: uuid.UUID, limit: int = 10) -> list[dict[str, str]]:
        """Return the MOST RECENT `limit` messages, in chronological order.

        Ordering ascending with a LIMIT takes the *oldest* rows, so the context
        window froze on the conversation's opening exchange after ~5 turns and
        the LLM never saw anything recent. Select descending to get the newest
        window, then reverse it back into chronological order for the prompt.
        `Message.id` is a deterministic tiebreaker for rows sharing a timestamp.
        """
        result = await self.db.execute(
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.created_at.desc(), Message.id.desc())
            .limit(limit)
        )
        recent = list(result.scalars().all())
        recent.reverse()
        return [{"role": m.role, "content": m.content} for m in recent]

    async def add_message(
        self,
        conversation_id: uuid.UUID,
        role: str,
        content: str,
        sources: list,
        latency_ms: int,
        used_fallback: bool,
    ) -> Message:
        message = Message(
            conversation_id=conversation_id,
            role=role,
            content=content,
            sources=sources,
            latency_ms=latency_ms,
            used_fallback=used_fallback,
        )
        self.db.add(message)
        await self.db.commit()
        await self.db.refresh(message)
        return message
