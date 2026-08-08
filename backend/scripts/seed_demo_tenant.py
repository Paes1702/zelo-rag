import asyncio
import uuid

from app.db import async_session_maker
from app.models.document import Document, DocumentStatus
from app.models.tenant import Tenant
from app.providers.factory import embedding_provider, vector_store
from app.repositories.document_repo import DocumentRepository
from app.repositories.tenant_repo import TenantRepository
from app.security import generate_api_key, hash_key
from app.services.ingestion_service import IngestionService

DEMO_DOCUMENT = b"""Como resetar sua senha:
1. Acesse a tela de login.
2. Clique em "Esqueci minha senha".
3. Informe seu e-mail cadastrado.
4. Siga o link enviado para definir uma nova senha.

Horario de atendimento humano: segunda a sexta, 9h as 18h.
"""


async def main() -> None:
    async with async_session_maker() as db:
        tenant_repo = TenantRepository(db)
        public_key = generate_api_key("pub")
        admin_key = generate_api_key("adm")
        tenant = await tenant_repo.create(
            Tenant(
                name="Empresa Demo",
                public_key_hash=hash_key(public_key),
                admin_key_hash=hash_key(admin_key),
            )
        )

        document_repo = DocumentRepository(db)
        document = await document_repo.create(
            Document(
                tenant_id=tenant.id,
                title="FAQ de Suporte",
                filename="faq.txt",
                content_type="text/plain",
            )
        )

        ingestion = IngestionService(embedding_provider, vector_store)
        await ingestion.ingest_document(
            tenant_id=tenant.id,
            document_id=document.id,
            title=document.title,
            content=DEMO_DOCUMENT,
            content_type="text/plain",
            chunk_size=tenant.chunk_size,
            chunk_overlap=tenant.chunk_overlap,
        )
        await document_repo.update_status(document, DocumentStatus.READY)

        print(f"Tenant criado: {tenant.id}")
        print(f"public_key (widget): {public_key}")
        print(f"admin_key (admin):   {admin_key}")


if __name__ == "__main__":
    asyncio.run(main())
