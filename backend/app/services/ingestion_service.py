import uuid

from app.providers.embeddings.base import EmbeddingProvider
from app.providers.vectorstore.base import VectorStore
from app.services.chunking import chunk_text
from app.services.extraction import extract_text

EMBEDDING_DIM = 768  # nomic-embed-text output size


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
