import uuid

from app.config import settings
from app.providers.embeddings.base import EmbeddingProvider
from app.providers.vectorstore.base import VectorStore
from app.services.chunking import chunk_text
from app.services.extraction import extract_text

# Vector size declared when a tenant's Qdrant collection is created. It must
# match the output dimension of OLLAMA_EMBEDDING_MODEL — a mismatch makes every
# upsert fail with a confusing dimension error. Configurable via EMBEDDING_DIM
# so switching models does not require a code change; defaults to
# nomic-embed-text's 768. Changing it requires reindexing every tenant, since a
# collection's vector size cannot be altered in place.
EMBEDDING_DIM = settings.embedding_dim


def tenant_collection_name(tenant_id: uuid.UUID) -> str:
    return f"tenant_{tenant_id}"


class IngestionService:
    def __init__(self, embeddings: EmbeddingProvider, vector_store: VectorStore):
        self._embeddings = embeddings
        self._vector_store = vector_store

    async def ingest_document(
        self,
        tenant_id: uuid.UUID,
        document_id: uuid.UUID,
        title: str,
        content: bytes,
        content_type: str,
        chunk_size: int,
        chunk_overlap: int,
    ) -> int:
        text = extract_text(content, content_type)
        chunks = chunk_text(text, chunk_size, chunk_overlap)
        if not chunks:
            return 0
        collection = tenant_collection_name(tenant_id)
        await self._vector_store.ensure_collection(collection, EMBEDDING_DIM)
        vectors = await self._embeddings.embed(chunks)
        points = [
            {"id": str(uuid.uuid4()), "vector": vector, "document_id": str(document_id), "title": title, "text": chunk}
            for chunk, vector in zip(chunks, vectors, strict=True)
        ]
        await self._vector_store.upsert(collection, points)
        return len(points)

    async def remove_document(self, tenant_id: uuid.UUID, document_id: uuid.UUID) -> None:
        collection = tenant_collection_name(tenant_id)
        await self._vector_store.delete_by_document(collection, str(document_id))
