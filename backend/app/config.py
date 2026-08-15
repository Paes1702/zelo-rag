from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    database_url: str = "sqlite+aiosqlite:///./zelo.db"
    qdrant_url: str = "http://localhost:6333"
    ollama_base_url: str = "http://localhost:11434"
    ollama_chat_model: str = "llama3.1:8b"
    ollama_embedding_model: str = "nomic-embed-text"
    # Output dimension of OLLAMA_EMBEDDING_MODEL (nomic-embed-text = 768).
    # MUST match the model actually configured above: it is baked into each
    # tenant's Qdrant collection at creation time and cannot be changed in place.
    # See "Changing the LLM / embedding model" in the README.
    embedding_dim: int = 768
    master_api_key: str = "dev-master-key"
    # Muitas instalações desses clientes não terão TLS na frente do backend por
    # padrão; quem tiver deve poder ligar essa flag.
    session_cookie_secure: bool = False


settings = Settings()
