import httpx
import respx

from app.providers.embeddings.ollama_embeddings import OllamaEmbeddingProvider


@respx.mock
async def test_embed_returns_vectors():
    respx.post("http://ollama.test/v1/embeddings").mock(
        return_value=httpx.Response(
            200,
            json={"data": [{"embedding": [0.1, 0.2]}, {"embedding": [0.3, 0.4]}]},
        )
    )
    provider = OllamaEmbeddingProvider(base_url="http://ollama.test", model="nomic-embed-text")

    vectors = await provider.embed(["oi", "tchau"])

    assert vectors == [[0.1, 0.2], [0.3, 0.4]]
