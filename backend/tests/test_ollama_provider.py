import httpx
import respx

from app.providers.llm.ollama_provider import OllamaLLMProvider

SSE_BODY = (
    'data: {"choices":[{"delta":{"content":"Ol"}}]}\n\n'
    'data: {"choices":[{"delta":{"content":"\xe1!"}}]}\n\n'
    "data: [DONE]\n\n"
)


@respx.mock
async def test_stream_chat_yields_deltas():
    respx.post("http://ollama.test/v1/chat/completions").mock(
        return_value=httpx.Response(200, content=SSE_BODY.encode("utf-8"))
    )
    provider = OllamaLLMProvider(base_url="http://ollama.test")

    deltas = [d async for d in provider.stream_chat([{"role": "user", "content": "oi"}], "llama3.1:8b", 0.2)]

    assert deltas == ["Ol", "á!"]
