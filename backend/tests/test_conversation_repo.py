from app.models.tenant import build_tenant
from app.repositories.conversation_repo import ConversationRepository
from app.repositories.tenant_repo import TenantRepository
from app.security import generate_api_key


async def test_get_or_create_and_history(db_session):
    tenant = await TenantRepository(db_session).create(
        build_tenant("Acme", generate_api_key("pub"), generate_api_key("adm"))
    )
    repo = ConversationRepository(db_session)

    conversation = await repo.get_or_create(tenant.id, None)
    same_conversation = await repo.get_or_create(tenant.id, conversation.id)
    assert same_conversation.id == conversation.id

    await repo.add_message(conversation.id, "user", "oi", [], 0, False)
    await repo.add_message(conversation.id, "assistant", "ola!", [{"document_id": "d1"}], 120, False)

    history = await repo.get_history(conversation.id)
    assert history == [{"role": "user", "content": "oi"}, {"role": "assistant", "content": "ola!"}]


async def test_get_history_returns_the_most_recent_messages(db_session):
    """Regression test: the window must slide forward as the conversation grows.

    `order_by(created_at).limit(n)` returns the n OLDEST rows, so after ~5 turns
    the context froze permanently on the opening exchange and the LLM never saw
    anything recent — indistinguishable from model quality degradation.
    """
    tenant = await TenantRepository(db_session).create(
        build_tenant("Acme", generate_api_key("pub"), generate_api_key("adm"))
    )
    repo = ConversationRepository(db_session)
    conversation = await repo.get_or_create(tenant.id, None)

    # 8 turns = 16 messages, comfortably more than the 10-message window.
    for turn in range(8):
        await repo.add_message(conversation.id, "user", f"pergunta {turn}", [], 0, False)
        await repo.add_message(conversation.id, "assistant", f"resposta {turn}", [], 10, False)

    history = await repo.get_history(conversation.id, limit=10)

    assert len(history) == 10
    # The newest turn must be present...
    assert history[-2:] == [
        {"role": "user", "content": "pergunta 7"},
        {"role": "assistant", "content": "resposta 7"},
    ]
    # ...the oldest turns must have scrolled out of the window...
    assert {"role": "user", "content": "pergunta 0"} not in history
    assert {"role": "user", "content": "pergunta 2"} not in history
    # ...and what remains is still chronological, not reversed.
    assert history[0] == {"role": "user", "content": "pergunta 3"}
    assert [m["role"] for m in history] == ["user", "assistant"] * 5


async def test_get_history_is_scoped_to_its_conversation(db_session):
    tenant = await TenantRepository(db_session).create(
        build_tenant("Acme", generate_api_key("pub"), generate_api_key("adm"))
    )
    repo = ConversationRepository(db_session)
    first = await repo.get_or_create(tenant.id, None)
    second = await repo.get_or_create(tenant.id, None)

    await repo.add_message(first.id, "user", "da primeira", [], 0, False)
    await repo.add_message(second.id, "user", "da segunda", [], 0, False)

    assert await repo.get_history(first.id) == [{"role": "user", "content": "da primeira"}]
    assert await repo.get_history(second.id) == [{"role": "user", "content": "da segunda"}]
