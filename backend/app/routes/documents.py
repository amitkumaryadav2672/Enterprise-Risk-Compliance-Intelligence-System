import hashlib
import logging
from pathlib import Path
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import AuditLog, Document, DocumentChunk, RiskAssessment, User
from app.schemas.document import (
    DocumentDeleteResponse,
    DocumentDetail,
    DocumentReindexResponse,
    DocumentSimplifyResponse,
    DocumentSummary,
    SeedSamplesResponse,
)
from app.services.auth_service import ensure_document_access, get_current_user
from app.services.embedding_service import index_document_chunks
from app.services.pdf_service import (
    extract_pdf_text_bytes,
    persist_pdf_to_local_dir,
    read_and_validate_pdf_upload,
)
from app.services.risk_service import analyze_document_risks
from app.services.sample_policies import ensure_sample_policy_pdfs
from app.services.simplify_service import simplify_document_content


logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/documents", tags=["Documents"])


def _chunk_count_for(db: Session, document_id: int) -> int:
    return int(
        db.scalar(
            select(func.count(DocumentChunk.id)).where(DocumentChunk.document_id == document_id)
        )
        or 0
    )


def _to_summary(doc: Document, chunk_count: int) -> DocumentSummary:
    return DocumentSummary(
        id=doc.id,
        filename=doc.filename,
        original_filename=doc.original_filename,
        content_type=doc.content_type,
        file_size_bytes=doc.file_size_bytes,
        page_count=doc.page_count,
        chunk_count=chunk_count,
        status=doc.status,
        uploaded_by=doc.uploaded_by,
        uploaded_at=doc.uploaded_at,
    )


def _to_detail(
    doc: Document,
    chunk_count: int,
    risk_findings_count: int = 0,
    analysis_summary: str | None = None,
    processing_warning: str | None = None,
) -> DocumentDetail:
    return DocumentDetail(
        id=doc.id,
        filename=doc.filename,
        original_filename=doc.original_filename,
        content_type=doc.content_type,
        file_size_bytes=doc.file_size_bytes,
        page_count=doc.page_count,
        chunk_count=chunk_count,
        status=doc.status,
        uploaded_by=doc.uploaded_by,
        uploaded_at=doc.uploaded_at,
        extracted_text=doc.extracted_text,
        simplified_explanation=doc.simplified_explanation,
        risk_findings_count=risk_findings_count,
        analysis_summary=analysis_summary or doc.analysis_summary,
        processing_warning=processing_warning,
    )


def _persist_document_record(
    db: Session,
    *,
    original_name: str,
    file_bytes: bytes,
    file_hash: str,
    page_count: int,
    extracted_text: str,
    doc_status: str,
    acting_user: User,
    audit_action: str,
    audit_details: str,
) -> Document:
    """Shared helper to persist PDF bytes in PostgreSQL, write optional local cache, and audit."""
    settings = get_settings()
    stored_filename, stored_path = persist_pdf_to_local_dir(
        settings.upload_path, original_name, file_bytes
    )

    document = Document(
        filename=stored_filename,
        original_filename=original_name,
        file_path=str(stored_path),
        file_hash=file_hash,
        file_data=file_bytes,
        content_type="application/pdf",
        file_size_bytes=len(file_bytes),
        page_count=page_count,
        extracted_text=extracted_text,
        status=doc_status,
        uploaded_by=acting_user.id,
    )
    db.add(document)
    db.flush()
    db.add(
        AuditLog(
            user_id=acting_user.id,
            action=audit_action,
            resource_type="document",
            resource_id=document.id,
            details=audit_details,
        )
    )
    db.commit()
    db.refresh(document)
    return document


def _try_auto_index_and_analyze(
    db: Session,
    document: Document,
    acting_user: User,
    auto_analyze: bool = True,
) -> tuple[int, int, str | None, str | None]:
    """Index chunks and optionally run risk analysis, recording clear status on failures."""
    settings = get_settings()
    if not document.extracted_text.strip():
        document.status = "scanned_or_empty"
        document.analysis_summary = (
            "No selectable text was found in this PDF (it may be scanned or image-only; "
            "OCR is not enabled)."
        )
        db.commit()
        return 0, 0, document.analysis_summary, None

    if not settings.gemini_api_key.strip():
        document.status = "processed"
        db.commit()
        return (
            0,
            0,
            None,
            "GEMINI_API_KEY is not configured; PDF text was extracted without embeddings or AI analysis.",
        )

    chunk_count = 0
    try:
        chunk_count = index_document_chunks(db, document, force=False)
        document.status = "indexed" if chunk_count > 0 else "processed"
        db.commit()
    except HTTPException as exc:
        db.rollback()
        logger.warning("Auto-indexing failed for document #%s: %s", document.id, exc.detail)
        document.status = "processed_indexing_failed"
        db.commit()
        return (
            0,
            0,
            None,
            f"PDF text extracted, but RAG indexing failed ({exc.detail}). Click 'Index' to retry.",
        )
    except Exception:
        db.rollback()
        logger.exception("Unexpected indexing failure for document #%s.", document.id)
        document.status = "processed_indexing_failed"
        db.commit()
        return (
            0,
            0,
            None,
            "PDF text extracted, but RAG indexing failed unexpectedly. Click 'Index' to retry.",
        )

    findings_count = 0
    summary: str | None = None
    if auto_analyze:
        try:
            analysis = analyze_document_risks(
                db=db,
                document_id=document.id,
                acting_user=acting_user,
                replace_existing=True,
            )
            findings_count = analysis.findings_created
            summary = analysis.summary
            document.status = "analyzed"
            document.analysis_summary = summary
            db.commit()
        except HTTPException as exc:
            db.rollback()
            logger.warning("Auto risk analysis failed for document #%s: %s", document.id, exc.detail)
            document.status = "indexed_analysis_failed"
            db.commit()
            return (
                chunk_count,
                0,
                None,
                f"PDF indexed ({chunk_count} chunks), but automatic risk analysis failed ({exc.detail}). Click 'Analyze' to retry.",
            )
        except Exception:
            db.rollback()
            logger.exception("Unexpected risk analysis failure for document #%s.", document.id)
            document.status = "indexed_analysis_failed"
            db.commit()
            return (
                chunk_count,
                0,
                None,
                f"PDF indexed ({chunk_count} chunks), but automatic risk analysis failed. Click 'Analyze' to retry.",
            )

    return chunk_count, findings_count, summary, None


@router.post(
    "/upload",
    response_model=DocumentDetail,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a PDF document, extract text, index embeddings, and auto-analyze risks",
)
def upload_document(
    file: UploadFile = File(...),
    auto_analyze: bool = Query(default=True),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DocumentDetail:
    """Sync route (runs in FastAPI threadpool) so PDF parsing & Gemini calls do not block the event loop."""
    settings = get_settings()
    (
        original_name,
        file_bytes,
        file_hash,
        _,
        page_count,
        extracted_text,
        is_scanned_or_empty,
    ) = read_and_validate_pdf_upload(
        upload_file=file,
        max_size_mb=settings.effective_max_upload_size_mb,
    )

    duplicate = db.scalar(
        select(Document).where(
            Document.uploaded_by == current_user.id,
            Document.file_hash == file_hash,
        )
    )
    if duplicate is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"This identical PDF has already been uploaded as "
                f"'{duplicate.original_filename}' (#{duplicate.id})."
            ),
        )

    doc_status = "scanned_or_empty" if is_scanned_or_empty else "processed"
    document = _persist_document_record(
        db,
        original_name=original_name,
        file_bytes=file_bytes,
        file_hash=file_hash,
        page_count=page_count,
        extracted_text=extracted_text,
        doc_status=doc_status,
        acting_user=current_user,
        audit_action="DOCUMENT_UPLOADED",
        audit_details=f"Uploaded '{original_name}' ({page_count} pages, status={doc_status})",
    )

    chunk_count, findings_count, analysis_summary, warning = _try_auto_index_and_analyze(
        db, document, acting_user=current_user, auto_analyze=auto_analyze
    )
    db.refresh(document)
    return _to_detail(document, chunk_count, findings_count, analysis_summary, warning)


@router.post(
    "/seed-samples",
    response_model=SeedSamplesResponse,
    summary="Load the 5 fictional enterprise policy PDFs for testing",
)
def seed_sample_documents(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SeedSamplesResponse:
    """Generate sample policies in sample_documents/ and ingest any not yet owned by user."""
    sample_paths = ensure_sample_policy_pdfs()

    existing_names = set(
        db.scalars(
            select(Document.original_filename).where(Document.uploaded_by == current_user.id)
        ).all()
    )
    existing_hashes = set(
        db.scalars(
            select(Document.file_hash).where(
                Document.uploaded_by == current_user.id,
                Document.file_hash.is_not(None),
            )
        ).all()
    )
    seeded_docs: list[DocumentSummary] = []
    skipped = 0

    for sample_path in sample_paths:
        content = sample_path.read_bytes()
        file_hash = hashlib.sha256(content).hexdigest()
        if sample_path.name in existing_names or file_hash in existing_hashes:
            skipped += 1
            continue

        page_count, extracted_text = extract_pdf_text_bytes(content)
        document = _persist_document_record(
            db,
            original_name=sample_path.name,
            file_bytes=content,
            file_hash=file_hash,
            page_count=page_count,
            extracted_text=extracted_text,
            doc_status="processed",
            acting_user=current_user,
            audit_action="SAMPLE_DOCUMENT_SEEDED",
            audit_details=f"Loaded sample policy '{sample_path.name}'",
        )

        chunk_count, _, _, _ = _try_auto_index_and_analyze(
            db, document, acting_user=current_user, auto_analyze=False
        )
        db.refresh(document)
        seeded_docs.append(_to_summary(document, chunk_count))

    return SeedSamplesResponse(
        seeded_count=len(seeded_docs),
        skipped_count=skipped,
        documents=seeded_docs,
    )


@router.post(
    "/{document_id}/reindex",
    response_model=DocumentReindexResponse,
    summary="Chunk and embed an uploaded document for RAG retrieval",
)
def reindex_document(
    document_id: int,
    force: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DocumentReindexResponse:
    """Generate vector embeddings for an owned document (skips if already indexed unless force=true)."""
    document = ensure_document_access(db.get(Document, document_id), current_user)
    if not document.extracted_text.strip():
        document.status = "scanned_or_empty"
        db.commit()
        return DocumentReindexResponse(
            id=document.id,
            original_filename=document.original_filename,
            chunk_count=0,
            status=document.status,
        )

    chunk_count = index_document_chunks(db, document, force=force)
    if document.status != "analyzed":
        document.status = "indexed" if chunk_count > 0 else "scanned_or_empty"
    db.add(
        AuditLog(
            user_id=current_user.id,
            action="DOCUMENT_INDEXED",
            resource_type="document",
            resource_id=document.id,
            details=f"Indexed {chunk_count} chunk(s) for '{document.original_filename}'",
        )
    )
    db.commit()
    return DocumentReindexResponse(
        id=document.id,
        original_filename=document.original_filename,
        chunk_count=chunk_count,
        status=document.status,
    )


@router.get(
    "",
    response_model=list[DocumentSummary],
    summary="List uploaded policy documents owned by the authenticated user",
)
def list_documents(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[DocumentSummary]:
    """Return documents owned by the authenticated user (or all for admin)."""
    stmt = select(Document).order_by(Document.uploaded_at.desc(), Document.id.desc())
    if current_user.role != "admin":
        stmt = stmt.where(Document.uploaded_by == current_user.id)
    docs = list(db.scalars(stmt).all())

    if not docs:
        return []

    doc_ids = [doc.id for doc in docs]
    counts = dict(
        db.execute(
            select(DocumentChunk.document_id, func.count(DocumentChunk.id))
            .where(DocumentChunk.document_id.in_(doc_ids))
            .group_by(DocumentChunk.document_id)
        ).all()
    )
    return [_to_summary(doc, int(counts.get(doc.id, 0))) for doc in docs]


@router.get(
    "/{document_id}",
    response_model=DocumentDetail,
    summary="Get document details and extracted text",
)
def get_document(
    document_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DocumentDetail:
    """Retrieve a single owned document and its extracted text by ID."""
    document = ensure_document_access(db.get(Document, document_id), current_user)
    risk_count = int(
        db.scalar(
            select(func.count(RiskAssessment.id)).where(
                RiskAssessment.document_id == document_id
            )
        )
        or 0
    )
    return _to_detail(document, _chunk_count_for(db, document_id), risk_count)


@router.get(
    "/{document_id}/download",
    summary="Download the stored PDF file from persistent database storage",
)
def download_document(
    document_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """Download the original PDF bytes stored in PostgreSQL (or disk fallback)."""
    document = ensure_document_access(db.get(Document, document_id), current_user)
    pdf_bytes = document.file_data
    if pdf_bytes is None and document.file_path:
        path = Path(document.file_path)
        if path.exists():
            pdf_bytes = path.read_bytes()

    if pdf_bytes is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Stored PDF file content is unavailable.",
        )

    safe_name = document.original_filename.replace('"', "")
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{safe_name}"'},
    )


@router.post(
    "/{document_id}/simplify",
    response_model=DocumentSimplifyResponse,
    summary="Simplify and explain an uploaded PDF in clear, plain English",
)
def simplify_document(
    document_id: int,
    force: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DocumentSimplifyResponse:
    """Generate a structured, simple-English explanation of the selected PDF with page citations."""
    return simplify_document_content(
        db=db,
        document_id=document_id,
        acting_user=current_user,
        force=force,
    )


@router.delete(
    "/{document_id}",
    response_model=DocumentDeleteResponse,
    summary="Delete an uploaded document",
)
def delete_document(
    document_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DocumentDeleteResponse:
    """Delete an owned document record, associated chunks/assessments, and local file."""
    document = ensure_document_access(db.get(Document, document_id), current_user)
    original_filename = document.original_filename
    file_path = Path(document.file_path)

    db.delete(document)
    db.add(
        AuditLog(
            user_id=current_user.id,
            action="DOCUMENT_DELETED",
            resource_type="document",
            resource_id=document_id,
            details=f"Deleted '{original_filename}'",
        )
    )
    db.commit()

    file_path.unlink(missing_ok=True)
    return DocumentDeleteResponse(
        id=document_id,
        original_filename=original_filename,
        message="Document deleted successfully.",
    )
