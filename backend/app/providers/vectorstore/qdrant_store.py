from qdrant_client import AsyncQdrantClient, models

from app.providers.vectorstore.base import SearchResult, VectorStore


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
        results = await self._client.query_points(
            collection_name=collection_name, query=query_vector, limit=top_k
        )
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
        await self._client.delete(
            collection_name=collection_name,
            points_selector=models.FilterSelector(
                filter=models.Filter(
                    must=[models.FieldCondition(key="document_id", match=models.MatchValue(value=document_id))]
                )
            ),
        )

    async def drop_collection(self, collection_name: str) -> None:
        if await self._client.collection_exists(collection_name):
            await self._client.delete_collection(collection_name)
