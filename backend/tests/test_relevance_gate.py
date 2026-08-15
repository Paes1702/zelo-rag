from app.services.relevance_gate import EXCERPT_CHARS, RelevanceGate


class FakeLLM:
    def __init__(self, reply: str):
        self._reply = reply

    async def stream_chat(self, messages, model, temperature):
        yield self._reply


async def test_relevant_document_is_allowed():
    gate = RelevanceGate(FakeLLM("RELEVANTE - fala sobre Pix, dentro do escopo."))
    allowed = await gate.check("Suporte sobre Pix", "Como funciona o Pix", model="llama3.1:8b")
    assert allowed is True


async def test_irrelevant_document_is_rejected():
    gate = RelevanceGate(FakeLLM("IRRELEVANTE - é uma receita de bolo, sem relação com Pix."))
    allowed = await gate.check("Suporte sobre Pix", "2 xicaras de farinha, 3 ovos...", model="llama3.1:8b")
    assert allowed is False


async def test_ambiguous_llm_reply_fails_open():
    """A reply that can't be parsed as yes/no must not block a legitimate upload."""
    gate = RelevanceGate(FakeLLM("Isso depende do contexto, talvez sim, talvez não."))
    allowed = await gate.check("Suporte sobre Pix", "conteudo qualquer", model="llama3.1:8b")
    assert allowed is True


async def test_empty_scope_always_passes_without_calling_the_llm():
    class ExplodingLLM:
        async def stream_chat(self, messages, model, temperature):
            raise AssertionError("should not be called when bot_scope is empty")
            yield  # pragma: no cover

    gate = RelevanceGate(ExplodingLLM())
    allowed = await gate.check("", "qualquer coisa", model="llama3.1:8b")
    assert allowed is True


async def test_only_an_excerpt_of_a_long_document_is_sent_to_the_llm():
    captured = {}

    class CapturingLLM:
        async def stream_chat(self, messages, model, temperature):
            captured["messages"] = messages
            yield "RELEVANTE"

    gate = RelevanceGate(CapturingLLM())
    long_document = "a" * (EXCERPT_CHARS * 5)
    await gate.check("Escopo qualquer", long_document, model="llama3.1:8b")

    sent_content = captured["messages"][-1]["content"]
    assert len(sent_content) < len(long_document)
