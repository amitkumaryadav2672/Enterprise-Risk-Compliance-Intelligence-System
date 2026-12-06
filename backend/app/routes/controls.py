from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import Document, User
from app.schemas.control import (
    ControlAnalyzeRequest,
    ControlAnalyzeResponse,
    ControlAssessmentOut,
    ControlVerifyRequest,
)
from app.services.auth_service import ensure_document_access, get_current_user, scoped_owner_id
from app.services.control_service import (
    analyze_document_controls,
    list_control_assessments,
    verify_control_assessment,
)


router = APIRouter(prefix="/api/v1/controls", tags=["Internal Control Analysis"])


@router.get(
    "",
    response_model=list[ControlAssessmentOut],
    summary="List internal control gap assessments for your uploaded documents",
)
def get_controls(
    document_id: int | None = Query(default=None),
    process_id: int | None = Query(default=None),
    control_category: str | None = Query(default=None),
    effectiveness_status: str | None = Query(default=None),
    limit: int = Query(default=get_settings().default_page_limit, ge=1, le=get_settings().max_page_limit),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ControlAssessmentOut]:
    if document_id is not None:
        ensure_document_access(db.get(Document, document_id), current_user)
    owner_filter = None if current_user.role.lower() in {"admin", "reviewer"} else scoped_owner_id(current_user)
    return list_control_assessments(
        db=db,
        owner_user_id=owner_filter,
        document_id=document_id,
        process_id=process_id,
        control_category=control_category,
        effectiveness_status=effectiveness_status,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/analyze/{document_id}",
    response_model=ControlAnalyzeResponse,
    summary="Run internal control completeness & gap analysis on an uploaded PDF",
)
def analyze_controls(
    document_id: int,
    payload: ControlAnalyzeRequest | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ControlAnalyzeResponse:
    req = payload or ControlAnalyzeRequest()
    return analyze_document_controls(
        db=db,
        document_id=document_id,
        acting_user=current_user,
        focus_category=req.focus_category,
        replace_existing=req.replace_existing,
    )


@router.patch(
    "/{assessment_id}/verify",
    response_model=ControlAssessmentOut,
    summary="Verify or update operating effectiveness of a control assessment",
)
def verify_control(
    assessment_id: int,
    payload: ControlVerifyRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ControlAssessmentOut:
    return verify_control_assessment(
        db=db,
        assessment_id=assessment_id,
        payload=payload,
        acting_user=current_user,
    )
