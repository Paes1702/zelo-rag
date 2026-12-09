from app.services.relevance_gate import EXCERPT_CHARS, RelevanceGate


class FakeLLM:
    def __init__(self, reply: str):
        self._reply = reply

    async def stream_chat(self, messages, model, temperature):
        yield self._reply


async def test_relevant_document_is_allowed():
    gate = RelevanceGate(FakeLLM("RELEVANTE - fala sobre Pix, dentro do escopo."))
    allowed, reason = await gate.check("Suporte sobre Pix", "Como funciona o Pix", model="llama3.1:8b")
    assert allowed is True
    assert reason == ""


async def test_irrelevant_document_is_rejected():
    gate = RelevanceGate(FakeLLM("IRRELEVANTE - é uma receita de bolo, sem relação com Pix."))
    allowed, reason = await gate.check("Suporte sobre Pix", "2 xicaras de farinha, 3 ovos...", model="llama3.1:8b")
    assert allowed is False
    assert reason == "é uma receita de bolo, sem relação com Pix."


async def test_irrelevant_reason_strips_leading_comma():
    # A real Ollama reply observed in manual testing: "IRRELEVANTE," (comma,
    # not hyphen, right after the keyword) -- the reason must not retain a
    # dangling leading comma once IRRELEVANTE is sliced off.
    gate = RelevanceGate(FakeLLM("IRRELEVANTE, pois é uma receita, sem relação com o escopo."))
    allowed, reason = await gate.check("Suporte sobre Pix", "2 xicaras de farinha, 3 ovos...", model="llama3.1:8b")
    assert allowed is False
    assert reason == "pois é uma receita, sem relação com o escopo."


async def test_irrelevant_reason_strips_leading_period():
    # Also observed live: "IRRELEVANTE." followed by a new sentence.
    gate = RelevanceGate(FakeLLM("IRRELEVANTE. O documento trata de outro assunto."))
    allowed, reason = await gate.check("Suporte sobre Pix", "conteudo qualquer", model="llama3.1:8b")
    assert allowed is False
    assert reason == "O documento trata de outro assunto."


async def test_ambiguous_llm_reply_fails_open():
    """A reply that can't be parsed as yes/no must not block a legitimate upload."""
    gate = RelevanceGate(FakeLLM("Isso depende do contexto, talvez sim, talvez não."))
    allowed, reason = await gate.check("Suporte sobre Pix", "conteudo qualquer", model="llama3.1:8b")
    assert allowed is True
    assert reason == ""


async def test_empty_scope_always_passes_without_calling_the_llm():
    class ExplodingLLM:
        async def stream_chat(self, messages, model, temperature):
            raise AssertionError("should not be called when bot_scope is empty")
            yield  # pragma: no cover

    gate = RelevanceGate(ExplodingLLM())
    allowed, reason = await gate.check("", "qualquer coisa", model="llama3.1:8b")
    assert allowed is True
    assert reason == ""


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


async def test_llm_error_fails_open():
    """If Ollama is down/restarting/times out, stream_chat raises. The gate's
    stated design philosophy is that a false negative (blocking a legitimate
    upload) is worse than a false positive, and the extraction-error fail-open
    path already honors that — this proves the LLM-call-itself failure path
    does too, instead of propagating as an unhandled 500."""

    class ExplodingLLM:
        async def stream_chat(self, messages, model, temperature):
            raise ConnectionError("Ollama is unreachable")
            yield  # pragma: no cover

    gate = RelevanceGate(ExplodingLLM())
    allowed, reason = await gate.check("Suporte sobre Pix", "conteudo qualquer", model="llama3.1:8b")
    assert allowed is True
    assert reason == ""


async def test_llm_error_partway_through_the_stream_fails_open():
    """The exception can also surface mid-stream (after some deltas were
    already yielded), not just on the first `async for` iteration."""

    class FlakyLLM:
        async def stream_chat(self, messages, model, temperature):
            yield "IRRELE"
            raise TimeoutError("Ollama timed out")

    gate = RelevanceGate(FlakyLLM())
    allowed, reason = await gate.check("Suporte sobre Pix", "conteudo qualquer", model="llama3.1:8b")
    assert allowed is True
    assert reason == ""
