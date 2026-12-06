import logging
import math
import re
from dataclasses import dataclass
import numpy as np
from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from app.models import Document, DocumentChunk
from app.services.gemini_client import embed_text, embed_texts

logger = logging.getLogger(__name__)


PAGE_MARKER_RE = re.compile(r"^\[Page (\d+)\]\s*\n?", re.MULTILINE)


@dataclass
class RetrievedChunk:
    """Ranked document chunk returned by semantic similarity search."""

    chunk_id: int
    document_id: int
    document_name: str
    page_number: int | None
    chunk_index: int
    content: str
    similarity: float


def chunk_document_text(
    extracted_text: str,
    chunk_size: int = 850,
    overlap: int = 150,
) -> list[tuple[int | None, str]]:
    """Split extracted PDF text into overlapping chunks while preserving page numbers."""
    if not extracted_text.strip():
        return []

    matches = list(PAGE_MARKER_RE.finditer(extracted_text))
    sections: list[tuple[int | None, str]] = []

    if not matches:
        sections.append((None, extracted_text.strip()))
    else:
        for idx, match in enumerate(matches):
            page_num = int(match.group(1))
            start = match.end()
            end = matches[idx + 1].start() if idx + 1 < len(matches) else len(extracted_text)
            body = extracted_text[start:end].strip()
            if body:
                sections.append((page_num, body))

    chunks: list[tuple[int | None, str]] = []
    step = max(1, chunk_size - overlap)
    for page_num, section_text in sections:
        if len(section_text) <= chunk_size:
            chunks.append((page_num, section_text))
            continue

        pos = 0
        while pos < len(section_text):
            piece = section_text[pos : pos + chunk_size].strip()
            if piece:
                chunks.append((page_num, piece))
            if pos + chunk_size >= len(section_text):
                break
            pos += step

    return chunks


def index_document_chunks(db: Session, document: Document, force: bool = False) -> int:
    """Chunk a document's text, generate embeddings, and store them without duplicating chunks."""
    existing_count = int(
        db.scalar(
            select(func.count(DocumentChunk.id)).where(DocumentChunk.document_id == document.id)
        )
        or 0
    )
    if existing_count > 0 and not force:
        return existing_count

    parsed_chunks = chunk_document_text(document.extracted_text)
    if not parsed_chunks:
        db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document.id))
        db.commit()
        return 0

    vectors = embed_texts([content for _, content in parsed_chunks], task_type="RETRIEVAL_DOCUMENT")

    db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document.id))
    for idx, ((page_num, content), vector) in enumerate(zip(parsed_chunks, vectors)):
        db.add(
            DocumentChunk(
                document_id=document.id,
                chunk_index=idx,
                page_number=page_num,
                content=content,
                embedding=vector,
            )
        )

    db.commit()
    return len(parsed_chunks)


def _pgvector_is_active(db: Session) -> bool:
    if db.bind is None or db.bind.dialect.name != "postgresql":
        return False
    return bool(
        db.execute(
            text(
                """
                SELECT EXISTS (
                    SELECT 1 FROM pg_extension WHERE extname = 'vector'
                ) AND EXISTS (
                    SELECT 1
                    FROM information_schema.columns
                    WHERE table_schema = current_schema()
                      AND table_name = 'document_chunks'
                      AND column_name = 'embedding'
                      AND udt_name = 'vector'
                )
                """
            )
        ).scalar()
    )


def _cosine_similarity(vec_a: np.ndarray, vec_b: list[float] | np.ndarray | None) -> float:
    if vec_b is None:
        return 0.0
    b = np.asarray(vec_b, dtype=np.float32)
    if b.size == 0:
        return 0.0
    denom = float(np.linalg.norm(vec_a) * np.linalg.norm(b))
    if denom == 0.0:
        return 0.0
    return float(np.dot(vec_a, b) / denom)


def retrieve_similar_chunks(
    db: Session,
    query: str,
    owner_user_id: int | None = None,
    document_id: int | None = None,
    top_k: int = 5,
) -> list[RetrievedChunk]:
    """Retrieve relevant chunks scoped to owner_user_id using pgvector or NumPy cosine similarity."""
    query_vector = embed_text(query, task_type="RETRIEVAL_QUERY")

    if _pgvector_is_active(db):
        try:
            distance_expr = DocumentChunk.embedding.cosine_distance(query_vector)
            stmt = (
                select(DocumentChunk, Document.original_filename, distance_expr.label("distance"))
                .join(Document, Document.id == DocumentChunk.document_id)
                .where(DocumentChunk.embedding.is_not(None))
            )
            if owner_user_id is not None:
                stmt = stmt.where(Document.uploaded_by == owner_user_id)
            if document_id is not None:
                stmt = stmt.where(DocumentChunk.document_id == document_id)
            stmt = stmt.order_by(distance_expr).limit(top_k)

            rows = db.execute(stmt).all()
            results: list[RetrievedChunk] = []
            for chunk, doc_name, distance in rows:
                if distance is None or math.isnan(float(distance)):
                    continue
                results.append(
                    RetrievedChunk(
                        chunk_id=chunk.id,
                        document_id=chunk.document_id,
                        document_name=doc_name,
                        page_number=chunk.page_number,
                        chunk_index=chunk.chunk_index,
                        content=chunk.content,
                        similarity=round(max(0.0, 1.0 - float(distance)), 4),
                    )
                )
            return results
        except Exception as exc:
            logger.warning("pgvector similarity query failed; falling back to NumPy: %s", exc)
            db.rollback()

    stmt = (
        select(DocumentChunk, Document.original_filename)
        .join(Document, Document.id == DocumentChunk.document_id)
        .where(DocumentChunk.embedding.is_not(None))
    )
    if owner_user_id is not None:
        stmt = stmt.where(Document.uploaded_by == owner_user_id)
    if document_id is not None:
        stmt = stmt.where(DocumentChunk.document_id == document_id)

    rows = db.execute(stmt).all()
    q_arr = np.asarray(query_vector, dtype=np.float32)
    scored: list[RetrievedChunk] = []
    for chunk, doc_name in rows:
        sim = _cosine_similarity(q_arr, chunk.embedding)
        scored.append(
            RetrievedChunk(
                chunk_id=chunk.id,
                document_id=chunk.document_id,
                document_name=doc_name,
                page_number=chunk.page_number,
                chunk_index=chunk.chunk_index,
                content=chunk.content,
                similarity=round(sim, 4),
            )
        )

    scored.sort(key=lambda item: item.similarity, reverse=True)
    return scored[:top_k]
