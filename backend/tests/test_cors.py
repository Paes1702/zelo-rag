"""The embeddable widget runs on the tenant's own site, so every request it makes
is cross-origin. Without CORS the preflight is rejected and the widget is dead."""

from app.models.tenant import build_tenant
from app.repositories.tenant_repo import TenantRepository
from app.security import generate_api_key

WIDGET_ORIGIN = "https://cliente.exemplo.com.br"


async def test_chat_preflight_is_allowed_cross_origin(client):
    response = await client.request(
        "OPTIONS",
        "/chat",
        headers={
            "origin": WIDGET_ORIGIN,
            "access-control-request-method": "POST",
            # The two headers widget.js actually sends — both are non-simple and
            # so must be explicitly allowed for the preflight to pass.
            "access-control-request-headers": "content-type,x-api-key",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "*"
    allowed_headers = response.headers["access-control-allow-headers"].lower()
    assert "x-api-key" in allowed_headers
    assert "content-type" in allowed_headers
    assert "POST" in response.headers["access-control-allow-methods"]


async def test_chat_response_carries_cors_header(client, db_session):
    public_key, admin_key = generate_api_key("pub"), generate_api_key("adm")
    await TenantRepository(db_session).create(build_tenant("Acme", public_key, admin_key))

    # Even a rejected request must carry the CORS header, otherwise the browser
    # hides the real status code from the widget and reports an opaque failure.
    response = await client.post(
        "/chat",
        headers={"origin": WIDGET_ORIGIN, "x-api-key": "pub_wrong"},
        json={"message": "oi"},
    )

    assert response.status_code == 401
    assert response.headers["access-control-allow-origin"] == "*"


async def test_admin_preflight_allows_delete_and_patch(client):
    for method, path in (("DELETE", "/documents/x"), ("PATCH", "/tenants/me")):
        response = await client.request(
            "OPTIONS",
            path,
            headers={
                "origin": WIDGET_ORIGIN,
                "access-control-request-method": method,
                "access-control-request-headers": "x-api-key",
            },
        )
        assert response.status_code == 200, method
        assert method in response.headers["access-control-allow-methods"]


async def test_cors_does_not_allow_credentials(client):
    """Wildcard origin is only safe because ambient credentials are never allowed."""
    response = await client.request(
        "OPTIONS",
        "/chat",
        headers={"origin": WIDGET_ORIGIN, "access-control-request-method": "POST"},
    )
    assert "access-control-allow-credentials" not in response.headers
