import uuid

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.deps import get_current_tenant_from_session, get_ingestion_service, get_relevance_gate
from app.models.document import Document, DocumentStatus
from app.repositories.document_repo import DocumentRepository
from app.schemas.document import DocumentResponse, DocumentUploadResponse
from app.services.extraction import extract_text
from app.services.ingestion_service import IngestionService
from app.services.relevance_gate import RelevanceGate

router = APIRouter(prefix="/documents", tags=["documents"])

MAX_UPLOAD_BYTES = 20 * 1024 * 1024


def _check_upload_size(content: bytes) -> None:
    if len(content) > MAX_UPLOAD_BYTES:
        # 413 as a literal: Starlette renamed its constant for this status code,
        # so referencing either name breaks on the other version.
        raise HTTPException(413, f"File exceeds the {MAX_UPLOAD_BYTES // (1024 * 1024)}MB upload limit")


@router.post("", response_model=DocumentUploadResponse)
async def upload_document(
    file: UploadFile = File(...),
    tenant=Depends(get_current_tenant_from_session),
    db: AsyncSession = Depends(get_db),
    ingestion: IngestionService = Depends(get_ingestion_service),
    relevance: RelevanceGate = Depends(get_relevance_gate),
):
    content = await file.read()
    _check_upload_size(content)
    if tenant.bot_scope.strip():
        # Extraction failures here (corrupt/unsupported file) are swallowed on
        # purpose: we can't judge relevance without a readable excerpt, so we
        # fail open and let the ingestion step below raise the real error —
        # which is already handled and reported as a 400 with the document
        # marked FAILED, instead of surfacing as an unhandled 500 here before
        # any document row even exists.
        try:
            excerpt_text = extract_text(content, file.content_type or "text/plain")
        except Exception:
            excerpt_text = None
        if excerpt_text is not None:
            allowed, reason = await relevance.check(tenant.bot_scope, excerpt_text, tenant.llm_model)
            if not allowed:
                raise HTTPException(
                    status.HTTP_400_BAD_REQUEST,
                    f"Este documento parece não ter relação com o escopo configurado para o assistente: {reason}",
                )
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
    except Exception as exc:  # noqa: BLE001 - see comment below
        # Deliberately broad: extraction libraries raise their own exception
        # types (pypdf's PdfReadError for a corrupt PDF, python-docx's
        # PackageNotFoundError / zipfile.BadZipFile for a corrupt DOCX) and none
        # of them are ValueError. Letting those escape returned an uncaught 500
        # *and* stranded the document row at status="processing" forever, with no
        # way to retry or even see that it had failed.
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
async def list_documents(tenant=Depends(get_current_tenant_from_session), db: AsyncSession = Depends(get_db)):
    documents = await DocumentRepository(db).list_by_tenant(tenant.id)
    return [DocumentResponse.model_validate(d) for d in documents]


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(
    document_id: uuid.UUID,
    tenant=Depends(get_current_tenant_from_session),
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
    tenant=Depends(get_current_tenant_from_session),
    db: AsyncSession = Depends(get_db),
    ingestion: IngestionService = Depends(get_ingestion_service),
    relevance: RelevanceGate = Depends(get_relevance_gate),
):
    repo = DocumentRepository(db)
    document = await repo.get_by_id(document_id)
    if document is None or document.tenant_id != tenant.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")
    content = await file.read()
    _check_upload_size(content)
    if tenant.bot_scope.strip():
        # See the matching comment in upload_document: fail open on extraction
        # errors here and let the ingestion step's own error handling below
        # report the real problem as a 400 with the document marked FAILED.
        try:
            excerpt_text = extract_text(content, document.content_type)
        except Exception:
            excerpt_text = None
        if excerpt_text is not None:
            allowed, reason = await relevance.check(tenant.bot_scope, excerpt_text, tenant.llm_model)
            if not allowed:
                raise HTTPException(
                    status.HTTP_400_BAD_REQUEST,
                    f"Este documento parece não ter relação com o escopo configurado para o assistente: {reason}",
                )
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
    except Exception as exc:  # noqa: BLE001 - see comment below
        # Deliberately broad: extraction libraries raise their own exception
        # types (pypdf's PdfReadError for a corrupt PDF, python-docx's
        # PackageNotFoundError / zipfile.BadZipFile for a corrupt DOCX) and none
        # of them are ValueError. Letting those escape returned an uncaught 500
        # *and* stranded the document row at status="processing" forever, with no
        # way to retry or even see that it had failed.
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
