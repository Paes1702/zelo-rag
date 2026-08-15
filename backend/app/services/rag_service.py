from collections.abc import AsyncIterator

from app.models.tenant import Tenant
from app.providers.embeddings.base import EmbeddingProvider
from app.providers.llm.base import LLMProvider
from app.providers.vectorstore.base import SearchResult, VectorStore
from app.services.ingestion_service import tenant_collection_name


class RAGService:
    def __init__(self, llm: LLMProvider, embeddings: EmbeddingProvider, vector_store: VectorStore):
        self._llm = llm
        self._embeddings = embeddings
        self._vector_store = vector_store

    async def retrieve(self, tenant: Tenant, question: str) -> list[SearchResult]:
        [query_vector] = await self._embeddings.embed([question])
        collection = tenant_collection_name(tenant.id)
        results = await self._vector_store.search(collection, query_vector, tenant.top_k)
        return [r for r in results if r.score >= tenant.min_score]

    def build_messages(
        self, tenant: Tenant, question: str, history: list[dict[str, str]], sources: list[SearchResult]
    ) -> list[dict[str, str]]:
        context = "\n\n".join(f"[{s.title}]\n{s.text}" for s in sources)
        system = (
            f"{tenant.system_prompt}\n\n"
            "Use apenas as informações de CONTEXTO abaixo para responder. "
            "Se a resposta não estiver no contexto, diga que não sabe.\n\n"
            f"CONTEXTO:\n{context}"
        )
        if (tenant.bot_scope or "").strip():
            # Empty bot_scope (the default) means no relevance filter *and* no
            # extra scope instruction in the prompt — see the design spec and
            # the matching comment on Tenant.bot_scope. A non-empty scope was
            # already wired into the upload-time relevance gate but never into
            # the chat prompt itself; this closes that gap without touching
            # behavior for the common empty-scope case.
            system += (
                f"\n\nEscopo do assistente: {tenant.bot_scope}. "
                "Mantenha suas respostas dentro desse escopo."
            )
        return [{"role": "system", "content": system}, *history, {"role": "user", "content": question}]

    async def answer_stream(
        self, tenant: Tenant, question: str, history: list[dict[str, str]]
    ) -> AsyncIterator[dict]:
        sources = await self.retrieve(tenant, question)
        if not sources:
            yield {"type": "fallback", "text": tenant.fallback_message}
            return

        messages = self.build_messages(tenant, question, history, sources)
        async for delta in self._llm.stream_chat(messages, tenant.llm_model, tenant.temperature):
            yield {"type": "delta", "text": delta}

        yield {
            "type": "sources",
            "sources": [
                {"document_id": s.document_id, "title": s.title, "score": s.score} for s in sources
            ],
        }
