from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Document, User
from app.schemas.risk import (
    AnalyzeDocumentRequest,
    AnalyzeDocumentResponse,
    ApprovalDecisionRequest,
    RiskAssessmentOut,
    RiskHeatmapResponse,
    RiskReviewUpdateRequest,
)
from app.services.auth_service import ensure_document_access, get_current_user, require_roles
from app.services.risk_service import (
    analyze_document_risks,
    get_risk_heatmap_summary,
    list_risk_assessments,
    record_approval_decision,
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
    status: str | None = Query(default=None),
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
        status_filter=status,
    )


@router.get(
    "/heatmap",
    response_model=RiskHeatmapResponse,
    summary="Return 5x5 risk heatmap matrix, category/severity distributions, and assessments",
)
def get_risk_heatmap(
    risk_category: str | None = Query(default=None),
    risk_level: str | None = Query(default=None),
    status: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RiskHeatmapResponse:
    """Aggregate 5x5 likelihood x impact heatmap scoped to authenticated user."""
    owner_filter = None if current_user.role == "admin" else current_user.id
    return get_risk_heatmap_summary(
        db=db,
        owner_user_id=owner_filter,
        risk_category=risk_category,
        risk_level=risk_level,
        status_filter=status,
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
    summary="Review controls, adjust inherent/residual scores, and update a risk finding",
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


@router.get(
    "/approvals",
    response_model=list[RiskAssessmentOut],
    summary="List risk findings and approval histories for HITL governance queue",
)
def list_approval_queue(
    status: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[RiskAssessmentOut]:
    """Reviewers and Admins inspect all workspace findings; Analysts see their own findings."""
    owner_filter = (
        None
        if current_user.role.lower() in ("admin", "reviewer")
        else current_user.id
    )
    return list_risk_assessments(db=db, owner_user_id=owner_filter, status_filter=status)


@router.post(
    "/{assessment_id}/decision",
    response_model=RiskAssessmentOut,
    summary="Approve, reject, or request changes on a risk finding (Reviewer/Admin only)",
)
def submit_approval_decision(
    assessment_id: int,
    payload: ApprovalDecisionRequest,
    reviewer_user: User = Depends(require_roles("admin", "reviewer")),
    db: Session = Depends(get_db),
) -> RiskAssessmentOut:
    """Enforce RBAC so only authorized Reviewer or Administrator roles finalize approval decisions."""
    return record_approval_decision(
        db=db,
        assessment_id=assessment_id,
        payload=payload,
        acting_user=reviewer_user,
    )
