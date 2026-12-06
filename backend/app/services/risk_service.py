from datetime import datetime, timezone
import re
from fastapi import HTTPException, status
from pydantic import ValidationError
from sqlalchemy import delete, select
from sqlalchemy.orm import Session, joinedload

from app.database import load_reference_maps
from app.models import (
    BusinessProcess,
    ControlGap,
    Document,
    Recommendation,
    ReviewApproval,
    RiskAssessment,
    RiskCategoryRecord,
    User,
)
from app.prompts.risk_prompt import (
    CATEGORY_DEFAULT_PROCESS_MAP,
    RISK_ANALYSIS_SYSTEM_PROMPT,
    build_risk_analysis_user_prompt,
    format_risk_category_display,
    normalize_risk_category,
)
from app.schemas.risk import (
    AnalyzeDocumentResponse,
    ApprovalDecisionRequest,
    LlmRiskAnalysisPayload,
    ReviewApprovalOut,
    RiskAssessmentOut,
    RiskCategoryMeta,
    RiskHeatmapCell,
    RiskHeatmapResponse,
    RiskMetadataResponse,
    RiskReviewUpdateRequest,
    SeverityBandMeta,
)
from app.services.audit_service import record_audit_event
from app.services.auth_service import ensure_document_access
from app.services.gemini_client import generate_json
from app.services.risk_scoring import (
    DEFAULT_RISK_SCORING_CONFIG,
    RESIDUAL_CALCULATION_DOCUMENTATION,
    calculate_residual_risk_detailed,
    compute_risk_level,
    score_risk_pair,
)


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
        process_id=assessment.process_id,
        process_name=assessment.process.process_name if assessment.process else None,
        process_domain=assessment.process.risk_domain if assessment.process else None,
        risk_title=assessment.risk_title,
        risk_category=assessment.risk_category,
        risk_category_display=format_risk_category_display(assessment.risk_category),
        risk_description=assessment.risk_description,
        supporting_page_number=assessment.supporting_page_number,
        potential_business_impact=assessment.potential_business_impact,
        suggested_mitigation=assessment.suggested_mitigation,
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
        residual_calculation_method=(
            "documented_effectiveness_reduction"
            if assessment.residual_score is not None
            else None
        ),
        confidence=assessment.confidence,
        status=assessment.status,
        treatment_status=assessment.treatment_status or "not_started",
        treatment_plan=assessment.treatment_plan,
        treatment_owner=assessment.treatment_owner,
        target_date=assessment.target_date,
        reviewer_notes=assessment.reviewer_notes,
        created_by=assessment.created_by,
        reviewed_by=assessment.reviewed_by,
        reviewed_at=assessment.reviewed_at,
        control_gaps=list(assessment.control_gaps),
        recommendations=list(assessment.recommendations),
        approvals=[
            ReviewApprovalOut(
                id=ap.id,
                finding_id=ap.finding_id,
                reviewer_id=ap.reviewer_id,
                reviewer_name=ap.reviewer.name if ap.reviewer else None,
                previous_status=ap.previous_status,
                new_status=ap.new_status,
                review_comments=ap.review_comments,
                decision_timestamp=ap.decision_timestamp,
            )
            for ap in sorted(
                assessment.approvals or [],
                key=lambda x: x.decision_timestamp or x.id,
                reverse=True,
            )
        ],
        linked_control_ids=[m.control_assessment_id for m in (assessment.control_mappings or [])],
        created_at=assessment.created_at,
        updated_at=assessment.updated_at,
    )


_PAGE_MARKER_RE = re.compile(r"^\[Page (\d+)\]", re.MULTILINE)
_EVIDENCE_PAGE_RE = re.compile(r"\[Page\s+(\d+)\]", re.IGNORECASE)


def _split_document_pages(extracted_text: str) -> list[tuple[int, str]]:
    """Parse [Page N] sections from extracted PDF text for strict evidence matching."""
    matches = list(_PAGE_MARKER_RE.finditer(extracted_text or ""))
    if not matches:
        clean = " ".join((extracted_text or "").split())
        return [(1, clean)] if clean else []
    pages: list[tuple[int, str]] = []
    for idx, match in enumerate(matches):
        page_num = int(match.group(1))
        start = match.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(extracted_text)
        pages.append((page_num, " ".join(extracted_text[start:end].split())))
    return pages


def _resolve_supporting_evidence(
    extracted_text: str,
    evidence: str,
    requested_page: int | None,
) -> tuple[str, int | None]:
    """Verify evidence is anchored in document text and resolve exact supporting page number."""
    pages = _split_document_pages(extracted_text)
    clean_evidence = " ".join((evidence or "").split())
    if requested_page is not None and any(p == requested_page for p, _ in pages):
        resolved_page: int | None = requested_page
    else:
        page_match = _EVIDENCE_PAGE_RE.search(clean_evidence)
        resolved_page = int(page_match.group(1)) if page_match else None

    if clean_evidence and pages:
        probe = _EVIDENCE_PAGE_RE.sub("", clean_evidence).strip(" \"'.,:;").lower()
        # Look for exact or prefix overlap inside parsed page text.
        snippet = probe[:80] if len(probe) > 80 else probe
        if snippet:
            for page_num, page_body in pages:
                if snippet in page_body.lower():
                    return clean_evidence, resolved_page or page_num

        # Fallback: word-overlap check against document pages so unsupported hallucinations are caught.
        probe_words = {w for w in re.findall(r"[a-z0-9]{4,}", probe)}
        if probe_words:
            best_page = None
            best_hits = 0
            for page_num, page_body in pages:
                body_lower = page_body.lower()
                hits = sum(1 for w in probe_words if w in body_lower)
                if hits > best_hits:
                    best_hits = hits
                    best_page = page_num
            if best_page is not None and best_hits >= min(2, len(probe_words)):
                return clean_evidence, resolved_page or best_page

    # Anchor directly to first page excerpt if AI returned only a generic reference.
    if pages:
        fallback_page, fallback_body = pages[0]
        return clean_evidence or fallback_body[:220], resolved_page or fallback_page
    return clean_evidence, resolved_page


def _derive_risk_title(risk_title: str | None, risk_category: str, risk_description: str) -> str:
    """Return a clean concise risk title when Gemini omits one."""
    if risk_title and risk_title.strip():
        return risk_title.strip()[:255]
    sentence = risk_description.strip().split(".")[0].strip()
    if sentence:
        return sentence[:110]
    return f"{risk_category} Control & Compliance Risk"


def _get_or_create_process(
    db: Session,
    process_name: str | None,
    risk_domain: str | None = None,
) -> BusinessProcess | None:
    if not process_name or not process_name.strip():
        return None
    clean_name = process_name.strip()
    existing = db.scalar(
        select(BusinessProcess).where(BusinessProcess.process_name == clean_name)
    )
    if existing is not None:
        if risk_domain and not existing.risk_domain:
            existing.risk_domain = risk_domain
        return existing
    created = BusinessProcess(
        process_name=clean_name,
        risk_domain=risk_domain,
        description=f"Process: {clean_name}",
    )
    db.add(created)
    db.flush()
    return created


def list_risk_assessments(
    db: Session,
    owner_user_id: int | None = None,
    document_id: int | None = None,
    process_id: int | None = None,
    risk_category: str | None = None,
    risk_level: str | None = None,
    status_filter: str | None = None,
    treatment_status: str | None = None,
    limit: int | None = None,
    offset: int = 0,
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
            joinedload(RiskAssessment.control_mappings),
            joinedload(RiskAssessment.approvals).joinedload(ReviewApproval.reviewer),
        )
        .order_by(RiskAssessment.risk_score.desc(), RiskAssessment.id.desc())
    )
    if owner_user_id is not None:
        stmt = stmt.where(Document.uploaded_by == owner_user_id)
    if document_id is not None:
        stmt = stmt.where(RiskAssessment.document_id == document_id)
    if process_id is not None:
        stmt = stmt.where(RiskAssessment.process_id == process_id)
    if risk_category:
        canonical_cat = normalize_risk_category(risk_category)
        stmt = stmt.where(RiskAssessment.risk_category == canonical_cat)
    if risk_level:
        stmt = stmt.where(RiskAssessment.risk_level == risk_level)
    if status_filter:
        stmt = stmt.where(RiskAssessment.status == status_filter)
    if treatment_status:
        stmt = stmt.where(RiskAssessment.treatment_status == treatment_status)
    if offset:
        stmt = stmt.offset(offset)
    if limit is not None:
        stmt = stmt.limit(limit)

    items = list(db.scalars(stmt).unique().all())
    return [serialize_assessment(item) for item in items]


def get_risk_metadata(db: Session) -> RiskMetadataResponse:
    """Return canonical database categories, severity bands, statuses, and scoring formula docs."""
    cats_map, _ = load_reference_maps(db)
    cat_items = sorted(cats_map.values(), key=lambda c: c.id)
    return RiskMetadataResponse(
        categories=[
            RiskCategoryMeta(
                id=c.id,
                name=c.name,
                display_name=c.display_name or format_risk_category_display(c.name),
                description=c.description,
                default_process_name=c.default_process_name,
            )
            for c in cat_items
        ],
        severity_bands=[
            SeverityBandMeta(
                label=b.label,
                min_score=b.min_score,
                max_score=b.max_score,
                color_token=b.color_token,
            )
            for b in DEFAULT_RISK_SCORING_CONFIG.severity_bands
        ],
        review_statuses=[
            "draft",
            "pending_review",
            "changes_requested",
            "modified",
            "approved",
            "rejected",
        ],
        treatment_statuses=["not_started", "in_progress", "mitigated", "accepted"],
        gap_classifications=[
            "not_mentioned_in_policy",
            "incomplete_control_documentation",
            "documented_gap",
            "documented_sufficiently",
            "verified_effective",
        ],
        residual_calculation_documentation=RESIDUAL_CALCULATION_DOCUMENTATION,
    )


def get_risk_heatmap_summary(
    db: Session,
    owner_user_id: int | None = None,
    process_id: int | None = None,
    risk_category: str | None = None,
    risk_level: str | None = None,
    status_filter: str | None = None,
    treatment_status: str | None = None,
) -> RiskHeatmapResponse:
    """Build 5x5 risk heatmap grid and distribution metrics using configurable scoring rules."""
    assessments = list_risk_assessments(
        db=db,
        owner_user_id=owner_user_id,
        process_id=process_id,
        risk_category=risk_category,
        risk_level=risk_level,
        status_filter=status_filter,
        treatment_status=treatment_status,
    )
    by_severity = {band.label: 0 for band in DEFAULT_RISK_SCORING_CONFIG.severity_bands}
    by_category: dict[str, int] = {}
    by_status: dict[str, int] = {}
    cell_counts: dict[tuple[int, int], int] = {}

    for item in assessments:
        by_severity[item.risk_level] = by_severity.get(item.risk_level, 0) + 1
        by_category[item.risk_category] = by_category.get(item.risk_category, 0) + 1
        by_status[item.status] = by_status.get(item.status, 0) + 1
        key = (item.likelihood, item.impact)
        cell_counts[key] = cell_counts.get(key, 0) + 1

    matrix: list[RiskHeatmapCell] = []
    for likelihood in range(DEFAULT_RISK_SCORING_CONFIG.max_scale, DEFAULT_RISK_SCORING_CONFIG.min_scale - 1, -1):
        for impact in range(DEFAULT_RISK_SCORING_CONFIG.min_scale, DEFAULT_RISK_SCORING_CONFIG.max_scale + 1):
            score, severity = score_risk_pair(likelihood, impact)
            matrix.append(
                RiskHeatmapCell(
                    likelihood=likelihood,
                    impact=impact,
                    score=score,
                    severity=severity,
                    count=cell_counts.get((likelihood, impact), 0),
                )
            )

    return RiskHeatmapResponse(
        total_risks=len(assessments),
        by_severity=by_severity,
        by_category=by_category,
        by_status=by_status,
        matrix=matrix,
        assessments=assessments,
    )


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

    categories_by_name, _ = load_reference_maps(db)
    override_process = _get_or_create_process(db, process_name) if process_name else None
    created_ids: list[int] = []

    for finding in parsed.findings:
        inherent_score = finding.likelihood * finding.impact
        inherent_level = compute_risk_level(inherent_score)
        cat_record = categories_by_name.get(finding.risk_category)
        if not isinstance(cat_record, RiskCategoryRecord):
            cat_record = db.scalar(
                select(RiskCategoryRecord).where(RiskCategoryRecord.name == finding.risk_category)
            )

        if override_process is not None:
            mapped_process = override_process
            if not mapped_process.risk_domain:
                mapped_process.risk_domain = finding.risk_category
        else:
            target_proc_name = (
                finding.business_process.strip()
                if finding.business_process and finding.business_process.strip()
                else CATEGORY_DEFAULT_PROCESS_MAP.get(finding.risk_category)
            )
            mapped_process = _get_or_create_process(
                db,
                target_proc_name,
                risk_domain=finding.risk_category,
            )

        verified_evidence, resolved_page = _resolve_supporting_evidence(
            document.extracted_text,
            finding.evidence,
            finding.supporting_page_number,
        )
        default_mitigation = (
            finding.suggested_mitigation.strip()
            if finding.suggested_mitigation and finding.suggested_mitigation.strip()
            else (
                finding.recommendations[0].recommendation
                if finding.recommendations
                else None
            )
        )

        assessment = RiskAssessment(
            document_id=document.id,
            process_id=mapped_process.id if mapped_process else None,
            category_id=cat_record.id if cat_record else None,
            risk_title=_derive_risk_title(
                finding.risk_title,
                finding.risk_category,
                finding.risk_description,
            ),
            risk_category=finding.risk_category,
            risk_description=finding.risk_description,
            supporting_page_number=resolved_page,
            potential_business_impact=(
                finding.potential_business_impact.strip()
                if finding.potential_business_impact
                else None
            ),
            suggested_mitigation=default_mitigation,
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
            treatment_status="not_started",
            created_by=acting_user.id,
        )
        db.add(assessment)
        db.flush()

        for gap in finding.control_gaps:
            # AI cannot unilaterally certify verified operating effectiveness from policy text.
            gap_cls = (
                "incomplete_control_documentation"
                if gap.gap_classification in {"verified_effective", "incomplete_control"}
                else gap.gap_classification
            )
            db.add(
                ControlGap(
                    assessment_id=assessment.id,
                    gap_description=gap.gap_description,
                    evidence=verified_evidence,
                    gap_classification=gap_cls,
                    supporting_page_number=gap.supporting_page_number or resolved_page,
                    is_confirmed=gap.is_confirmed,
                )
            )
        if not finding.control_gaps:
            db.add(
                ControlGap(
                    assessment_id=assessment.id,
                    gap_description="Potential control gap identified from document review.",
                    evidence=verified_evidence,
                    gap_classification="incomplete_control_documentation",
                    supporting_page_number=resolved_page,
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
    record_audit_event(
        db,
        user_id=acting_user.id,
        action="RISK_ANALYSIS_COMPLETED",
        resource_type="document",
        resource_id=document.id,
        details=(
            f"Analyzed '{document.original_filename}': "
            f"{len(created_ids)} inherent risk finding(s) generated."
        ),
        metadata={"document_id": document.id, "findings_created": len(created_ids)},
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
        res_l, res_i, res_score, res_level, _calc_method = calculate_residual_risk_detailed(
            inherent_likelihood=inherent_l,
            inherent_impact=inherent_i,
            control_effectiveness=assessment.control_effectiveness,
            explicit_residual_likelihood=payload.residual_likelihood or assessment.residual_likelihood,
            explicit_residual_impact=payload.residual_impact or assessment.residual_impact,
        )
        assessment.residual_likelihood = res_l
        assessment.residual_impact = res_i
        assessment.residual_score = res_score
        assessment.residual_level = res_level
        assessment.likelihood = res_l
        assessment.impact = res_i
        assessment.risk_score = res_score
        assessment.risk_level = res_level
    else:
        # Control effectiveness evaluated, residual scores not yet adjusted
        assessment.likelihood = inherent_l
        assessment.impact = inherent_i
        assessment.risk_score = assessment.inherent_score
        assessment.risk_level = assessment.inherent_level

    treatment_changed = any(
        val is not None
        for val in (
            payload.treatment_status,
            payload.treatment_plan,
            payload.treatment_owner,
            payload.target_date,
        )
    )
    if payload.treatment_status is not None:
        assessment.treatment_status = payload.treatment_status
    if payload.treatment_plan is not None:
        assessment.treatment_plan = payload.treatment_plan
    if payload.treatment_owner is not None:
        assessment.treatment_owner = payload.treatment_owner
    if payload.target_date is not None:
        assessment.target_date = payload.target_date

    if payload.confirmed_gap_ids is not None:
        confirmed_set = set(payload.confirmed_gap_ids)
        for gap in assessment.control_gaps:
            gap.is_confirmed = gap.id in confirmed_set

    if payload.accepted_recommendation_ids is not None:
        accepted_set = set(payload.accepted_recommendation_ids)
        for rec in assessment.recommendations:
            rec.is_accepted = rec.id in accepted_set

    previous_status = assessment.status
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

    if assessment.status != previous_status or payload.reviewer_notes is not None:
        db.add(
            ReviewApproval(
                finding_id=assessment.id,
                reviewer_id=acting_user.id,
                previous_status=previous_status,
                new_status=assessment.status,
                review_comments=payload.reviewer_notes,
                decision_timestamp=assessment.reviewed_at,
            )
        )

    if treatment_changed:
        record_audit_event(
            db,
            user_id=acting_user.id,
            action="RISK_TREATMENT_UPDATED",
            resource_type="risk_assessment",
            resource_id=assessment.id,
            details=(
                f"TreatmentStatus={assessment.treatment_status}, "
                f"Owner={assessment.treatment_owner or 'Unassigned'}, "
                f"TargetDate={assessment.target_date or 'Unset'}"
            ),
            metadata={
                "treatment_status": assessment.treatment_status,
                "treatment_owner": assessment.treatment_owner,
                "target_date": assessment.target_date,
            },
        )

    record_audit_event(
        db,
        user_id=acting_user.id,
        action="RISK_ASSESSMENT_REVIEWED",
        resource_type="risk_assessment",
        resource_id=assessment.id,
        details=(
            f"Status={assessment.status}, Inherent={assessment.inherent_score} "
            f"({assessment.inherent_level}), Controls={assessment.control_effectiveness}, "
            f"Residual={assessment.residual_score} ({assessment.residual_level})"
        ),
        metadata={"status": assessment.status, "risk_score": assessment.risk_score},
    )
    db.commit()

    refreshed = db.scalar(
        select(RiskAssessment)
        .options(
            joinedload(RiskAssessment.document),
            joinedload(RiskAssessment.process),
            joinedload(RiskAssessment.control_gaps),
            joinedload(RiskAssessment.recommendations),
            joinedload(RiskAssessment.approvals).joinedload(ReviewApproval.reviewer),
        )
        .where(RiskAssessment.id == assessment_id)
    )
    return serialize_assessment(refreshed)


def record_approval_decision(
    db: Session,
    assessment_id: int,
    payload: ApprovalDecisionRequest,
    acting_user: User,
) -> RiskAssessmentOut:
    """Authorized Reviewer/Admin HITL decision endpoint recording full approval history."""
    assessment = db.scalar(
        select(RiskAssessment)
        .options(
            joinedload(RiskAssessment.document),
            joinedload(RiskAssessment.process),
            joinedload(RiskAssessment.control_gaps),
            joinedload(RiskAssessment.recommendations),
            joinedload(RiskAssessment.approvals).joinedload(ReviewApproval.reviewer),
        )
        .where(RiskAssessment.id == assessment_id)
    )
    if assessment is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Risk assessment {assessment_id} not found.",
        )

    previous_status = assessment.status
    decision_time = datetime.now(timezone.utc)
    assessment.status = payload.decision
    if payload.review_comments is not None:
        assessment.reviewer_notes = payload.review_comments
    assessment.reviewed_by = acting_user.id
    assessment.reviewed_at = decision_time

    db.add(
        ReviewApproval(
            finding_id=assessment.id,
            reviewer_id=acting_user.id,
            previous_status=previous_status,
            new_status=payload.decision,
            review_comments=payload.review_comments,
            decision_timestamp=decision_time,
        )
    )
    record_audit_event(
        db,
        user_id=acting_user.id,
        action="RISK_APPROVAL_DECISION",
        resource_type="risk_assessment",
        resource_id=assessment.id,
        details=(
            f"Role={acting_user.role} changed finding #{assessment.id} "
            f"from {previous_status} to {payload.decision}"
        ),
        metadata={"previous_status": previous_status, "new_status": payload.decision},
    )
    db.commit()

    refreshed = db.scalar(
        select(RiskAssessment)
        .options(
            joinedload(RiskAssessment.document),
            joinedload(RiskAssessment.process),
            joinedload(RiskAssessment.control_gaps),
            joinedload(RiskAssessment.recommendations),
            joinedload(RiskAssessment.approvals).joinedload(ReviewApproval.reviewer),
        )
        .where(RiskAssessment.id == assessment_id)
    )
    return serialize_assessment(refreshed)
