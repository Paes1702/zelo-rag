import uuid

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.deps import get_ingestion_service, get_tenant_by_admin_key
from app.models.document import Document, DocumentStatus
from app.repositories.document_repo import DocumentRepository
from app.schemas.document import DocumentResponse, DocumentUploadResponse
from app.services.ingestion_service import IngestionService

router = APIRouter(prefix="/documents", tags=["documents"])


@router.post("", response_model=DocumentUploadResponse)
async def upload_document(
    file: UploadFile = File(...),
    tenant=Depends(get_tenant_by_admin_key),
    db: AsyncSession = Depends(get_db),
    ingestion: IngestionService = Depends(get_ingestion_service),
):
    content = await file.read()
    repo = DocumentRepository(db)
    document = await repo.create(
        Document(
            tenant_id=tenant.id,
            title=file.filename or "documento",
            filename=file.filename or "documento",
            content_type=file.content_type or "text/plain",
        )
    )
    try:
        chunks_indexed = await ingestion.ingest_document(
            tenant_id=tenant.id,
            document_id=document.id,
            title=document.title,
            content=content,
            content_type=document.content_type,
            chunk_size=tenant.chunk_size,
            chunk_overlap=tenant.chunk_overlap,
        )
    except ValueError as exc:
        await repo.update_status(document, DocumentStatus.FAILED)
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc

    document = await repo.update_status(document, DocumentStatus.READY)
    return DocumentUploadResponse(
        id=document.id,
        title=document.title,
        filename=document.filename,
        content_type=document.content_type,
        status=document.status,
        chunks_indexed=chunks_indexed,
    )


@router.get("", response_model=list[DocumentResponse])
async def list_documents(tenant=Depends(get_tenant_by_admin_key), db: AsyncSession = Depends(get_db)):
    documents = await DocumentRepository(db).list_by_tenant(tenant.id)
    return [DocumentResponse.model_validate(d) for d in documents]


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(
    document_id: uuid.UUID,
    tenant=Depends(get_tenant_by_admin_key),
    db: AsyncSession = Depends(get_db),
    ingestion: IngestionService = Depends(get_ingestion_service),
):
    repo = DocumentRepository(db)
    document = await repo.get_by_id(document_id)
    if document is None or document.tenant_id != tenant.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")
    await ingestion.remove_document(tenant.id, document.id)
    await repo.soft_delete(document)


@router.post("/{document_id}/reindex", response_model=DocumentUploadResponse)
async def reindex_document(
    document_id: uuid.UUID,
    file: UploadFile = File(...),
    tenant=Depends(get_tenant_by_admin_key),
    db: AsyncSession = Depends(get_db),
    ingestion: IngestionService = Depends(get_ingestion_service),
):
    repo = DocumentRepository(db)
    document = await repo.get_by_id(document_id)
    if document is None or document.tenant_id != tenant.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")
    content = await file.read()
    await ingestion.remove_document(tenant.id, document.id)
    try:
        chunks_indexed = await ingestion.ingest_document(
            tenant_id=tenant.id,
            document_id=document.id,
            title=document.title,
            content=content,
            content_type=document.content_type,
            chunk_size=tenant.chunk_size,
            chunk_overlap=tenant.chunk_overlap,
        )
    except ValueError as exc:
        await repo.update_status(document, DocumentStatus.FAILED)
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc

    document = await repo.update_status(document, DocumentStatus.READY)
    return DocumentUploadResponse(
        id=document.id,
        title=document.title,
        filename=document.filename,
        content_type=document.content_type,
        status=document.status,
        chunks_indexed=chunks_indexed,
    )
