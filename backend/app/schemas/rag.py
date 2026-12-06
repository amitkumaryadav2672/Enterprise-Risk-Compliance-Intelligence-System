from typing import Literal
from pydantic import BaseModel, Field


class RagHistoryTurn(BaseModel):
    """Single prior conversation turn for follow-up context on the same PDF."""

    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1, max_length=4000)


class RagQuestionRequest(BaseModel):
    """Request payload for asking a question strictly grounded in one selected PDF."""

    question: str = Field(..., min_length=2, max_length=2000)
    document_id: int = Field(..., gt=0)
    history: list[RagHistoryTurn] = Field(default_factory=list, max_length=10)
    top_k: int = Field(default=5, ge=1, le=12)


class RagSourceChunk(BaseModel):
    """Retrieved document chunk returned as citation evidence."""

    chunk_id: int
    document_id: int
    document_name: str
    page_number: int | None
    chunk_index: int
    similarity: float
    excerpt: str


class RagAnswerResponse(BaseModel):
    """Grounded RAG answer with retrieved source references."""

    question: str
    answer: str
    model: str
    sources: list[RagSourceChunk]
