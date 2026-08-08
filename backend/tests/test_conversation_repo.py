from app.models.tenant import Tenant
from app.repositories.conversation_repo import ConversationRepository
from app.repositories.tenant_repo import TenantRepository
from app.security import generate_api_key, hash_key


async def test_get_or_create_and_history(db_session):
    tenant = await TenantRepository(db_session).create(
        Tenant(
            name="Acme",
            public_key_hash=hash_key(generate_api_key("pub")),
            admin_key_hash=hash_key(generate_api_key("adm")),
        )
    )
    repo = ConversationRepository(db_session)

    conversation = await repo.get_or_create(tenant.id, None)
    same_conversation = await repo.get_or_create(tenant.id, conversation.id)
    assert same_conversation.id == conversation.id

    await repo.add_message(conversation.id, "user", "oi", [], 0, False)
    await repo.add_message(conversation.id, "assistant", "ola!", [{"document_id": "d1"}], 120, False)

    history = await repo.get_history(conversation.id)
    assert history == [{"role": "user", "content": "oi"}, {"role": "assistant", "content": "ola!"}]
