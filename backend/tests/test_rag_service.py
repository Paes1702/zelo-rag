import uuid

from qdrant_client import AsyncQdrantClient

from app.models.tenant import Tenant
from app.providers.vectorstore.base import SearchResult
from app.providers.vectorstore.qdrant_store import QdrantVectorStore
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


class CapturingLLM:
    """Spy LLM that records the `messages` it was called with, so tests can
    assert on the assembled system prompt without caring about the streamed
    reply content."""

    def __init__(self):
        self.captured_messages: list[dict[str, str]] | None = None

    async def stream_chat(self, messages, model, temperature):
        self.captured_messages = messages
        yield "ok"


def _tenant() -> Tenant:
    return Tenant(
        name="Acme",
        public_key_hash="x",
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


async def test_bot_scope_is_reflected_in_the_system_prompt_sent_to_the_llm():
    """A non-empty tenant.bot_scope must add scope guidance to the system
    prompt used for actual chat answers, not just gate document uploads at
    upload time (the design spec: empty bot_scope means no relevance filter
    *and* no extra scope instruction in the prompt — implying a non-empty
    scope should add one)."""
    llm = CapturingLLM()
    service = RAGService(llm, FakeEmbeddings(), FakeVectorStoreHit())
    tenant = _tenant()
    tenant.bot_scope = "Suporte sobre Pix"

    events = [e async for e in service.answer_stream(tenant, "como reiniciar?", [])]
    assert any(e["type"] == "delta" for e in events)

    assert llm.captured_messages is not None
    system_message = llm.captured_messages[0]["content"]
    assert "Suporte sobre Pix" in system_message


async def test_empty_bot_scope_adds_no_scope_instruction_to_the_system_prompt():
    """The common case (bot_scope left at its default "") must not change the
    system prompt at all — no stray 'Escopo do assistente:' text."""
    llm = CapturingLLM()
    service = RAGService(llm, FakeEmbeddings(), FakeVectorStoreHit())
    tenant = _tenant()
    tenant.bot_scope = ""

    await service.answer_stream(tenant, "como reiniciar?", []).__anext__()

    assert llm.captured_messages is not None
    system_message = llm.captured_messages[0]["content"]
    assert "Escopo do assistente" not in system_message


async def test_answer_stream_falls_back_for_tenant_with_no_documents():
    """A freshly-created tenant has no Qdrant collection at all.

    Using a real QdrantVectorStore (embedded, empty) rather than a fake, because
    the bug lived in what the Qdrant client raises for a nonexistent collection —
    a fake vector store would never have reproduced it. The visitor must get the
    tenant's configured fallback, not a broken stream.
    """
    store = QdrantVectorStore(url="unused", client=AsyncQdrantClient(location=":memory:"))
    service = RAGService(FakeLLM(), FakeEmbeddings(), store)
    tenant = _tenant()
    tenant.id = uuid.uuid4()  # no collection was ever created for this id

    events = [e async for e in service.answer_stream(tenant, "como reiniciar?", [])]

    assert events == [{"type": "fallback", "text": "Não sei responder isso."}]
