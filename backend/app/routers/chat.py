import json
import time

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sse_starlette.sse import EventSourceResponse

from app.db import get_db
from app.deps import get_rag_service, get_tenant_by_public_key
from app.repositories.conversation_repo import ConversationRepository
from app.schemas.chat import ChatRequest
from app.services.rag_service import RAGService

router = APIRouter(tags=["chat"])


@router.post("/chat")
async def chat(
    payload: ChatRequest,
    tenant=Depends(get_tenant_by_public_key),
    db: AsyncSession = Depends(get_db),
    rag_service: RAGService = Depends(get_rag_service),
):
    conversation_repo = ConversationRepository(db)
    conversation = await conversation_repo.get_or_create(tenant.id, payload.conversation_id)
    history = await conversation_repo.get_history(conversation.id)

    async def event_generator():
        start = time.perf_counter()
        full_text = ""
        used_fallback = False
        sources_payload: list[dict] = []
        error: Exception | None = None

        try:
            async for event in rag_service.answer_stream(tenant, payload.message, history):
                if event["type"] == "fallback":
                    used_fallback = True
                    full_text = event["text"]
                    yield {"event": "message", "data": event["text"]}
                elif event["type"] == "delta":
                    full_text += event["text"]
                    yield {"event": "message", "data": event["text"]}
                elif event["type"] == "sources":
                    sources_payload = event["sources"]
                    yield {"event": "sources", "data": json.dumps(sources_payload)}
        except Exception as exc:  # noqa: BLE001 - persist partial progress before propagating
            error = exc

        # Always persist what we have so far, even if answer_stream raised mid-stream:
        # the visitor's question and any partial answer should never be silently lost.
        latency_ms = int((time.perf_counter() - start) * 1000)
        await conversation_repo.add_message(conversation.id, "user", payload.message, [], 0, False)
        await conversation_repo.add_message(
            conversation.id, "assistant", full_text, sources_payload, latency_ms, used_fallback
        )

        if error is not None:
            raise error

        yield {"event": "done", "data": str(conversation.id)}

    return EventSourceResponse(event_generator())
