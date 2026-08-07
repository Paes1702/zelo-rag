import uuid

import pytest
from qdrant_client import AsyncQdrantClient

from app.providers.vectorstore.qdrant_store import QdrantVectorStore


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
