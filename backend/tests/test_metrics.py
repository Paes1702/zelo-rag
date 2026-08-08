from app.models.tenant import Tenant
from app.repositories.conversation_repo import ConversationRepository
from app.repositories.tenant_repo import TenantRepository
from app.security import generate_api_key, hash_key


async def test_metrics_summary(client, db_session):
    public_key, admin_key = generate_api_key("pub"), generate_api_key("adm")
    tenant = await TenantRepository(db_session).create(
        Tenant(name="Acme", public_key_hash=hash_key(public_key), admin_key_hash=hash_key(admin_key))
    )
    conv_repo = ConversationRepository(db_session)
    conversation = await conv_repo.get_or_create(tenant.id, None)
    await conv_repo.add_message(conversation.id, "user", "oi", [], 0, False)
    await conv_repo.add_message(conversation.id, "assistant", "ola", [], 100, False)
    conversation2 = await conv_repo.get_or_create(tenant.id, None)
    await conv_repo.add_message(conversation2.id, "user", "?", [], 0, False)
    await conv_repo.add_message(conversation2.id, "assistant", "fallback", [], 50, True)

    response = await client.get("/metrics", headers={"x-api-key": admin_key})

    assert response.status_code == 200
    body = response.json()
    assert body["conversations"] == 2
    assert body["messages"] == 2
    assert body["fallback_rate"] == 0.5
    assert body["avg_latency_ms"] == 75.0


async def test_metrics_summary_excludes_other_tenants(client, db_session):
    tenant_repo = TenantRepository(db_session)
    conv_repo = ConversationRepository(db_session)

    public_key, admin_key = generate_api_key("pub"), generate_api_key("adm")
    tenant = await tenant_repo.create(
        Tenant(name="Acme", public_key_hash=hash_key(public_key), admin_key_hash=hash_key(admin_key))
    )
    conversation = await conv_repo.get_or_create(tenant.id, None)
    await conv_repo.add_message(conversation.id, "user", "oi", [], 0, False)
    await conv_repo.add_message(conversation.id, "assistant", "ola", [], 100, False)
    conversation2 = await conv_repo.get_or_create(tenant.id, None)
    await conv_repo.add_message(conversation2.id, "user", "?", [], 0, False)
    await conv_repo.add_message(conversation2.id, "assistant", "fallback", [], 50, True)

    other_public_key, other_admin_key = generate_api_key("pub"), generate_api_key("adm")
    other_tenant = await tenant_repo.create(
        Tenant(
            name="Globex",
            public_key_hash=hash_key(other_public_key),
            admin_key_hash=hash_key(other_admin_key),
        )
    )
    other_conversation = await conv_repo.get_or_create(other_tenant.id, None)
    await conv_repo.add_message(other_conversation.id, "user", "oi", [], 0, False)
    # Deliberately different latency/fallback values so a leak would visibly change the numbers.
    await conv_repo.add_message(other_conversation.id, "assistant", "ola", [], 9000, True)

    response = await client.get("/metrics", headers={"x-api-key": admin_key})

    assert response.status_code == 200
    body = response.json()
    assert body["conversations"] == 2
    assert body["messages"] == 2
    assert body["fallback_rate"] == 0.5
    assert body["avg_latency_ms"] == 75.0
