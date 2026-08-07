from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class SearchResult:
    chunk_id: str
    document_id: str
    title: str
    text: str
    score: float


class VectorStore(ABC):
    @abstractmethod
    async def ensure_collection(self, collection_name: str, vector_size: int) -> None:
        raise NotImplementedError

    @abstractmethod
    async def upsert(self, collection_name: str, points: list[dict]) -> None:
        raise NotImplementedError

    @abstractmethod
    async def search(
        self, collection_name: str, query_vector: list[float], top_k: int
    ) -> list[SearchResult]:
        raise NotImplementedError

    @abstractmethod
    async def delete_by_document(self, collection_name: str, document_id: str) -> None:
        raise NotImplementedError

    @abstractmethod
    async def drop_collection(self, collection_name: str) -> None:
        raise NotImplementedError
