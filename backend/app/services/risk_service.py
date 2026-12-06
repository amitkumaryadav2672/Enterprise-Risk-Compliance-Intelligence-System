from datetime import datetime, timezone
from fastapi import HTTPException, status
from pydantic import ValidationError
from sqlalchemy import delete, select
from sqlalchemy.orm import Session, joinedload

from app.models import (
    AuditLog,
    BusinessProcess,
    ControlGap,
    Document,
    Recommendation,
    RiskAssessment,
    User,
)
from app.prompts.risk_prompt import (
    RISK_ANALYSIS_SYSTEM_PROMPT,
    build_risk_analysis_user_prompt,
)
from app.schemas.risk import (
    AnalyzeDocumentResponse,
    LlmRiskAnalysisPayload,
    RiskAssessmentOut,
    RiskReviewUpdateRequest,
)
from app.services.auth_service import ensure_document_access
from app.services.gemini_client import generate_json


def compute_risk_level(score: int) -> str:
    """Map Likelihood x Impact (1-25) to standardized risk level."""
    if score <= 4:
        return "Low"
    if score <= 9:
        return "Medium"
    if score <= 16:
        return "High"
    return "Critical"


def serialize_assessment(assessment: RiskAssessment) -> RiskAssessmentOut:
    """Convert ORM RiskAssessment into API response schema."""
    inherent_l = assessment.inherent_likelihood or assessment.likelihood
    inherent_i = assessment.inherent_impact or assessment.impact
    inherent_s = assessment.inherent_score or (inherent_l * inherent_i)
    inherent_lvl = assessment.inherent_level or compute_risk_level(inherent_s)

    return RiskAssessmentOut(
        id=assessment.id,
        document_id=assessment.document_id,
        document_name=assessment.document.original_filename if assessment.document else "",
        process_name=assessment.process.process_name if assessment.process else None,
        risk_category=assessment.risk_category,
        risk_description=assessment.risk_description,
        likelihood=assessment.likelihood,
        impact=assessment.impact,
        risk_score=assessment.risk_score,
        risk_level=assessment.risk_level,
        inherent_likelihood=inherent_l,
        inherent_impact=inherent_i,
        inherent_score=inherent_s,
        inherent_level=inherent_lvl,
        control_effectiveness=assessment.control_effectiveness,
        residual_likelihood=assessment.residual_likelihood,
        residual_impact=assessment.residual_impact,
        residual_score=assessment.residual_score,
        residual_level=assessment.residual_level,
        confidence=assessment.confidence,
        status=assessment.status,
        reviewer_notes=assessment.reviewer_notes,
        reviewed_by=assessment.reviewed_by,
        reviewed_at=assessment.reviewed_at,
        control_gaps=list(assessment.control_gaps),
        recommendations=list(assessment.recommendations),
        created_at=assessment.created_at,
        updated_at=assessment.updated_at,
    )


def _get_or_create_process(db: Session, process_name: str | None) -> BusinessProcess | None:
    if not process_name or not process_name.strip():
        return None
    clean_name = process_name.strip()
    existing = db.scalar(
        select(BusinessProcess).where(BusinessProcess.process_name == clean_name)
    )
    if existing is not None:
        return existing
    created = BusinessProcess(process_name=clean_name, description=f"Process: {clean_name}")
    db.add(created)
    db.flush()
    return created


def list_risk_assessments(
    db: Session,
    owner_user_id: int | None = None,
    document_id: int | None = None,
    risk_category: str | None = None,
    risk_level: str | None = None,
) -> list[RiskAssessmentOut]:
    """List persisted risk assessments scoped to owner_user_id with optional filters."""
    stmt = (
        select(RiskAssessment)
        .join(Document, Document.id == RiskAssessment.document_id)
        .options(
            joinedload(RiskAssessment.document),
            joinedload(RiskAssessment.process),
            joinedload(RiskAssessment.control_gaps),
            joinedload(RiskAssessment.recommendations),
        )
        .order_by(RiskAssessment.risk_score.desc(), RiskAssessment.id.desc())
    )
    if owner_user_id is not None:
        stmt = stmt.where(Document.uploaded_by == owner_user_id)
    if document_id is not None:
        stmt = stmt.where(RiskAssessment.document_id == document_id)
    if risk_category:
        stmt = stmt.where(RiskAssessment.risk_category == risk_category)
    if risk_level:
        stmt = stmt.where(RiskAssessment.risk_level == risk_level)

    items = list(db.scalars(stmt).unique().all())
    return [serialize_assessment(item) for item in items]


def analyze_document_risks(
    db: Session,
    document_id: int,
    acting_user: User,
    process_name: str | None = None,
    replace_existing: bool = True,
) -> AnalyzeDocumentResponse:
    """Run structured Gemini inherent-risk & control analysis on an owned document."""
    document = ensure_document_access(db.get(Document, document_id), acting_user)
    if not document.extracted_text.strip():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                "Document contains no selectable text to analyze "
                "(it may be scanned or image-only; OCR is not enabled)."
            ),
        )

    user_prompt = build_risk_analysis_user_prompt(
        document_name=document.original_filename,
        document_text=document.extracted_text,
    )
    raw_json = generate_json(
        system_prompt=RISK_ANALYSIS_SYSTEM_PROMPT,
        user_prompt=user_prompt,
        temperature=0.1,
    )

    try:
        parsed = LlmRiskAnalysisPayload.model_validate(raw_json)
    except ValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"AI output failed Pydantic schema validation: {exc}",
        ) from exc

    if replace_existing:
        db.execute(delete(RiskAssessment).where(RiskAssessment.document_id == document.id))
        db.flush()

    process = _get_or_create_process(db, process_name)
    created_ids: list[int] = []

    for finding in parsed.findings:
        inherent_score = finding.likelihood * finding.impact
        inherent_level = compute_risk_level(inherent_score)
        assessment = RiskAssessment(
            document_id=document.id,
            process_id=process.id if process else None,
            risk_category=finding.risk_category,
            risk_description=finding.risk_description,
            likelihood=finding.likelihood,
            impact=finding.impact,
            risk_score=inherent_score,
            risk_level=inherent_level,
            inherent_likelihood=finding.likelihood,
            inherent_impact=finding.impact,
            inherent_score=inherent_score,
            inherent_level=inherent_level,
            control_effectiveness="not_evaluated",
            residual_likelihood=None,
            residual_impact=None,
            residual_score=None,
            residual_level=None,
            confidence=finding.confidence,
            status="pending_review",
        )
        db.add(assessment)
        db.flush()

        for gap in finding.control_gaps:
            db.add(
                ControlGap(
                    assessment_id=assessment.id,
                    gap_description=gap.gap_description,
                    evidence=finding.evidence,
                    is_confirmed=gap.is_confirmed,
                )
            )
        if not finding.control_gaps:
            db.add(
                ControlGap(
                    assessment_id=assessment.id,
                    gap_description="Potential control gap identified from document review.",
                    evidence=finding.evidence,
                    is_confirmed=False,
                )
            )

        for rec in finding.recommendations:
            db.add(
                Recommendation(
                    assessment_id=assessment.id,
                    recommendation=rec.recommendation,
                    priority=rec.priority,
                    is_accepted=False,
                )
            )

        created_ids.append(assessment.id)

    document.status = "analyzed"
    document.analysis_summary = parsed.summary
    db.add(
        AuditLog(
            user_id=acting_user.id,
            action="RISK_ANALYSIS_COMPLETED",
            resource_type="document",
            resource_id=document.id,
            details=(
                f"Analyzed '{document.original_filename}': "
                f"{len(created_ids)} inherent risk finding(s) generated."
            ),
        )
    )
    db.commit()

    assessments = (
        list_risk_assessments(db, document_id=document.id)
        if created_ids
        else []
    )
    return AnalyzeDocumentResponse(
        document_id=document.id,
        document_name=document.original_filename,
        summary=parsed.summary,
        findings_created=len(created_ids),
        assessments=assessments,
    )


def update_risk_review(
    db: Session,
    assessment_id: int,
    payload: RiskReviewUpdateRequest,
    acting_user: User,
) -> RiskAssessmentOut:
    """Apply consultant human-in-the-loop review, control evaluation, and residual scoring."""
    assessment = db.scalar(
        select(RiskAssessment)
        .options(
            joinedload(RiskAssessment.document),
            joinedload(RiskAssessment.control_gaps),
            joinedload(RiskAssessment.recommendations),
        )
        .where(RiskAssessment.id == assessment_id)
    )
    if assessment is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Risk assessment {assessment_id} not found.",
        )
    ensure_document_access(assessment.document, acting_user)

    # Update inherent risk if consultant explicitly adjusts likelihood/impact.
    inherent_l = assessment.inherent_likelihood or assessment.likelihood
    inherent_i = assessment.inherent_impact or assessment.impact
    if payload.likelihood is not None:
        inherent_l = payload.likelihood
    if payload.impact is not None:
        inherent_i = payload.impact
    assessment.inherent_likelihood = inherent_l
    assessment.inherent_impact = inherent_i
    assessment.inherent_score = inherent_l * inherent_i
    assessment.inherent_level = compute_risk_level(assessment.inherent_score)

    if payload.control_effectiveness is not None:
        assessment.control_effectiveness = payload.control_effectiveness

    # Residual risk may ONLY be calculated once control effectiveness is reviewed.
    wants_residual = (
        payload.residual_likelihood is not None or payload.residual_impact is not None
    )
    if wants_residual and assessment.control_effectiveness == "not_evaluated":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Evaluate control effectiveness before calculating residual risk.",
        )

    if assessment.control_effectiveness == "not_evaluated":
        assessment.residual_likelihood = None
        assessment.residual_impact = None
        assessment.residual_score = None
        assessment.residual_level = None
        assessment.likelihood = inherent_l
        assessment.impact = inherent_i
        assessment.risk_score = assessment.inherent_score
        assessment.risk_level = assessment.inherent_level
    elif wants_residual or assessment.residual_score is not None:
        res_l = payload.residual_likelihood or assessment.residual_likelihood or inherent_l
        res_i = payload.residual_impact or assessment.residual_impact or inherent_i
        assessment.residual_likelihood = res_l
        assessment.residual_impact = res_i
        assessment.residual_score = res_l * res_i
        assessment.residual_level = compute_risk_level(assessment.residual_score)
        assessment.likelihood = res_l
        assessment.impact = res_i
        assessment.risk_score = assessment.residual_score
        assessment.risk_level = assessment.residual_level
    else:
        # Control effectiveness evaluated, residual scores not yet adjusted
        assessment.likelihood = inherent_l
        assessment.impact = inherent_i
        assessment.risk_score = assessment.inherent_score
        assessment.risk_level = assessment.inherent_level

    if payload.confirmed_gap_ids is not None:
        confirmed_set = set(payload.confirmed_gap_ids)
        for gap in assessment.control_gaps:
            gap.is_confirmed = gap.id in confirmed_set

    if payload.accepted_recommendation_ids is not None:
        accepted_set = set(payload.accepted_recommendation_ids)
        for rec in assessment.recommendations:
            rec.is_accepted = rec.id in accepted_set

    if payload.status is not None:
        assessment.status = payload.status
    elif (
        payload.likelihood is not None
        or payload.impact is not None
        or payload.control_effectiveness is not None
        or wants_residual
    ):
        assessment.status = "modified"

    if payload.reviewer_notes is not None:
        assessment.reviewer_notes = payload.reviewer_notes

    assessment.reviewed_by = acting_user.id
    assessment.reviewed_at = datetime.now(timezone.utc)

    db.add(
        AuditLog(
            user_id=acting_user.id,
            action="RISK_ASSESSMENT_REVIEWED",
            resource_type="risk_assessment",
            resource_id=assessment.id,
            details=(
                f"Status={assessment.status}, Inherent={assessment.inherent_score} "
                f"({assessment.inherent_level}), Controls={assessment.control_effectiveness}, "
                f"Residual={assessment.residual_score} ({assessment.residual_level})"
            ),
        )
    )
    db.commit()

    refreshed = db.scalar(
        select(RiskAssessment)
        .options(
            joinedload(RiskAssessment.document),
            joinedload(RiskAssessment.process),
            joinedload(RiskAssessment.control_gaps),
            joinedload(RiskAssessment.recommendations),
        )
        .where(RiskAssessment.id == assessment_id)
    )
    return serialize_assessment(refreshed)
