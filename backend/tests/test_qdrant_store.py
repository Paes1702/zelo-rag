import uuid

import pytest
from qdrant_client import AsyncQdrantClient
from qdrant_client.http.exceptions import UnexpectedResponse

from app.providers.vectorstore.qdrant_store import QdrantVectorStore, _is_missing_collection


@pytest.fixture
async def store():
    # In-memory embedded Qdrant instance — no external service needed for tests.
    client = AsyncQdrantClient(location=":memory:")
    return QdrantVectorStore(url="unused", client=client)


async def test_upsert_and_search_scoped_to_collection(store):
    await store.ensure_collection("tenant_a", vector_size=3)
    await store.ensure_collection("tenant_b", vector_size=3)

    doc_id = str(uuid.uuid4())
    await store.upsert(
        "tenant_a",
        [{"id": str(uuid.uuid4()), "vector": [1.0, 0.0, 0.0], "document_id": doc_id, "title": "T", "text": "chunk"}],
    )

    results_a = await store.search("tenant_a", [1.0, 0.0, 0.0], top_k=5)
    results_b = await store.search("tenant_b", [1.0, 0.0, 0.0], top_k=5)

    assert len(results_a) == 1
    assert results_a[0].document_id == doc_id
    assert results_b == []  # tenant_b never sees tenant_a's data


async def test_delete_by_document_removes_only_its_points(store):
    await store.ensure_collection("tenant_a", vector_size=3)
    keep_id, remove_id = str(uuid.uuid4()), str(uuid.uuid4())
    await store.upsert(
        "tenant_a",
        [
            {"id": str(uuid.uuid4()), "vector": [1.0, 0.0, 0.0], "document_id": keep_id, "title": "T1", "text": "a"},
            {"id": str(uuid.uuid4()), "vector": [0.0, 1.0, 0.0], "document_id": remove_id, "title": "T2", "text": "b"},
        ],
    )

    await store.delete_by_document("tenant_a", remove_id)
    results = await store.search("tenant_a", [1.0, 0.0, 0.0], top_k=5)

    assert len(results) == 1
    assert results[0].document_id == keep_id


async def test_search_on_missing_collection_returns_no_results(store):
    """A tenant that has not uploaded any document yet has no collection.

    This must read as "no matching chunks" (which triggers the anti-hallucination
    fallback) rather than raising and breaking the visitor's chat stream.
    """
    assert await store.search("tenant_never_created", [1.0, 0.0, 0.0], top_k=5) == []


async def test_delete_by_document_on_missing_collection_is_a_noop(store):
    # Deleting/reindexing a document whose ingestion produced zero chunks: the
    # collection may never have been created.
    await store.delete_by_document("tenant_never_created", str(uuid.uuid4()))


async def test_search_still_raises_on_unrelated_errors(store):
    """The missing-collection handling must not swallow genuine failures."""
    await store.ensure_collection("tenant_a", vector_size=3)

    # Wrong query-vector dimension — local Qdrant also raises ValueError for this,
    # so a blanket `except ValueError` would silently hide a real bug.
    with pytest.raises(ValueError):
        await store.search("tenant_a", [1.0, 0.0], top_k=5)


def test_is_missing_collection_discriminates_error_kinds():
    assert _is_missing_collection(ValueError("Collection tenant_x not found")) is True
    assert _is_missing_collection(ValueError("shapes (0,3) and (2,) not aligned")) is False
    assert _is_missing_collection(
        UnexpectedResponse(status_code=404, reason_phrase="Not Found", content=b"", headers={})
    ) is True
    assert _is_missing_collection(
        UnexpectedResponse(status_code=500, reason_phrase="Server Error", content=b"", headers={})
    ) is False
    assert _is_missing_collection(RuntimeError("connection refused")) is False
