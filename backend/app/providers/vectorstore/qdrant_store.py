from qdrant_client import AsyncQdrantClient, models
from qdrant_client.http.exceptions import UnexpectedResponse

from app.providers.vectorstore.base import SearchResult, VectorStore


def _is_missing_collection(exc: Exception) -> bool:
    """True if `exc` means "that collection does not exist".

    Qdrant reports this differently depending on the backend:
    - remote server (`AsyncQdrantRemote`): HTTP 404 -> `UnexpectedResponse`
    - embedded/local mode (`AsyncQdrantLocal`, used in tests): a plain
      `ValueError("Collection <name> not found")`

    The `ValueError` branch is matched on its message on purpose — local mode
    also raises `ValueError` for genuine errors such as a vector-dimension
    mismatch, which must keep propagating.
    """
    if isinstance(exc, UnexpectedResponse):
        return exc.status_code == 404
    if isinstance(exc, ValueError):
        message = str(exc).lower()
        return "collection" in message and ("not found" in message or "doesn't exist" in message)
    return False


class QdrantVectorStore(VectorStore):
    def __init__(self, url: str, client: AsyncQdrantClient | None = None):
        self._client = client or AsyncQdrantClient(url=url)

    async def ensure_collection(self, collection_name: str, vector_size: int) -> None:
        if not await self._client.collection_exists(collection_name):
            await self._client.create_collection(
                collection_name=collection_name,
                vectors_config=models.VectorParams(size=vector_size, distance=models.Distance.COSINE),
            )

    async def upsert(self, collection_name: str, points: list[dict]) -> None:
        qdrant_points = [
            models.PointStruct(
                id=p["id"],
                vector=p["vector"],
                payload={"document_id": p["document_id"], "title": p["title"], "text": p["text"]},
            )
            for p in points
        ]
        await self._client.upsert(collection_name=collection_name, points=qdrant_points)

    async def search(
        self, collection_name: str, query_vector: list[float], top_k: int
    ) -> list[SearchResult]:
        try:
            results = await self._client.query_points(
                collection_name=collection_name, query=query_vector, limit=top_k
            )
        except (UnexpectedResponse, ValueError) as exc:
            # A tenant that has not uploaded a document yet has no collection.
            # That is semantically identical to "no matching chunks", which is
            # what drives RAGService's anti-hallucination fallback — letting the
            # exception escape would instead break the visitor's chat stream.
            if not _is_missing_collection(exc):
                raise
            return []
        return [
            SearchResult(
                chunk_id=str(point.id),
                document_id=point.payload["document_id"],
                title=point.payload["title"],
                text=point.payload["text"],
                score=point.score,
            )
            for point in results.points
        ]

    async def delete_by_document(self, collection_name: str, document_id: str) -> None:
        try:
            await self._client.delete(
                collection_name=collection_name,
                points_selector=models.FilterSelector(
                    filter=models.Filter(
                        must=[models.FieldCondition(key="document_id", match=models.MatchValue(value=document_id))]
                    )
                ),
            )
        except (UnexpectedResponse, ValueError) as exc:
            # Deleting/reindexing a document that produced zero chunks: its
            # tenant collection may never have been created. Nothing to remove.
            if not _is_missing_collection(exc):
                raise

    async def drop_collection(self, collection_name: str) -> None:
        if await self._client.collection_exists(collection_name):
            await self._client.delete_collection(collection_name)
