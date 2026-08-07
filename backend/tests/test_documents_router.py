import io

from qdrant_client import AsyncQdrantClient

from app.deps import get_ingestion_service
from app.main import app
from app.models.tenant import Tenant
from app.providers.vectorstore.qdrant_store import QdrantVectorStore
from app.repositories.tenant_repo import TenantRepository
from app.security import generate_api_key, hash_key
from app.services.ingestion_service import EMBEDDING_DIM, IngestionService


class FakeEmbeddingProvider:
    async def embed(self, texts: list[str]) -> list[list[float]]:
        # Vectors must match EMBEDDING_DIM (768) — the in-memory Qdrant client
        # created by ensure_collection() enforces the collection's declared
        # vector size, so a mismatched fake dimension raises a ValueError.
        return [[0.1] * EMBEDDING_DIM for _ in texts]


async def _create_tenant(db_session) -> tuple[Tenant, str, str]:
    public_key, admin_key = generate_api_key("pub"), generate_api_key("adm")
    tenant = await TenantRepository(db_session).create(
        Tenant(name="Acme", public_key_hash=hash_key(public_key), admin_key_hash=hash_key(admin_key))
    )
    return tenant, public_key, admin_key


async def test_upload_list_and_delete_document(client, db_session):
    tenant, _public_key, admin_key = await _create_tenant(db_session)

    fake_vector_store = QdrantVectorStore(url="unused", client=AsyncQdrantClient(location=":memory:"))
    app.dependency_overrides[get_ingestion_service] = lambda: IngestionService(
        FakeEmbeddingProvider(), fake_vector_store
    )

    upload_response = await client.post(
        "/documents",
        headers={"x-api-key": admin_key},
        files={"file": ("manual.txt", io.BytesIO(b"Como resetar sua senha: acesse configuracoes."), "text/plain")},
    )
    assert upload_response.status_code == 200
    body = upload_response.json()
    assert body["status"] == "ready"
    assert body["chunks_indexed"] >= 1

    list_response = await client.get("/documents", headers={"x-api-key": admin_key})
    assert list_response.status_code == 200
    assert len(list_response.json()) == 1

    delete_response = await client.delete(f"/documents/{body['id']}", headers={"x-api-key": admin_key})
    assert delete_response.status_code == 204

    list_after_delete = await client.get("/documents", headers={"x-api-key": admin_key})
    assert list_after_delete.json() == []

    app.dependency_overrides.pop(get_ingestion_service, None)


async def test_upload_document_rejects_public_key(client, db_session):
    _tenant, public_key, _admin_key = await _create_tenant(db_session)

    response = await client.post(
        "/documents",
        headers={"x-api-key": public_key},
        files={"file": ("manual.txt", io.BytesIO(b"conteudo"), "text/plain")},
    )
    assert response.status_code == 401
