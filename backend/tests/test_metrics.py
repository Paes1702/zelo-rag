from app.models.tenant import build_tenant
from app.repositories.conversation_repo import ConversationRepository
from app.repositories.tenant_repo import TenantRepository
from app.security import generate_api_key


async def test_metrics_summary(client, db_session):
    public_key, admin_key = generate_api_key("pub"), generate_api_key("adm")
    tenant = await TenantRepository(db_session).create(
        build_tenant("Acme", public_key, admin_key)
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
        build_tenant("Acme", public_key, admin_key)
    )
    conversation = await conv_repo.get_or_create(tenant.id, None)
    await conv_repo.add_message(conversation.id, "user", "oi", [], 0, False)
    await conv_repo.add_message(conversation.id, "assistant", "ola", [], 100, False)
    conversation2 = await conv_repo.get_or_create(tenant.id, None)
    await conv_repo.add_message(conversation2.id, "user", "?", [], 0, False)
    await conv_repo.add_message(conversation2.id, "assistant", "fallback", [], 50, True)

    other_public_key, other_admin_key = generate_api_key("pub"), generate_api_key("adm")
    other_tenant = await tenant_repo.create(
        build_tenant("Globex", other_public_key, other_admin_key)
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


async def test_metrics_rejects_public_key(client, db_session):
    """/metrics exposes conversation volume and fallback rate — admin-only.

    Every other admin router had this test; metrics was the gap.
    """
    public_key, admin_key = generate_api_key("pub"), generate_api_key("adm")
    await TenantRepository(db_session).create(build_tenant("Acme", public_key, admin_key))

    response = await client.get("/metrics", headers={"x-api-key": public_key})

    assert response.status_code == 401


async def test_metrics_rejects_unknown_key(client, db_session):
    public_key, admin_key = generate_api_key("pub"), generate_api_key("adm")
    await TenantRepository(db_session).create(build_tenant("Acme", public_key, admin_key))

    response = await client.get("/metrics", headers={"x-api-key": "adm_nao-existe"})

    assert response.status_code == 401


async def test_metrics_requires_an_api_key(client):
    response = await client.get("/metrics")

    assert response.status_code == 422  # missing required header


async def test_metrics_rejects_another_tenants_admin_key_data(client, db_session):
    """A valid admin key must only ever see its own tenant's metrics."""
    tenant_repo = TenantRepository(db_session)
    conv_repo = ConversationRepository(db_session)

    _acme_public, acme_admin = generate_api_key("pub"), generate_api_key("adm")
    acme = await tenant_repo.create(build_tenant("Acme", _acme_public, acme_admin))
    _globex_public, globex_admin = generate_api_key("pub"), generate_api_key("adm")
    await tenant_repo.create(build_tenant("Globex", _globex_public, globex_admin))

    conversation = await conv_repo.get_or_create(acme.id, None)
    await conv_repo.add_message(conversation.id, "assistant", "ola", [], 100, False)

    globex_view = await client.get("/metrics", headers={"x-api-key": globex_admin})

    assert globex_view.status_code == 200
    assert globex_view.json() == {
        "conversations": 0,
        "messages": 0,
        "fallback_rate": 0.0,
        "avg_latency_ms": 0.0,
    }
