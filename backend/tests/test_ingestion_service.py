import uuid

from app.config import settings
from app.services.ingestion_service import EMBEDDING_DIM, IngestionService, tenant_collection_name


class RecordingVectorStore:
    def __init__(self):
        self.ensured: list[tuple[str, int]] = []
        self.upserted: list[tuple[str, list[dict]]] = []
        self.deleted: list[tuple[str, str]] = []

    async def ensure_collection(self, collection_name: str, vector_size: int) -> None:
        self.ensured.append((collection_name, vector_size))

    async def upsert(self, collection_name: str, points: list[dict]) -> None:
        self.upserted.append((collection_name, points))

    async def search(self, collection_name, query_vector, top_k):
        return []

    async def delete_by_document(self, collection_name: str, document_id: str) -> None:
        self.deleted.append((collection_name, document_id))

    async def drop_collection(self, collection_name: str) -> None:
        pass


class FakeEmbeddings:
    def __init__(self, dim: int):
        self._dim = dim

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [[0.1] * self._dim for _ in texts]


def test_embedding_dim_comes_from_settings():
    """Hardcoding this while the model is env-configurable guarantees a
    dimension-mismatch failure for anyone who follows the README and switches to
    a model with a different output size."""
    assert EMBEDDING_DIM == settings.embedding_dim


async def test_collection_is_created_with_the_configured_dimension():
    store = RecordingVectorStore()
    service = IngestionService(FakeEmbeddings(EMBEDDING_DIM), store)
    tenant_id, document_id = uuid.uuid4(), uuid.uuid4()

    chunks = await service.ingest_document(
        tenant_id=tenant_id,
        document_id=document_id,
        title="FAQ",
        content=b"Como resetar sua senha: acesse configuracoes.",
        content_type="text/plain",
        chunk_size=800,
        chunk_overlap=100,
    )

    assert chunks == 1
    assert store.ensured == [(tenant_collection_name(tenant_id), settings.embedding_dim)]
    collection, points = store.upserted[0]
    assert collection == f"tenant_{tenant_id}"
    assert len(points[0]["vector"]) == settings.embedding_dim
    assert points[0]["document_id"] == str(document_id)


async def test_empty_document_indexes_nothing_and_creates_no_collection():
    store = RecordingVectorStore()
    service = IngestionService(FakeEmbeddings(EMBEDDING_DIM), store)

    chunks = await service.ingest_document(
        tenant_id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        title="Vazio",
        content=b"   ",
        content_type="text/plain",
        chunk_size=800,
        chunk_overlap=100,
    )

    assert chunks == 0
    assert store.ensured == []
    assert store.upserted == []
