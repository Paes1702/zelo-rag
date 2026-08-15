import uuid
from datetime import datetime

from sqlalchemy import DateTime, Float, Integer, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base
from app.security import hash_key, lookup_hash

DEFAULT_SYSTEM_PROMPT = (
    "Você é um assistente de suporte. Responda de forma clara e cordial, "
    "usando apenas as informações de contexto fornecidas."
)
DEFAULT_FALLBACK_MESSAGE = (
    "Não encontrei essa informação na nossa base. Posso te encaminhar "
    "para um atendente humano."
)


class Tenant(Base):
    __tablename__ = "tenants"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String, nullable=False)
    public_key_hash: Mapped[str] = mapped_column(String, nullable=False)
    admin_key_hash: Mapped[str] = mapped_column(String, nullable=False)
    # Indexed SHA-256 digests of the raw keys: authentication is a single indexed
    # row lookup, never a scan-and-argon2-verify over every tenant.
    public_key_lookup: Mapped[str] = mapped_column(String, nullable=False, unique=True, index=True)
    admin_key_lookup: Mapped[str] = mapped_column(String, nullable=False, unique=True, index=True)
    system_prompt: Mapped[str] = mapped_column(String, default=DEFAULT_SYSTEM_PROMPT)
    assistant_name: Mapped[str] = mapped_column(String, default="Assistente")
    llm_model: Mapped[str] = mapped_column(String, default="llama3.1:8b")
    temperature: Mapped[float] = mapped_column(Float, default=0.2)
    top_k: Mapped[int] = mapped_column(Integer, default=4)
    chunk_size: Mapped[int] = mapped_column(Integer, default=800)
    chunk_overlap: Mapped[int] = mapped_column(Integer, default=100)
    min_score: Mapped[float] = mapped_column(Float, default=0.5)
    fallback_message: Mapped[str] = mapped_column(String, default=DEFAULT_FALLBACK_MESSAGE)
    # Texto livre com os objetivos/assuntos do bot. Vazio = sem filtro de
    # relevância no upload de documentos e sem instrução extra de escopo.
    bot_scope: Mapped[str] = mapped_column(String, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


def build_tenant(name: str, public_key: str, admin_key: str, **overrides) -> Tenant:
    """Build a `Tenant` from raw keys, populating both the argon2 at-rest hashes
    and the indexed lookup digests.

    Every tenant-creation path must go through here — a tenant missing its
    lookup digests would be unauthenticatable.
    """
    return Tenant(
        name=name,
        public_key_hash=hash_key(public_key),
        admin_key_hash=hash_key(admin_key),
        public_key_lookup=lookup_hash(public_key),
        admin_key_lookup=lookup_hash(admin_key),
        **overrides,
    )
