import hashlib
import logging
from datetime import datetime
from http import HTTPStatus
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, selectinload
from starlette.concurrency import run_in_threadpool

from app.config import BACKEND_DIR, settings
from app.database.database import get_db
from app.database.models import Document, DocumentChunk
from app.services.chunk_service import TextChunk, split_pages_into_chunks
from app.services.embedding_service import EmbeddingServiceError
from app.services.pdf_service import (
    InvalidPDFError,
    NoExtractableTextError,
    extract_pdf_pages,
)
from app.services.vector_service import (
    VectorStoreError,
    delete_document_vectors,
    index_document,
)


logger = logging.getLogger(__name__)
router = APIRouter(prefix="/documents", tags=["documents"])
UPLOAD_DIR = BACKEND_DIR / "uploads"


class DocumentSummary(BaseModel):
    id: str
    filename: str
    status: str
    uploaded_at: datetime
    chunk_count: int

    model_config = ConfigDict(from_attributes=True)


def _to_summary(document: Document) -> DocumentSummary:
    return DocumentSummary(
        id=document.id,
        filename=document.filename,
        status=document.status,
        uploaded_at=document.uploaded_at,
        chunk_count=len(document.chunks),
    )


def _remove_file(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        logger.exception("Failed to remove uncommitted document file: %s", path)


def _commit_document_status(db: Session, document: Document) -> None:
    try:
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        logger.exception("Failed to update document status for %s", document.id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="The document status could not be saved.",
        ) from exc


async def _index_saved_document(db: Session, document: Document) -> DocumentSummary:
    chunks = [
        TextChunk(
            chunk_index=chunk.chunk_index,
            page_number=chunk.page_number,
            start_char=chunk.start_char,
            content=chunk.content,
        )
        for chunk in document.chunks
    ]
    try:
        await run_in_threadpool(
            index_document,
            document.id,
            document.filename,
            chunks,
        )
    except (EmbeddingServiceError, VectorStoreError) as exc:
        document.status = "indexing_failed"
        _commit_document_status(db, document)
        logger.exception("Local vector indexing failed for document %s", document.id)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                f"Document {document.id} was saved, but local indexing failed. "
                f"Retry with POST /api/documents/{document.id}/index."
            ),
        ) from exc

    document.status = "ready"
    _commit_document_status(db, document)
    return _to_summary(document)


@router.post("", response_model=DocumentSummary, status_code=status.HTTP_201_CREATED)
async def upload_document(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> DocumentSummary:
    original_filename = Path(file.filename or "").name
    if not original_filename or Path(original_filename).suffix.lower() != ".pdf":
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Only PDF files are accepted.",
        )
    if len(original_filename) > 255:
        raise HTTPException(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            detail="The filename must be 255 characters or fewer.",
        )

    content = await file.read(settings.max_upload_size_bytes + 1)
    if len(content) > settings.max_upload_size_bytes:
        raise HTTPException(
            status_code=HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
            detail=(
                "PDF exceeds the "
                f"{settings.max_upload_size_bytes / (1024 * 1024):g} MB upload limit."
            ),
        )
    if b"%PDF-" not in content[:1024]:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="The uploaded file does not have a valid PDF signature.",
        )

    sha256 = hashlib.sha256(content).hexdigest()
    existing = db.scalar(select(Document).where(Document.sha256 == sha256))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"'{existing.filename}' has already been uploaded.",
        )

    try:
        pages = extract_pdf_pages(content)
    except (InvalidPDFError, NoExtractableTextError) as exc:
        raise HTTPException(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc

    chunks = split_pages_into_chunks(pages)
    stored_filename = f"{uuid4().hex}.pdf"
    stored_path = UPLOAD_DIR / stored_filename
    try:
        UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
        stored_path.write_bytes(content)
    except OSError as exc:
        _remove_file(stored_path)
        logger.exception("Failed to store uploaded PDF")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="The PDF could not be stored. Please retry.",
        ) from exc

    document = Document(
        filename=original_filename,
        stored_filename=stored_filename,
        sha256=sha256,
        status="indexing",
        chunks=[
            DocumentChunk(
                chunk_index=chunk.chunk_index,
                page_number=chunk.page_number,
                start_char=chunk.start_char,
                content=chunk.content,
            )
            for chunk in chunks
        ],
    )
    db.add(document)
    try:
        db.commit()
        db.refresh(document)
    except IntegrityError as exc:
        db.rollback()
        _remove_file(stored_path)
        if db.scalar(select(Document.id).where(Document.sha256 == sha256)) is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This PDF has already been uploaded.",
            ) from exc
        logger.exception("Failed to save PDF metadata and chunks")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="The PDF was processed but could not be added to the library.",
        ) from exc
    except SQLAlchemyError as exc:
        db.rollback()
        _remove_file(stored_path)
        logger.exception("Failed to save PDF metadata and chunks")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="The PDF was processed but could not be added to the library.",
        ) from exc

    return await _index_saved_document(db, document)


@router.get("", response_model=list[DocumentSummary])
def list_documents(db: Session = Depends(get_db)) -> list[DocumentSummary]:
    documents = db.scalars(
        select(Document)
        .options(selectinload(Document.chunks))
        .order_by(Document.uploaded_at.desc())
    ).all()
    return [_to_summary(document) for document in documents]


@router.post("/{document_id}/index", response_model=DocumentSummary)
async def reindex_document(
    document_id: str,
    db: Session = Depends(get_db),
) -> DocumentSummary:
    document = db.scalar(
        select(Document)
        .options(selectinload(Document.chunks))
        .where(Document.id == document_id)
    )
    if document is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Document not found."
        )
    if document.status == "ready":
        return _to_summary(document)
    if document.status == "deleting":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This document is being deleted and cannot be reindexed.",
        )

    document.status = "indexing"
    _commit_document_status(db, document)
    return await _index_saved_document(db, document)


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(document_id: str, db: Session = Depends(get_db)) -> Response:
    document = db.get(Document, document_id)
    if document is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Document not found."
        )

    previous_status = document.status
    if previous_status != "deleting":
        document.status = "deleting"
        _commit_document_status(db, document)

    try:
        delete_document_vectors(document_id)
    except VectorStoreError as exc:
        logger.exception("Failed to remove vectors for document %s", document_id)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Document deletion is pending because its vectors could not be "
                "removed. Retry this DELETE request."
            ),
        ) from exc

    stored_filename = Path(document.stored_filename)
    if stored_filename.name != document.stored_filename:
        logger.error("Unsafe stored filename for document %s", document_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=(
                "Document deletion is pending because the stored PDF path is "
                "invalid. Resolve the stored path before retrying."
            ),
        )

    try:
        (UPLOAD_DIR / stored_filename).unlink(missing_ok=True)
    except OSError as exc:
        logger.exception("Failed to remove PDF for document %s", document_id)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Document deletion is pending because the PDF could not be "
                "removed. Retry this DELETE request."
            ),
        ) from exc

    db.delete(document)
    try:
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        logger.exception("Failed to remove document record %s", document_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=(
                "Document cleanup completed, but its database record could not "
                "be removed. Retry this DELETE request."
            ),
        ) from exc

    return Response(status_code=status.HTTP_204_NO_CONTENT)
