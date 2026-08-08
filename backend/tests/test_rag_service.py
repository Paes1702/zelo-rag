from app.models.tenant import Tenant
from app.providers.vectorstore.base import SearchResult
from app.services.rag_service import RAGService


class FakeEmbeddings:
    async def embed(self, texts):
        return [[0.1, 0.2, 0.3] for _ in texts]


class FakeVectorStoreHit:
    async def search(self, collection_name, query_vector, top_k):
        return [SearchResult(chunk_id="c1", document_id="d1", title="Manual", text="Reinicie o roteador.", score=0.9)]


class FakeVectorStoreMiss:
    async def search(self, collection_name, query_vector, top_k):
        return [SearchResult(chunk_id="c1", document_id="d1", title="Manual", text="irrelevante", score=0.1)]


class FakeLLM:
    async def stream_chat(self, messages, model, temperature):
        for token in ["Rein", "icie o roteador."]:
            yield token


def _tenant() -> Tenant:
    return Tenant(
        name="Acme",
        public_key_hash="x",
        admin_key_hash="y",
        min_score=0.5,
        top_k=4,
        fallback_message="Não sei responder isso.",
    )


async def test_answer_stream_returns_fallback_when_no_relevant_context():
    service = RAGService(FakeLLM(), FakeEmbeddings(), FakeVectorStoreMiss())
    events = [e async for e in service.answer_stream(_tenant(), "como reiniciar?", [])]
    assert events == [{"type": "fallback", "text": "Não sei responder isso."}]


async def test_answer_stream_streams_deltas_then_sources():
    service = RAGService(FakeLLM(), FakeEmbeddings(), FakeVectorStoreHit())
    events = [e async for e in service.answer_stream(_tenant(), "como reiniciar?", [])]
    assert events[0] == {"type": "delta", "text": "Rein"}
    assert events[1] == {"type": "delta", "text": "icie o roteador."}
    assert events[2]["type"] == "sources"
    assert events[2]["sources"][0]["document_id"] == "d1"
