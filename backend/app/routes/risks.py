from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Document, User
from app.schemas.risk import (
    AnalyzeDocumentRequest,
    AnalyzeDocumentResponse,
    RiskAssessmentOut,
    RiskReviewUpdateRequest,
)
from app.services.auth_service import ensure_document_access, get_current_user
from app.services.risk_service import (
    analyze_document_risks,
    list_risk_assessments,
    update_risk_review,
)


router = APIRouter(prefix="/api/v1/risks", tags=["Risk & Control Assessment"])


@router.get(
    "",
    response_model=list[RiskAssessmentOut],
    summary="List risk assessments for your uploaded documents",
)
def get_risks(
    document_id: int | None = Query(default=None),
    risk_category: str | None = Query(default=None),
    risk_level: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[RiskAssessmentOut]:
    """Return risk assessments owned by the authenticated user (or all for admin)."""
    if document_id is not None:
        ensure_document_access(db.get(Document, document_id), current_user)

    owner_filter = None if current_user.role == "admin" else current_user.id
    return list_risk_assessments(
        db=db,
        owner_user_id=owner_filter,
        document_id=document_id,
        risk_category=risk_category,
        risk_level=risk_level,
    )


@router.post(
    "/analyze/{document_id}",
    response_model=AnalyzeDocumentResponse,
    summary="Run Gemini AI inherent risk & internal control analysis on a document",
)
def analyze_document(
    document_id: int,
    payload: AnalyzeDocumentRequest | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AnalyzeDocumentResponse:
    """Analyze an owned document using Gemini + control checklist and persist findings."""
    req = payload or AnalyzeDocumentRequest()
    return analyze_document_risks(
        db=db,
        document_id=document_id,
        acting_user=current_user,
        process_name=req.process_name,
        replace_existing=req.replace_existing,
    )


@router.patch(
    "/{assessment_id}",
    response_model=RiskAssessmentOut,
    summary="Review controls, adjust inherent/residual scores, and approve or reject a risk",
)
def review_risk_assessment(
    assessment_id: int,
    payload: RiskReviewUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RiskAssessmentOut:
    """Human-in-the-loop review endpoint requiring document ownership."""
    return update_risk_review(
        db=db,
        assessment_id=assessment_id,
        payload=payload,
        acting_user=current_user,
    )
