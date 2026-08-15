from datetime import datetime, timedelta, timezone

from app.repositories.admin_session_repo import AdminSessionRepository
from app.security import generate_session_token, hash_key, verify_key
from tests.fixtures import create_logged_in_tenant


async def test_admin_password_is_never_stored_in_plaintext(client, db_session):
    from sqlalchemy import select

    from app.models.admin_user import AdminUser

    await create_logged_in_tenant(client, db_session, password="senha-secreta-123")

    row = (await db_session.execute(select(AdminUser))).scalar_one()
    assert "senha-secreta-123" not in row.password_hash
    assert row.password_hash.startswith("$argon2")


async def test_admin_endpoints_reject_expired_session(client, db_session):
    await create_logged_in_tenant(client, db_session)
    token = client.cookies["zelo_session"]

    already_expired = datetime.now(timezone.utc) - timedelta(seconds=1)
    await AdminSessionRepository(db_session).touch(token, already_expired)

    response = await client.get("/tenants/me")
    assert response.status_code == 401


async def test_logged_out_session_cannot_be_replayed(client, db_session):
    await create_logged_in_tenant(client, db_session)
    token = client.cookies["zelo_session"]

    await client.post("/admin/logout")

    # Re-attach the old cookie value manually (simulates an attacker who
    # captured the cookie before logout) — it must still be rejected.
    client.cookies.set("zelo_session", token)
    response = await client.get("/tenants/me")
    assert response.status_code == 401


async def test_a_random_guessed_session_token_never_authenticates(client, db_session):
    await create_logged_in_tenant(client, db_session)
    client.cookies.set("zelo_session", generate_session_token())

    response = await client.get("/tenants/me")
    assert response.status_code == 401


async def test_admin_cannot_access_another_tenants_document_by_guessing_its_id(client, db_session):
    """Same intent as test_documents_are_isolated_per_tenant, kept here too as
    part of the dedicated security sweep."""
    import io

    from app.deps import get_ingestion_service
    from app.main import app
    from app.providers.vectorstore.qdrant_store import QdrantVectorStore
    from app.services.ingestion_service import EMBEDDING_DIM, IngestionService
    from qdrant_client import AsyncQdrantClient

    class FakeEmbeddingProvider:
        async def embed(self, texts):
            return [[0.1] * EMBEDDING_DIM for _ in texts]

    app.dependency_overrides[get_ingestion_service] = lambda: IngestionService(
        FakeEmbeddingProvider(), QdrantVectorStore(url="unused", client=AsyncQdrantClient(location=":memory:"))
    )
    try:
        await create_logged_in_tenant(client, db_session, name="Acme", email="dono@acme.com")
        uploaded = await client.post(
            "/documents", files={"file": ("acme.txt", io.BytesIO(b"segredo da acme"), "text/plain")}
        )
        acme_document_id = uploaded.json()["id"]

        client.cookies.clear()
        await create_logged_in_tenant(client, db_session, name="Globex", email="dono@globex.com")

        response = await client.post(f"/documents/{acme_document_id}/reindex", files={"file": ("x.txt", io.BytesIO(b"x"), "text/plain")})
        assert response.status_code == 404
    finally:
        app.dependency_overrides.pop(get_ingestion_service, None)


async def test_password_hashing_uses_argon2_and_verifies_correctly():
    hashed = hash_key("senha-de-teste-123")
    assert hashed.startswith("$argon2")
    assert verify_key("senha-de-teste-123", hashed) is True
    assert verify_key("senha-errada", hashed) is False


async def test_session_lookup_column_is_a_deterministic_digest_not_the_raw_token():
    from app.security import lookup_hash

    token = generate_session_token()
    assert lookup_hash(token) == lookup_hash(token)
    assert lookup_hash(token) != token
    assert len(lookup_hash(token)) == 64
