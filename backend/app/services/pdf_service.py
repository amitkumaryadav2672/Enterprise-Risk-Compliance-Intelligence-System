import hashlib
from pathlib import Path
from uuid import uuid4
import fitz  # PyMuPDF
from fastapi import HTTPException, UploadFile, status


PDF_MAGIC_HEADER = b"%PDF-"


def read_and_validate_pdf_upload(
    upload_file: UploadFile,
    max_size_mb: int,
) -> tuple[str, bytes, str, int, int, str, bool]:
    """Validate an uploaded PDF and extract text via PyMuPDF without blocking async loops.

    Returns:
        (original_name, file_bytes, file_hash, file_size_bytes,
         page_count, extracted_text, is_scanned_or_empty)
    """
    original_name = Path(upload_file.filename or "").name
    if not original_name.lower().endswith(".pdf"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only PDF files (.pdf) are supported.",
        )

    content = upload_file.file.read()
    file_size_bytes = len(content)
    if file_size_bytes == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded PDF file is empty.",
        )

    max_bytes = max_size_mb * 1024 * 1024
    if file_size_bytes > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds maximum allowed size of {max_size_mb} MB.",
        )

    if not content.startswith(PDF_MAGIC_HEADER):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid PDF file header.",
        )

    file_hash = hashlib.sha256(content).hexdigest()
    try:
        page_count, extracted_text = extract_pdf_text_bytes(content)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Failed to read PDF document: {exc}",
        ) from exc

    is_scanned_or_empty = page_count > 0 and not extracted_text.strip()
    return (
        original_name,
        content,
        file_hash,
        file_size_bytes,
        page_count,
        extracted_text,
        is_scanned_or_empty,
    )


def persist_pdf_to_local_dir(upload_dir: Path, original_name: str, content: bytes) -> tuple[str, Path]:
    """Store a local copy of PDF bytes (primary persistence remains PostgreSQL file_data)."""
    upload_dir.mkdir(parents=True, exist_ok=True)
    stored_filename = f"{uuid4().hex}_{original_name}"
    stored_path = upload_dir / stored_filename
    stored_path.write_bytes(content)
    return stored_filename, stored_path


def extract_pdf_text_bytes(pdf_bytes: bytes) -> tuple[int, str]:
    """Extract plain text page-by-page from raw PDF bytes using PyMuPDF."""
    with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
        page_count = len(doc)
        pages: list[str] = []
        for idx, page in enumerate(doc, start=1):
            raw = page.get_text("text")
            # Strip lone UTF-16 surrogates and null bytes from malformed PDF fonts.
            text = raw.encode("utf-8", errors="ignore").decode("utf-8").replace("\x00", "").strip()
            if text:
                pages.append(f"[Page {idx}]\n{text}")
        return page_count, "\n\n".join(pages)


def extract_pdf_text(pdf_path: Path) -> tuple[int, str]:
    """Extract plain text page-by-page from a PDF file path using PyMuPDF."""
    return extract_pdf_text_bytes(pdf_path.read_bytes())
