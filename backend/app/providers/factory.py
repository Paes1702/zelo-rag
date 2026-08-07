from app.config import settings
from app.providers.embeddings.ollama_embeddings import OllamaEmbeddingProvider
from app.providers.llm.ollama_provider import OllamaLLMProvider
from app.providers.vectorstore.qdrant_store import QdrantVectorStore

llm_provider = OllamaLLMProvider(settings.ollama_base_url)
embedding_provider = OllamaEmbeddingProvider(settings.ollama_base_url, settings.ollama_embedding_model)
vector_store = QdrantVectorStore(settings.qdrant_url)


def get_llm_provider() -> OllamaLLMProvider:
    return llm_provider


def get_embedding_provider() -> OllamaEmbeddingProvider:
    return embedding_provider


def get_vector_store() -> QdrantVectorStore:
    return vector_store
