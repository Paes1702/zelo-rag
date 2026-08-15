from app.repositories.conversation_repo import ConversationRepository
from tests.fixtures import create_logged_in_tenant


async def test_metrics_summary(client, db_session):
    tenant, _admin = await create_logged_in_tenant(client, db_session)
    conv_repo = ConversationRepository(db_session)
    conversation = await conv_repo.get_or_create(tenant.id, None)
    await conv_repo.add_message(conversation.id, "user", "oi", [], 0, False)
    await conv_repo.add_message(conversation.id, "assistant", "ola", [], 100, False)
    conversation2 = await conv_repo.get_or_create(tenant.id, None)
    await conv_repo.add_message(conversation2.id, "user", "?", [], 0, False)
    await conv_repo.add_message(conversation2.id, "assistant", "fallback", [], 50, True)

    response = await client.get("/metrics")

    assert response.status_code == 200
    body = response.json()
    assert body["conversations"] == 2
    assert body["messages"] == 2
    assert body["fallback_rate"] == 0.5
    assert body["avg_latency_ms"] == 75.0


async def test_metrics_requires_admin_session(client):
    response = await client.get("/metrics")
    assert response.status_code == 401


async def test_metrics_are_isolated_per_tenant(client, db_session):
    """A valid session must only ever see its own tenant's metrics."""
    acme, _acme_admin = await create_logged_in_tenant(client, db_session, name="Acme", email="dono@acme.com")
    conv_repo = ConversationRepository(db_session)
    conversation = await conv_repo.get_or_create(acme.id, None)
    await conv_repo.add_message(conversation.id, "assistant", "ola", [], 100, False)

    client.cookies.clear()
    await create_logged_in_tenant(client, db_session, name="Globex", email="dono@globex.com")

    globex_view = await client.get("/metrics")

    assert globex_view.status_code == 200
    assert globex_view.json() == {
        "conversations": 0,
        "messages": 0,
        "fallback_rate": 0.0,
        "avg_latency_ms": 0.0,
    }
