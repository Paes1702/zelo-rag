import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.document import Document, DocumentStatus


class DocumentRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def create(self, document: Document) -> Document:
        self.db.add(document)
        await self.db.commit()
        await self.db.refresh(document)
        return document

    async def get_by_id(self, document_id: uuid.UUID) -> Document | None:
        return await self.db.get(Document, document_id)

    async def list_by_tenant(self, tenant_id: uuid.UUID) -> list[Document]:
        result = await self.db.execute(
            select(Document).where(Document.tenant_id == tenant_id, Document.status != DocumentStatus.DELETED.value)
        )
        return list(result.scalars().all())

    async def update_status(self, document: Document, status: DocumentStatus) -> Document:
        document.status = status.value
        await self.db.commit()
        await self.db.refresh(document)
        return document

    async def soft_delete(self, document: Document) -> Document:
        return await self.update_status(document, DocumentStatus.DELETED)
