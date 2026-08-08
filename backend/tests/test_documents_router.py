import io
import uuid

import pytest
from fastapi import HTTPException
from qdrant_client import AsyncQdrantClient

from app.deps import get_ingestion_service
from app.main import app
from app.models.tenant import Tenant, build_tenant
from app.providers.vectorstore.qdrant_store import QdrantVectorStore
from app.repositories.document_repo import DocumentRepository
from app.repositories.tenant_repo import TenantRepository
from app.routers.documents import MAX_UPLOAD_BYTES, _check_upload_size
from app.security import generate_api_key
from app.services.ingestion_service import EMBEDDING_DIM, IngestionService
from tests.fixtures import DOCX_CONTENT_TYPE, PDF_CONTENT_TYPE, make_docx, make_pdf


class FakeEmbeddingProvider:
    async def embed(self, texts: list[str]) -> list[list[float]]:
        # Vectors must match EMBEDDING_DIM (768) — the in-memory Qdrant client
        # created by ensure_collection() enforces the collection's declared
        # vector size, so a mismatched fake dimension raises a ValueError.
        return [[0.1] * EMBEDDING_DIM for _ in texts]


async def _create_tenant(db_session) -> tuple[Tenant, str, str]:
    public_key, admin_key = generate_api_key("pub"), generate_api_key("adm")
    tenant = await TenantRepository(db_session).create(
        build_tenant("Acme", public_key, admin_key)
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


async def test_reindex_document_with_unsupported_content_type_returns_400(client, db_session):
    tenant, _public_key, admin_key = await _create_tenant(db_session)

    fake_vector_store = QdrantVectorStore(url="unused", client=AsyncQdrantClient(location=":memory:"))
    app.dependency_overrides[get_ingestion_service] = lambda: IngestionService(
        FakeEmbeddingProvider(), fake_vector_store
    )

    # Upload a valid document first, so this exercises reindexing an existing,
    # already-indexed document rather than a first-time ingestion.
    upload_response = await client.post(
        "/documents",
        headers={"x-api-key": admin_key},
        files={"file": ("manual.txt", io.BytesIO(b"Conteudo valido para indexacao inicial."), "text/plain")},
    )
    assert upload_response.status_code == 200
    document_id = upload_response.json()["id"]

    # Simulate the document's stored content_type becoming one extract_text()
    # cannot handle (e.g. drifted metadata) — reindex() re-extracts using
    # document.content_type, not the newly-uploaded file's declared type.
    repo = DocumentRepository(db_session)
    document = await repo.get_by_id(uuid.UUID(document_id))
    document.content_type = "application/octet-stream"
    await db_session.commit()

    reindex_response = await client.post(
        f"/documents/{document_id}/reindex",
        headers={"x-api-key": admin_key},
        files={"file": ("broken.bin", io.BytesIO(b"binary data"), "application/octet-stream")},
    )
    assert reindex_response.status_code == 400

    list_response = await client.get("/documents", headers={"x-api-key": admin_key})
    statuses_by_id = {d["id"]: d["status"] for d in list_response.json()}
    assert statuses_by_id[document_id] == "failed"

    app.dependency_overrides.pop(get_ingestion_service, None)


def _override_ingestion() -> None:
    store = QdrantVectorStore(url="unused", client=AsyncQdrantClient(location=":memory:"))
    app.dependency_overrides[get_ingestion_service] = lambda: IngestionService(FakeEmbeddingProvider(), store)


async def test_upload_real_pdf_is_extracted_and_indexed(client, db_session):
    _tenant, _public_key, admin_key = await _create_tenant(db_session)
    _override_ingestion()
    try:
        response = await client.post(
            "/documents",
            headers={"x-api-key": admin_key},
            files={"file": ("manual.pdf", io.BytesIO(make_pdf("Como resetar sua senha")), PDF_CONTENT_TYPE)},
        )
    finally:
        app.dependency_overrides.pop(get_ingestion_service, None)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "ready"
    assert body["chunks_indexed"] >= 1


async def test_upload_real_docx_is_extracted_and_indexed(client, db_session):
    _tenant, _public_key, admin_key = await _create_tenant(db_session)
    _override_ingestion()
    try:
        response = await client.post(
            "/documents",
            headers={"x-api-key": admin_key},
            files={"file": ("manual.docx", io.BytesIO(make_docx("Horario de atendimento")), DOCX_CONTENT_TYPE)},
        )
    finally:
        app.dependency_overrides.pop(get_ingestion_service, None)

    assert response.status_code == 200, response.text
    assert response.json()["chunks_indexed"] >= 1


async def test_corrupt_pdf_upload_fails_cleanly_instead_of_500(client, db_session):
    """pypdf raises PdfReadError, which is not a ValueError.

    Before the fix this escaped as an uncaught 500 and left the document row at
    status="processing" forever — invisible, unretryable, and never cleaned up.
    """
    _tenant, _public_key, admin_key = await _create_tenant(db_session)
    _override_ingestion()
    try:
        response = await client.post(
            "/documents",
            headers={"x-api-key": admin_key},
            files={"file": ("corrompido.pdf", io.BytesIO(b"nao sou um pdf"), PDF_CONTENT_TYPE)},
        )
        assert response.status_code == 400, response.text

        listed = await client.get("/documents", headers={"x-api-key": admin_key})
    finally:
        app.dependency_overrides.pop(get_ingestion_service, None)

    statuses = [d["status"] for d in listed.json()]
    assert statuses == ["failed"]
    assert "processing" not in statuses


async def test_corrupt_docx_upload_fails_cleanly_instead_of_500(client, db_session):
    """python-docx raises PackageNotFoundError / BadZipFile — also not ValueError."""
    _tenant, _public_key, admin_key = await _create_tenant(db_session)
    _override_ingestion()
    try:
        response = await client.post(
            "/documents",
            headers={"x-api-key": admin_key},
            files={"file": ("corrompido.docx", io.BytesIO(b"nao sou um docx"), DOCX_CONTENT_TYPE)},
        )
        assert response.status_code == 400, response.text

        listed = await client.get("/documents", headers={"x-api-key": admin_key})
    finally:
        app.dependency_overrides.pop(get_ingestion_service, None)

    assert [d["status"] for d in listed.json()] == ["failed"]


async def test_reindex_with_corrupt_pdf_marks_document_failed(client, db_session):
    _tenant, _public_key, admin_key = await _create_tenant(db_session)
    _override_ingestion()
    try:
        uploaded = await client.post(
            "/documents",
            headers={"x-api-key": admin_key},
            files={"file": ("manual.pdf", io.BytesIO(make_pdf("Conteudo inicial")), PDF_CONTENT_TYPE)},
        )
        assert uploaded.status_code == 200, uploaded.text
        document_id = uploaded.json()["id"]

        response = await client.post(
            f"/documents/{document_id}/reindex",
            headers={"x-api-key": admin_key},
            files={"file": ("corrompido.pdf", io.BytesIO(b"nao sou um pdf"), PDF_CONTENT_TYPE)},
        )
        assert response.status_code == 400, response.text

        listed = await client.get("/documents", headers={"x-api-key": admin_key})
    finally:
        app.dependency_overrides.pop(get_ingestion_service, None)

    assert {d["id"]: d["status"] for d in listed.json()}[document_id] == "failed"


async def test_upload_rejects_files_over_the_size_limit(client, db_session):
    _tenant, _public_key, admin_key = await _create_tenant(db_session)
    _override_ingestion()
    oversized = b"a" * (MAX_UPLOAD_BYTES + 1)
    try:
        response = await client.post(
            "/documents",
            headers={"x-api-key": admin_key},
            files={"file": ("enorme.txt", io.BytesIO(oversized), "text/plain")},
        )
        assert response.status_code == 413, response.status_code

        # Rejected before any document row is created.
        listed = await client.get("/documents", headers={"x-api-key": admin_key})
    finally:
        app.dependency_overrides.pop(get_ingestion_service, None)

    assert listed.json() == []


def test_size_check_boundary_is_inclusive():
    # Exercised directly rather than over HTTP: actually ingesting a ~20MB file
    # would spend tens of seconds building chunks and embeddings for no extra
    # coverage of the limit itself.
    _check_upload_size(b"a" * MAX_UPLOAD_BYTES)  # exactly at the limit is allowed

    with pytest.raises(HTTPException) as exc_info:
        _check_upload_size(b"a" * (MAX_UPLOAD_BYTES + 1))
    assert exc_info.value.status_code == 413


async def test_delete_document_for_tenant_without_a_collection(client, db_session):
    """A document whose ingestion produced zero chunks leaves no Qdrant collection.

    Deleting it must still succeed rather than 500 on a missing collection.
    """
    _tenant, _public_key, admin_key = await _create_tenant(db_session)
    _override_ingestion()
    try:
        uploaded = await client.post(
            "/documents",
            headers={"x-api-key": admin_key},
            files={"file": ("vazio.txt", io.BytesIO(b"   "), "text/plain")},
        )
        assert uploaded.status_code == 200, uploaded.text
        assert uploaded.json()["chunks_indexed"] == 0

        response = await client.delete(f"/documents/{uploaded.json()['id']}", headers={"x-api-key": admin_key})
    finally:
        app.dependency_overrides.pop(get_ingestion_service, None)

    assert response.status_code == 204
