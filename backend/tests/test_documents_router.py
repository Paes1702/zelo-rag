import io
import uuid

import pytest
from fastapi import HTTPException
from qdrant_client import AsyncQdrantClient

from app.deps import get_ingestion_service, get_relevance_gate
from app.main import app
from app.providers.vectorstore.qdrant_store import QdrantVectorStore
from app.repositories.document_repo import DocumentRepository
from app.routers.documents import MAX_UPLOAD_BYTES, _check_upload_size
from app.services.ingestion_service import EMBEDDING_DIM, IngestionService
from app.services.relevance_gate import RelevanceGate
from tests.fixtures import DOCX_CONTENT_TYPE, PDF_CONTENT_TYPE, create_logged_in_tenant, make_docx, make_pdf


class FakeEmbeddingProvider:
    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [[0.1] * EMBEDDING_DIM for _ in texts]


def _override_ingestion() -> None:
    store = QdrantVectorStore(url="unused", client=AsyncQdrantClient(location=":memory:"))
    app.dependency_overrides[get_ingestion_service] = lambda: IngestionService(FakeEmbeddingProvider(), store)


async def test_upload_list_and_delete_document(client, db_session):
    await create_logged_in_tenant(client, db_session)
    _override_ingestion()

    upload_response = await client.post(
        "/documents",
        files={"file": ("manual.txt", io.BytesIO(b"Como resetar sua senha: acesse configuracoes."), "text/plain")},
    )
    assert upload_response.status_code == 200
    body = upload_response.json()
    assert body["status"] == "ready"
    assert body["chunks_indexed"] >= 1

    list_response = await client.get("/documents")
    assert list_response.status_code == 200
    assert len(list_response.json()) == 1

    delete_response = await client.delete(f"/documents/{body['id']}")
    assert delete_response.status_code == 204

    list_after_delete = await client.get("/documents")
    assert list_after_delete.json() == []

    app.dependency_overrides.pop(get_ingestion_service, None)


async def test_upload_document_requires_admin_session(client, db_session):
    response = await client.post(
        "/documents",
        files={"file": ("manual.txt", io.BytesIO(b"conteudo"), "text/plain")},
    )
    assert response.status_code == 401


async def test_reindex_document_with_unsupported_content_type_returns_400(client, db_session):
    await create_logged_in_tenant(client, db_session)
    _override_ingestion()

    upload_response = await client.post(
        "/documents",
        files={"file": ("manual.txt", io.BytesIO(b"Conteudo valido para indexacao inicial."), "text/plain")},
    )
    assert upload_response.status_code == 200
    document_id = upload_response.json()["id"]

    repo = DocumentRepository(db_session)
    document = await repo.get_by_id(uuid.UUID(document_id))
    document.content_type = "application/octet-stream"
    await db_session.commit()

    reindex_response = await client.post(
        f"/documents/{document_id}/reindex",
        files={"file": ("broken.bin", io.BytesIO(b"binary data"), "application/octet-stream")},
    )
    assert reindex_response.status_code == 400

    list_response = await client.get("/documents")
    statuses_by_id = {d["id"]: d["status"] for d in list_response.json()}
    assert statuses_by_id[document_id] == "failed"

    app.dependency_overrides.pop(get_ingestion_service, None)


async def test_upload_real_pdf_is_extracted_and_indexed(client, db_session):
    await create_logged_in_tenant(client, db_session)
    _override_ingestion()
    try:
        response = await client.post(
            "/documents",
            files={"file": ("manual.pdf", io.BytesIO(make_pdf("Como resetar sua senha")), PDF_CONTENT_TYPE)},
        )
    finally:
        app.dependency_overrides.pop(get_ingestion_service, None)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "ready"
    assert body["chunks_indexed"] >= 1


async def test_upload_real_docx_is_extracted_and_indexed(client, db_session):
    await create_logged_in_tenant(client, db_session)
    _override_ingestion()
    try:
        response = await client.post(
            "/documents",
            files={"file": ("manual.docx", io.BytesIO(make_docx("Horario de atendimento")), DOCX_CONTENT_TYPE)},
        )
    finally:
        app.dependency_overrides.pop(get_ingestion_service, None)

    assert response.status_code == 200, response.text
    assert response.json()["chunks_indexed"] >= 1


async def test_corrupt_pdf_upload_fails_cleanly_instead_of_500(client, db_session):
    await create_logged_in_tenant(client, db_session)
    _override_ingestion()
    try:
        response = await client.post(
            "/documents",
            files={"file": ("corrompido.pdf", io.BytesIO(b"nao sou um pdf"), PDF_CONTENT_TYPE)},
        )
        assert response.status_code == 400, response.text

        listed = await client.get("/documents")
    finally:
        app.dependency_overrides.pop(get_ingestion_service, None)

    statuses = [d["status"] for d in listed.json()]
    assert statuses == ["failed"]
    assert "processing" not in statuses


async def test_corrupt_docx_upload_fails_cleanly_instead_of_500(client, db_session):
    await create_logged_in_tenant(client, db_session)
    _override_ingestion()
    try:
        response = await client.post(
            "/documents",
            files={"file": ("corrompido.docx", io.BytesIO(b"nao sou um docx"), DOCX_CONTENT_TYPE)},
        )
        assert response.status_code == 400, response.text

        listed = await client.get("/documents")
    finally:
        app.dependency_overrides.pop(get_ingestion_service, None)

    assert [d["status"] for d in listed.json()] == ["failed"]


async def test_reindex_with_corrupt_pdf_marks_document_failed(client, db_session):
    await create_logged_in_tenant(client, db_session)
    _override_ingestion()
    try:
        uploaded = await client.post(
            "/documents",
            files={"file": ("manual.pdf", io.BytesIO(make_pdf("Conteudo inicial")), PDF_CONTENT_TYPE)},
        )
        assert uploaded.status_code == 200, uploaded.text
        document_id = uploaded.json()["id"]

        response = await client.post(
            f"/documents/{document_id}/reindex",
            files={"file": ("corrompido.pdf", io.BytesIO(b"nao sou um pdf"), PDF_CONTENT_TYPE)},
        )
        assert response.status_code == 400, response.text

        listed = await client.get("/documents")
    finally:
        app.dependency_overrides.pop(get_ingestion_service, None)

    assert {d["id"]: d["status"] for d in listed.json()}[document_id] == "failed"


async def test_upload_rejects_files_over_the_size_limit(client, db_session):
    await create_logged_in_tenant(client, db_session)
    _override_ingestion()
    oversized = b"a" * (MAX_UPLOAD_BYTES + 1)
    try:
        response = await client.post(
            "/documents",
            files={"file": ("enorme.txt", io.BytesIO(oversized), "text/plain")},
        )
        assert response.status_code == 413, response.status_code

        listed = await client.get("/documents")
    finally:
        app.dependency_overrides.pop(get_ingestion_service, None)

    assert listed.json() == []


def test_size_check_boundary_is_inclusive():
    _check_upload_size(b"a" * MAX_UPLOAD_BYTES)

    with pytest.raises(HTTPException) as exc_info:
        _check_upload_size(b"a" * (MAX_UPLOAD_BYTES + 1))
    assert exc_info.value.status_code == 413


async def test_delete_document_for_tenant_without_a_collection(client, db_session):
    await create_logged_in_tenant(client, db_session)
    _override_ingestion()
    try:
        uploaded = await client.post(
            "/documents",
            files={"file": ("vazio.txt", io.BytesIO(b"   "), "text/plain")},
        )
        assert uploaded.status_code == 200, uploaded.text
        assert uploaded.json()["chunks_indexed"] == 0

        response = await client.delete(f"/documents/{uploaded.json()['id']}")
    finally:
        app.dependency_overrides.pop(get_ingestion_service, None)

    assert response.status_code == 204


async def test_documents_are_isolated_per_tenant(client, db_session):
    """An admin of tenant A must not see or delete tenant B's documents."""
    await create_logged_in_tenant(client, db_session, name="Acme", email="dono@acme.com")
    _override_ingestion()
    try:
        uploaded = await client.post(
            "/documents",
            files={"file": ("acme.txt", io.BytesIO(b"documento da acme"), "text/plain")},
        )
        acme_document_id = uploaded.json()["id"]

        client.cookies.clear()
        await create_logged_in_tenant(client, db_session, name="Globex", email="dono@globex.com")

        listed = await client.get("/documents")
        assert listed.json() == []

        delete_response = await client.delete(f"/documents/{acme_document_id}")
        assert delete_response.status_code == 404
    finally:
        app.dependency_overrides.pop(get_ingestion_service, None)


class RejectingLLM:
    async def stream_chat(self, messages, model, temperature):
        yield "IRRELEVANTE - receita de bolo não tem nada a ver com Pix."


async def test_upload_rejected_when_outside_the_configured_scope(client, db_session):
    await create_logged_in_tenant(client, db_session)
    _override_ingestion()
    await client.patch("/tenants/me", json={"bot_scope": "Suporte sobre Pix"})
    app.dependency_overrides[get_relevance_gate] = lambda: RelevanceGate(RejectingLLM())

    try:
        response = await client.post(
            "/documents",
            files={"file": ("bolo.txt", io.BytesIO(b"2 xicaras de farinha, 3 ovos..."), "text/plain")},
        )
        assert response.status_code == 400, response.text
        detail = response.json()["detail"]
        assert "escopo" in detail.lower()
        assert "receita de bolo não tem nada a ver com Pix" in detail

        listed = await client.get("/documents")
    finally:
        app.dependency_overrides.pop(get_ingestion_service, None)
        app.dependency_overrides.pop(get_relevance_gate, None)

    # Rejected before any document row is created.
    assert listed.json() == []


async def test_upload_allowed_when_bot_scope_is_unset(client, db_session):
    """No relevance filtering when the tenant hasn't configured a scope yet."""
    await create_logged_in_tenant(client, db_session)
    _override_ingestion()
    app.dependency_overrides[get_relevance_gate] = lambda: RelevanceGate(RejectingLLM())

    try:
        response = await client.post(
            "/documents",
            files={"file": ("qualquer.txt", io.BytesIO(b"conteudo qualquer"), "text/plain")},
        )
        assert response.status_code == 200, response.text
    finally:
        app.dependency_overrides.pop(get_ingestion_service, None)
        app.dependency_overrides.pop(get_relevance_gate, None)


class ExplodingLLM:
    """Proves the relevance gate is never consulted when excerpt extraction
    fails: if `check()` were called despite the extraction failure, this
    would raise and the request would 500 instead of the clean 400 asserted
    below."""

    async def stream_chat(self, messages, model, temperature):
        raise AssertionError("relevance gate must not be called when excerpt extraction fails")
        yield  # pragma: no cover


async def test_upload_with_scope_configured_and_corrupt_file_fails_open_on_relevance_check(client, db_session):
    """Excerpt extraction for the relevance check can fail independently of
    whether bot_scope is configured (corrupt/unsupported file). That must
    fail OPEN — skip the relevance check entirely, without calling the LLM —
    and fall through to the existing extraction-error handling, which
    creates the document row and marks it FAILED. This proves the two error
    paths (relevance-gate rejection vs. extraction-error rejection) don't
    collide."""
    await create_logged_in_tenant(client, db_session)
    _override_ingestion()
    await client.patch("/tenants/me", json={"bot_scope": "Suporte sobre Pix"})
    app.dependency_overrides[get_relevance_gate] = lambda: RelevanceGate(ExplodingLLM())

    try:
        response = await client.post(
            "/documents",
            files={"file": ("corrompido.pdf", io.BytesIO(b"nao sou um pdf"), PDF_CONTENT_TYPE)},
        )
        assert response.status_code == 400, response.text

        listed = await client.get("/documents")
    finally:
        app.dependency_overrides.pop(get_ingestion_service, None)
        app.dependency_overrides.pop(get_relevance_gate, None)

    # A document row exists and is FAILED: proof this went through the
    # normal extraction-error path, not the relevance-gate's own 400 (which
    # never creates a row).
    assert [d["status"] for d in listed.json()] == ["failed"]


class UnreachableLLM:
    """Simulates Ollama being down/restarting/timing out during the relevance
    check itself (as opposed to an excerpt-extraction failure)."""

    async def stream_chat(self, messages, model, temperature):
        raise ConnectionError("Ollama is unreachable")
        yield  # pragma: no cover


async def test_upload_with_scope_configured_fails_open_when_the_llm_errors(client, db_session):
    """The relevance gate's own stated design is fail-open: a false negative
    (blocking a legitimate upload) is worse than a false positive. If Ollama
    itself errors out mid-check, the upload must still succeed (200), not
    surface as an unhandled 500."""
    await create_logged_in_tenant(client, db_session)
    _override_ingestion()
    await client.patch("/tenants/me", json={"bot_scope": "Suporte sobre Pix"})
    app.dependency_overrides[get_relevance_gate] = lambda: RelevanceGate(UnreachableLLM())

    try:
        response = await client.post(
            "/documents",
            files={"file": ("manual.txt", io.BytesIO(b"Conteudo valido sobre Pix."), "text/plain")},
        )
        assert response.status_code == 200, response.text
    finally:
        app.dependency_overrides.pop(get_ingestion_service, None)
        app.dependency_overrides.pop(get_relevance_gate, None)


async def test_reindex_with_scope_configured_and_unsupported_content_type_fails_open_on_relevance_check(
    client, db_session
):
    """Same as above, for reindex_document: the excerpt is derived from the
    document's stored content_type, and if that extraction fails, the
    relevance check must be skipped rather than blocking or erroring."""
    await create_logged_in_tenant(client, db_session)
    _override_ingestion()

    upload_response = await client.post(
        "/documents",
        files={"file": ("manual.txt", io.BytesIO(b"Conteudo valido para indexacao inicial."), "text/plain")},
    )
    assert upload_response.status_code == 200
    document_id = upload_response.json()["id"]

    repo = DocumentRepository(db_session)
    document = await repo.get_by_id(uuid.UUID(document_id))
    document.content_type = "application/octet-stream"
    await db_session.commit()

    await client.patch("/tenants/me", json={"bot_scope": "Suporte sobre Pix"})
    app.dependency_overrides[get_relevance_gate] = lambda: RelevanceGate(ExplodingLLM())

    try:
        reindex_response = await client.post(
            f"/documents/{document_id}/reindex",
            files={"file": ("broken.bin", io.BytesIO(b"binary data"), "application/octet-stream")},
        )
        assert reindex_response.status_code == 400, reindex_response.text

        list_response = await client.get("/documents")
    finally:
        app.dependency_overrides.pop(get_ingestion_service, None)
        app.dependency_overrides.pop(get_relevance_gate, None)

    statuses_by_id = {d["id"]: d["status"] for d in list_response.json()}
    assert statuses_by_id[document_id] == "failed"
