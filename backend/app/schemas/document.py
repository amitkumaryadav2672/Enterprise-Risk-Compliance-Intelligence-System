from datetime import datetime
from pydantic import BaseModel, ConfigDict


class DocumentSummary(BaseModel):
    """Document metadata returned in list and upload responses."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    filename: str
    original_filename: str
    content_type: str
    file_size_bytes: int
    page_count: int
    chunk_count: int = 0
    status: str
    uploaded_by: int | None = None
    uploaded_at: datetime


class DocumentDetail(DocumentSummary):
    """Full document record including extracted text and auto-analysis summary."""

    extracted_text: str
    simplified_explanation: str | None = None
    risk_findings_count: int = 0
    analysis_summary: str | None = None
    processing_warning: str | None = None


class DocumentSimplifyResponse(BaseModel):
    """Plain-English simplified explanation of an uploaded PDF."""

    id: int
    original_filename: str
    simplified_explanation: str
    cached: bool = False
    model: str


class DocumentDeleteResponse(BaseModel):
    """Confirmation returned after deleting a document."""

    id: int
    original_filename: str
    message: str


class DocumentReindexResponse(BaseModel):
    """Confirmation returned after chunking and embedding a document."""

    id: int
    original_filename: str
    chunk_count: int
    status: str


class SeedSamplesResponse(BaseModel):
    """Summary of sample enterprise policy PDFs ingested into the database."""

    seeded_count: int
    skipped_count: int
    documents: list[DocumentSummary]
