from collections import Counter
from datetime import datetime, timezone
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import AuditLog, Document, DocumentChunk, User
from app.schemas.report import AuditLogOut, DocumentReportItem, ReportSummaryResponse
from app.services.control_service import list_control_assessments
from app.services.governance_service import list_model_evaluations
from app.services.risk_service import list_risk_assessments


def generate_report_summary(db: Session, current_user: User) -> ReportSummaryResponse:
    """Aggregate live documents, indexed chunks, risk assessments, and audit trail for user."""
    owner_filter = None if current_user.role == "admin" else current_user.id

    doc_stmt = select(Document).order_by(Document.uploaded_at.desc(), Document.id.desc())
    if owner_filter is not None:
        doc_stmt = doc_stmt.where(Document.uploaded_by == owner_filter)
    docs = list(db.scalars(doc_stmt).all())

    doc_ids = [d.id for d in docs]
    chunk_counts = (
        dict(
            db.execute(
                select(DocumentChunk.document_id, func.count(DocumentChunk.id))
                .where(DocumentChunk.document_id.in_(doc_ids))
                .group_by(DocumentChunk.document_id)
            ).all()
        )
        if doc_ids
        else {}
    )
    total_chunks = sum(chunk_counts.values())

    assessments = list_risk_assessments(db, owner_user_id=owner_filter)
    control_assessments = list_control_assessments(db, owner_user_id=owner_filter)
    model_evaluations = list_model_evaluations(db, owner_user_id=owner_filter)
    level_counts = Counter({"Low": 0, "Medium": 0, "High": 0, "Critical": 0})
    category_counts: Counter[str] = Counter()
    status_counts = Counter({"pending_review": 0, "approved": 0, "rejected": 0, "modified": 0})

    for item in assessments:
        level_counts[item.risk_level] += 1
        category_counts[item.risk_category] += 1
        status_counts[item.status] += 1

    audit_stmt = (
        select(AuditLog)
        .where(AuditLog.action != "TOKEN_REVOKED")
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .limit(30)
    )
    if owner_filter is not None:
        audit_stmt = (
            select(AuditLog)
            .where(AuditLog.user_id == owner_filter, AuditLog.action != "TOKEN_REVOKED")
            .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
            .limit(30)
        )
    audit_rows = list(db.scalars(audit_stmt).all())

    return ReportSummaryResponse(
        generated_at=datetime.now(timezone.utc),
        total_documents=len(docs),
        total_chunks=total_chunks,
        total_assessments=len(assessments),
        by_risk_level=dict(level_counts),
        by_category=dict(category_counts),
        by_status=dict(status_counts),
        documents=[
            DocumentReportItem(
                id=d.id,
                original_filename=d.original_filename,
                page_count=d.page_count,
                chunk_count=int(chunk_counts.get(d.id, 0)),
                status=d.status,
                uploaded_at=d.uploaded_at,
            )
            for d in docs
        ],
        assessments=assessments,
        control_assessments=control_assessments,
        model_evaluations=model_evaluations,
        recent_audit_logs=[AuditLogOut.model_validate(row) for row in audit_rows],
    )


def render_markdown_report(summary: ReportSummaryResponse) -> str:
    """Render a structured Markdown executive risk and compliance report."""
    lines = [
        "# Enterprise Risk & Compliance Assessment Report",
        "",
        "## Executive Summary",
        "",
        f"- **Generated:** {summary.generated_at.isoformat()}",
        f"- **Documents Reviewed:** {summary.total_documents}",
        f"- **Indexed Knowledge Chunks:** {summary.total_chunks}",
        f"- **Total Risk Findings:** {summary.total_assessments}",
        f"- **Severity Breakdown:** Low={summary.by_risk_level.get('Low', 0)}, "
        f"Medium={summary.by_risk_level.get('Medium', 0)}, "
        f"High={summary.by_risk_level.get('High', 0)}, "
        f"Critical={summary.by_risk_level.get('Critical', 0)}",
        f"- **Review Status:** Pending={summary.by_status.get('pending_review', 0)}, "
        f"Approved={summary.by_status.get('approved', 0)}, "
        f"Modified={summary.by_status.get('modified', 0)}, "
        f"Rejected={summary.by_status.get('rejected', 0)}",
        "",
        "## Documents Reviewed",
        "",
    ]

    if not summary.documents:
        lines.append("_No documents uploaded yet._")
    else:
        for doc in summary.documents:
            lines.append(
                f"- **{doc.original_filename}** ({doc.page_count} pages, "
                f"{doc.chunk_count} chunks, status: `{doc.status}`)"
            )

    lines.extend(["", "## Identified Risks, Control Gaps & Corrective Actions", ""])

    if not summary.assessments:
        lines.append("_No risk assessments have been generated yet._")
    else:
        for idx, item in enumerate(summary.assessments, start=1):
            residual_info = (
                f"Residual: {item.residual_level} ({item.residual_score}/25)"
                if item.residual_score is not None
                else "Residual: Pending control evaluation"
            )
            lines.extend(
                [
                    f"### {idx}. {item.document_name} — {item.risk_category} "
                    f"[{item.risk_level}: {item.risk_score}/25 | {item.status}]",
                    "",
                    f"- **Risk Description:** {item.risk_description}",
                    f"- **Inherent Risk:** {item.inherent_level} ({item.inherent_likelihood} × {item.inherent_impact} = {item.inherent_score})",
                    f"- **Control Effectiveness:** `{item.control_effectiveness}` | **{residual_info}**",
                    f"- **AI Confidence:** {item.confidence}",
                ]
            )
            if item.control_gaps:
                lines.append(f"- **Document Evidence:** {item.control_gaps[0].evidence}")
                lines.append("- **Control Gaps:**")
                for gap in item.control_gaps:
                    tag = "Confirmed" if gap.is_confirmed else "Potential"
                    lines.append(f"  - [{tag}] {gap.gap_description}")
            if item.recommendations:
                lines.append("- **Recommendations:**")
                for rec in item.recommendations:
                    accepted = "Accepted" if rec.is_accepted else "Proposed"
                    lines.append(f"  - ({rec.priority} | {accepted}) {rec.recommendation}")
            if item.reviewer_notes:
                lines.append(f"- **Consultant Notes:** {item.reviewer_notes}")
            lines.append("")

    lines.extend(["## Recent Audit History", ""])
    if not summary.recent_audit_logs:
        lines.append("_No audit records yet._")
    else:
        for log in summary.recent_audit_logs[:15]:
            lines.append(
                f"- `{log.created_at.isoformat()}` **{log.action}** ({log.resource_type}): {log.details or ''}"
            )

    return "\n".join(lines)
