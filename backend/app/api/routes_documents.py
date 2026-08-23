"""Document endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.mappers import document_to_response
from app.config import Settings, get_settings
from app.database.session import get_session
from app.logging_config import get_logger
from app.schemas.api import DocumentListResponse, DocumentResponse, UploadResponse
from app.services.document_service import DocumentService, UploadRejected

log = get_logger(__name__)

# Starlette renamed these constants between versions; the numeric codes are stable.
HTTP_413_CONTENT_TOO_LARGE = 413
HTTP_422_UNPROCESSABLE_CONTENT = 422

router = APIRouter(prefix="/api/documents", tags=["documents"])


def get_document_service() -> DocumentService:
    return DocumentService()


@router.post(
    "/upload",
    response_model=UploadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload and index a document",
)
async def upload_document(
    file: UploadFile = File(...),
    session: AsyncSession = Depends(get_session),
    service: DocumentService = Depends(get_document_service),
    settings: Settings = Depends(get_settings),
) -> UploadResponse:
    if not file.filename:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "A filename is required")

    # Read with a hard ceiling so an oversized upload cannot exhaust memory.
    limit = settings.max_upload_bytes
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(
            HTTP_413_CONTENT_TOO_LARGE,
            f"File exceeds the {settings.max_upload_size_mb} MB limit",
        )

    duplicate = None
    try:
        import hashlib

        existing = await service.find_by_hash(session, hashlib.sha256(data).hexdigest())
        duplicate = existing.id if existing else None

        result = await service.ingest(session, file.filename, data)
        await session.commit()
    except UploadRejected as exc:
        await session.rollback()
        raise HTTPException(HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        await session.rollback()
        log.exception("upload_failed", filename=file.filename)
        raise HTTPException(
            status.HTTP_500_INTERNAL_SERVER_ERROR, f"Upload failed: {exc}"
        ) from exc

    return UploadResponse(
        document=document_to_response(result.document),
        chunk_count=result.chunk_count,
        warnings=result.warnings,
        duplicate_of=duplicate,
    )


@router.get("", response_model=DocumentListResponse, summary="List documents")
async def list_documents(
    session: AsyncSession = Depends(get_session),
    service: DocumentService = Depends(get_document_service),
) -> DocumentListResponse:
    documents = await service.list_documents(session)
    return DocumentListResponse(
        documents=[document_to_response(d) for d in documents], count=len(documents)
    )


@router.get("/{document_id}", response_model=DocumentResponse, summary="Get one document")
async def get_document(
    document_id: str,
    session: AsyncSession = Depends(get_session),
    service: DocumentService = Depends(get_document_service),
) -> DocumentResponse:
    document = await service.get_document(session, document_id)
    if document is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"No document with id {document_id}")
    return document_to_response(document)


@router.delete(
    "/{document_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete a document"
)
async def delete_document(
    document_id: str,
    session: AsyncSession = Depends(get_session),
    service: DocumentService = Depends(get_document_service),
) -> None:
    deleted = await service.delete_document(session, document_id)
    if not deleted:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"No document with id {document_id}")
    await session.commit()
