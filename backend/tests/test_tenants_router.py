import pytest

from app.config import settings
from app.models.tenant import build_tenant
from app.repositories.tenant_repo import TenantRepository
from app.security import generate_api_key


async def test_get_and_update_tenant_config(client, db_session):
    public_key, admin_key = generate_api_key("pub"), generate_api_key("adm")
    await TenantRepository(db_session).create(
        build_tenant("Acme", public_key, admin_key)
    )

    get_response = await client.get("/tenants/me", headers={"x-api-key": admin_key})
    assert get_response.status_code == 200
    assert get_response.json()["name"] == "Acme"

    # PATCH 1: Set system_prompt to custom, non-default value
    custom_prompt = "Prompt customizado de teste"
    patch1_response = await client.patch(
        "/tenants/me",
        headers={"x-api-key": admin_key},
        json={"system_prompt": custom_prompt}
    )
    assert patch1_response.status_code == 200
    assert patch1_response.json()["system_prompt"] == custom_prompt

    # PATCH 2: Update different fields (assistant_name, top_k)
    # If exclude_unset=True is removed, this PATCH would reset system_prompt to default
    patch2_response = await client.patch(
        "/tenants/me",
        headers={"x-api-key": admin_key},
        json={"assistant_name": "Zelo Bot", "top_k": 6}
    )
    assert patch2_response.status_code == 200
    body = patch2_response.json()

    # Verify PATCH 2's fields were updated
    assert body["assistant_name"] == "Zelo Bot"
    assert body["top_k"] == 6

    # Verify system_prompt (from PATCH 1) retained its custom value - catches if exclude_unset=True is removed
    assert body["system_prompt"] == custom_prompt


async def test_get_tenant_config_rejects_public_key(client, db_session):
    public_key, admin_key = generate_api_key("pub"), generate_api_key("adm")
    await TenantRepository(db_session).create(
        build_tenant("Acme", public_key, admin_key)
    )
    response = await client.get("/tenants/me", headers={"x-api-key": public_key})
    assert response.status_code == 401


async def _tenant_with_admin_key(db_session) -> str:
    public_key, admin_key = generate_api_key("pub"), generate_api_key("adm")
    await TenantRepository(db_session).create(build_tenant("Acme", public_key, admin_key))
    return admin_key


@pytest.mark.parametrize(
    ("field", "value", "why"),
    [
        # A negative threshold makes every retrieved chunk "pass", silently
        # disabling the anti-hallucination fallback entirely.
        ("min_score", -1.0, "negative similarity threshold"),
        ("min_score", 1.5, "above the cosine similarity range"),
        # chunk_text advances by (chunk_size - chunk_overlap): a tiny step size
        # yields ~one chunk per byte of the document.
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
    admin_key = await _tenant_with_admin_key(db_session)

    response = await client.patch("/tenants/me", headers={"x-api-key": admin_key}, json={field: value})

    assert response.status_code == 422, f"{why}: {field}={value} was accepted"

    # And the stored config is untouched.
    current = await client.get("/tenants/me", headers={"x-api-key": admin_key})
    assert current.json()[field] != value


async def test_update_accepts_values_at_the_bounds(client, db_session):
    admin_key = await _tenant_with_admin_key(db_session)

    response = await client.patch(
        "/tenants/me",
        headers={"x-api-key": admin_key},
        json={"min_score": 0.0, "top_k": 1, "temperature": 0.0, "chunk_size": 100, "chunk_overlap": 0},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["min_score"] == 0.0
    assert body["top_k"] == 1
    assert body["chunk_size"] == 100


async def test_update_rejects_overlap_not_smaller_than_chunk_size(client, db_session):
    """Each field can be individually in range yet the pair still invalid."""
    admin_key = await _tenant_with_admin_key(db_session)

    response = await client.patch(
        "/tenants/me",
        headers={"x-api-key": admin_key},
        json={"chunk_size": 500, "chunk_overlap": 500},
    )
    assert response.status_code == 422

    # Also caught when only one side of the pair is being patched, against the
    # tenant's existing value for the other.
    response = await client.patch(
        "/tenants/me",
        headers={"x-api-key": admin_key},
        json={"chunk_overlap": 900},  # default chunk_size is 800
    )
    assert response.status_code == 422

    current = await client.get("/tenants/me", headers={"x-api-key": admin_key})
    assert current.json()["chunk_overlap"] == 100
    assert current.json()["chunk_size"] == 800


async def test_update_rejects_overlap_more_than_half_chunk_size(client, db_session):
    """chunk_overlap must be < chunk_size AND <= half of it.

    chunk_text advances by (chunk_size - chunk_overlap) per iteration, so an
    overlap merely "smaller than" chunk_size (e.g. 100/99) still produces
    near-degenerate, ~1-char-per-iteration chunking - synchronous,
    event-loop-blocking work that scales with document size and can OOM the
    shared backend process. Only allowing overlap up to half of chunk_size
    guarantees each iteration advances by at least half of chunk_size.
    """
    admin_key = await _tenant_with_admin_key(db_session)

    response = await client.patch(
        "/tenants/me",
        headers={"x-api-key": admin_key},
        json={"chunk_size": 100, "chunk_overlap": 99},
    )
    assert response.status_code == 422, response.text

    # The stored config is untouched.
    current = await client.get("/tenants/me", headers={"x-api-key": admin_key})
    assert current.json()["chunk_size"] == 800
    assert current.json()["chunk_overlap"] == 100

    # A legitimate ratio (overlap at exactly half of chunk_size) still succeeds.
    response = await client.patch(
        "/tenants/me",
        headers={"x-api-key": admin_key},
        json={"chunk_size": 800, "chunk_overlap": 100},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["chunk_size"] == 800
    assert body["chunk_overlap"] == 100


async def test_create_tenant_rejects_blank_name(client):
    response = await client.post(
        "/platform/tenants",
        json={"name": ""},
        headers={"x-master-key": settings.master_api_key},
    )
    assert response.status_code == 422
