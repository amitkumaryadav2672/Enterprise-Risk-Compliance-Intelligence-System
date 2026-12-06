from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Document, User
from app.schemas.rag import RagAnswerResponse, RagQuestionRequest
from app.services.auth_service import ensure_document_access, get_current_user
from app.services.rag_service import answer_policy_question


router = APIRouter(prefix="/api/v1/rag", tags=["GenAI Assistant (RAG)"])


@router.post(
    "/ask",
    response_model=RagAnswerResponse,
    summary="Ask a question grounded strictly in one selected uploaded PDF",
)
def ask_assistant(
    payload: RagQuestionRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RagAnswerResponse:
    """Retrieve chunks ONLY from the selected owned PDF and answer from its content."""
    ensure_document_access(db.get(Document, payload.document_id), current_user)
    return answer_policy_question(
        db=db,
        question=payload.question,
        acting_user=current_user,
        document_id=payload.document_id,
        history=payload.history,
        top_k=payload.top_k,
    )
