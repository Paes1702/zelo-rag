import pytest

from tests.fixtures import create_logged_in_tenant


async def test_get_and_update_tenant_config(client, db_session):
    await create_logged_in_tenant(client, db_session)

    get_response = await client.get("/tenants/me")
    assert get_response.status_code == 200
    assert get_response.json()["name"] == "Acme"

    custom_prompt = "Prompt customizado de teste"
    patch1_response = await client.patch("/tenants/me", json={"system_prompt": custom_prompt})
    assert patch1_response.status_code == 200
    assert patch1_response.json()["system_prompt"] == custom_prompt

    patch2_response = await client.patch("/tenants/me", json={"assistant_name": "Zelo Bot", "top_k": 6})
    assert patch2_response.status_code == 200
    body = patch2_response.json()

    assert body["assistant_name"] == "Zelo Bot"
    assert body["top_k"] == 6
    assert body["system_prompt"] == custom_prompt


async def test_get_tenant_config_requires_admin_session(client, db_session):
    await create_logged_in_tenant(client, db_session)
    client.cookies.clear()

    response = await client.get("/tenants/me")
    assert response.status_code == 401


async def test_tenant_config_is_isolated_per_tenant(client, db_session):
    await create_logged_in_tenant(client, db_session, name="Acme", email="dono@acme.com")
    await client.patch("/tenants/me", json={"assistant_name": "Assistente da Acme"})
    client.cookies.clear()

    await create_logged_in_tenant(client, db_session, name="Globex", email="dono@globex.com")
    response = await client.get("/tenants/me")

    assert response.json()["name"] == "Globex"
    assert response.json()["assistant_name"] != "Assistente da Acme"


@pytest.mark.parametrize(
    ("field", "value", "why"),
    [
        ("min_score", -1.0, "negative similarity threshold"),
        ("min_score", 1.5, "above the cosine similarity range"),
        ("chunk_size", 0, "zero chunk size"),
        ("chunk_size", 1_000_000, "absurd chunk size"),
        ("chunk_overlap", -1, "negative overlap"),
        ("chunk_overlap", 999_999, "absurd overlap"),
        ("top_k", 0, "retrieving zero chunks"),
        ("top_k", 10_000, "retrieving the entire collection"),
        ("temperature", -0.5, "negative temperature"),
        ("temperature", 99.0, "temperature far outside the usable range"),
        ("assistant_name", "", "empty assistant name"),
        ("fallback_message", "", "empty fallback message"),
    ],
)
async def test_update_rejects_out_of_range_config(client, db_session, field, value, why):
    await create_logged_in_tenant(client, db_session)

    response = await client.patch("/tenants/me", json={field: value})

    assert response.status_code == 422, f"{why}: {field}={value} was accepted"

    current = await client.get("/tenants/me")
    assert current.json()[field] != value


async def test_update_accepts_values_at_the_bounds(client, db_session):
    await create_logged_in_tenant(client, db_session)

    response = await client.patch(
        "/tenants/me",
        json={"min_score": 0.0, "top_k": 1, "temperature": 0.0, "chunk_size": 100, "chunk_overlap": 0},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["min_score"] == 0.0
    assert body["top_k"] == 1
    assert body["chunk_size"] == 100


async def test_update_rejects_overlap_not_smaller_than_chunk_size(client, db_session):
    await create_logged_in_tenant(client, db_session)

    response = await client.patch("/tenants/me", json={"chunk_size": 500, "chunk_overlap": 500})
    assert response.status_code == 422

    response = await client.patch("/tenants/me", json={"chunk_overlap": 900})
    assert response.status_code == 422

    current = await client.get("/tenants/me")
    assert current.json()["chunk_overlap"] == 100
    assert current.json()["chunk_size"] == 800


async def test_bot_scope_defaults_to_empty_and_is_configurable(client, db_session):
    await create_logged_in_tenant(client, db_session)

    default = await client.get("/tenants/me")
    assert default.json()["bot_scope"] == ""

    updated = await client.patch("/tenants/me", json={"bot_scope": "Suporte sobre Pix: como funciona, limites, golpes."})
    assert updated.status_code == 200
    assert updated.json()["bot_scope"] == "Suporte sobre Pix: como funciona, limites, golpes."


async def test_update_rejects_overlap_more_than_half_chunk_size(client, db_session):
    await create_logged_in_tenant(client, db_session)

    response = await client.patch("/tenants/me", json={"chunk_size": 100, "chunk_overlap": 99})
    assert response.status_code == 422, response.text

    current = await client.get("/tenants/me")
    assert current.json()["chunk_size"] == 800
    assert current.json()["chunk_overlap"] == 100

    response = await client.patch("/tenants/me", json={"chunk_size": 800, "chunk_overlap": 100})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["chunk_size"] == 800
    assert body["chunk_overlap"] == 100
