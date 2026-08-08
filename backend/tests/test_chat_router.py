import uuid

from app.deps import get_rag_service
from app.main import app
from app.models.tenant import build_tenant
from app.repositories.conversation_repo import ConversationRepository
from app.repositories.tenant_repo import TenantRepository
from app.security import generate_api_key


class FakeRAGService:
    async def answer_stream(self, tenant, question, history):
        yield {"type": "delta", "text": "Ol"}
        yield {"type": "delta", "text": "á!"}
        yield {"type": "sources", "sources": [{"document_id": "d1", "title": "Manual", "score": 0.9}]}


async def test_chat_streams_response_and_persists_messages(client, db_session):
    public_key, admin_key = generate_api_key("pub"), generate_api_key("adm")
    await TenantRepository(db_session).create(
        build_tenant("Acme", public_key, admin_key)
    )
    app.dependency_overrides[get_rag_service] = lambda: FakeRAGService()

    response = await client.post("/chat", headers={"x-api-key": public_key}, json={"message": "oi"})

    assert response.status_code == 200
    # The fallback/delta text is streamed as separate SSE "message" events, so it
    # arrives split across chunks ("Ol" then "á!") rather than as one "Olá!" string.
    assert "event: message" in response.text
    assert "data: Ol" in response.text
    assert "data: á!" in response.text
    assert "event: sources" in response.text
    assert 'data: [{"document_id": "d1", "title": "Manual", "score": 0.9}]' in response.text
    assert "event: done" in response.text

    # Extract the persisted conversation id from the final "done" event and verify
    # both the user question and the full assistant answer were persisted.
    done_line = [line for line in response.text.splitlines() if line.startswith("data: ")][-1]
    conversation_id = uuid.UUID(done_line.removeprefix("data: "))

    history = await ConversationRepository(db_session).get_history(conversation_id)
    assert history == [
        {"role": "user", "content": "oi"},
        {"role": "assistant", "content": "Olá!"},
    ]

    app.dependency_overrides.pop(get_rag_service, None)


async def test_chat_rejects_admin_key(client, db_session):
    public_key, admin_key = generate_api_key("pub"), generate_api_key("adm")
    await TenantRepository(db_session).create(
        build_tenant("Acme", public_key, admin_key)
    )
    response = await client.post("/chat", headers={"x-api-key": admin_key}, json={"message": "oi"})
    assert response.status_code == 401


class FakeFailingRAGService:
    async def answer_stream(self, tenant, question, history):
        yield {"type": "delta", "text": "Ol"}
        raise RuntimeError("boom")


async def test_chat_persists_partial_message_when_stream_errors(client, db_session):
    public_key, admin_key = generate_api_key("pub"), generate_api_key("adm")
    tenant = await TenantRepository(db_session).create(
        build_tenant("Acme", public_key, admin_key)
    )
    conversation = await ConversationRepository(db_session).get_or_create(tenant.id, None)
    app.dependency_overrides[get_rag_service] = lambda: FakeFailingRAGService()

    # answer_stream raises after one delta; the endpoint should still persist the
    # user's question and the partial assistant text before the error propagates.
    try:
        await client.post(
            "/chat",
            headers={"x-api-key": public_key},
            json={"message": "oi", "conversation_id": str(conversation.id)},
        )
    except Exception:
        pass

    history = await ConversationRepository(db_session).get_history(conversation.id)
    assert history == [
        {"role": "user", "content": "oi"},
        {"role": "assistant", "content": "Ol"},
    ]

    app.dependency_overrides.pop(get_rag_service, None)


async def test_chat_rejects_empty_message(client, db_session):
    public_key, admin_key = generate_api_key("pub"), generate_api_key("adm")
    await TenantRepository(db_session).create(build_tenant("Acme", public_key, admin_key))

    response = await client.post("/chat", headers={"x-api-key": public_key}, json={"message": "   "[:0]})

    assert response.status_code == 422


async def test_chat_rejects_oversized_message(client, db_session):
    """An unbounded message goes straight into the embedder and the LLM context."""
    public_key, admin_key = generate_api_key("pub"), generate_api_key("adm")
    await TenantRepository(db_session).create(build_tenant("Acme", public_key, admin_key))

    response = await client.post(
        "/chat", headers={"x-api-key": public_key}, json={"message": "a" * 4001}
    )

    assert response.status_code == 422
