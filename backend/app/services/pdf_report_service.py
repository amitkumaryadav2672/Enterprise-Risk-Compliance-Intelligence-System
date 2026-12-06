import textwrap
import fitz

from app.schemas.report import ReportSummaryResponse


def _wrap_lines(lines: list[str], width: int = 88) -> list[str]:
    wrapped: list[str] = []
    for raw in lines:
        if not raw:
            wrapped.append("")
            continue
        for sub in textwrap.wrap(raw, width=width, replace_whitespace=False) or [""]:
            wrapped.append(sub)
    return wrapped


def render_pdf_report(summary: ReportSummaryResponse) -> bytes:
    """Generate a structured multi-page stakeholder PDF report using PyMuPDF."""
    sections: list[tuple[str, list[str]]] = [
        (
            "1. Executive Summary",
            [
                f"Generated At: {summary.generated_at.strftime('%Y-%m-%d %H:%M UTC')}",
                f"Documents Reviewed: {summary.total_documents} | Indexed Chunks: {summary.total_chunks}",
                f"Total Enterprise Risks: {summary.total_assessments} | "
                f"Controls Evaluated: {len(summary.control_assessments)} | "
                f"AI Models Evaluated: {len(summary.model_evaluations)}",
                f"Severity Breakdown: Critical={summary.by_risk_level.get('Critical', 0)}, "
                f"High={summary.by_risk_level.get('High', 0)}, "
                f"Medium={summary.by_risk_level.get('Medium', 0)}, "
                f"Low={summary.by_risk_level.get('Low', 0)}",
                f"Approval Status Breakdown: Pending={summary.by_status.get('pending_review', 0)}, "
                f"Approved={summary.by_status.get('approved', 0)}, "
                f"Changes Requested={summary.by_status.get('changes_requested', 0)}, "
                f"Modified={summary.by_status.get('modified', 0)}, "
                f"Rejected={summary.by_status.get('rejected', 0)}",
            ],
        ),
        (
            "2. Document Analysis Summary",
            [
                f"- {doc.original_filename}: {doc.page_count} page(s), {doc.chunk_count} chunk(s), status={doc.status}"
                for doc in summary.documents
            ]
            or ["No uploaded policy documents yet."],
        ),
        (
            "3. Identified Enterprise Risks & 4. Risk Severity and Scores",
            [
                (
                    f"- [{item.risk_level} {item.risk_score}/25 | {item.risk_category}] "
                    f"{item.risk_title or item.risk_description[:70]} "
                    f"(Process: {item.process_name or 'General'} | Inherent: {item.inherent_score}/25 | "
                    f"Controls: {item.control_effectiveness} | "
                    f"Residual: {item.residual_score if item.residual_score is not None else 'Pending'}/25)"
                )
                for item in summary.assessments
            ]
            or ["No risk assessments generated yet."],
        ),
        (
            "5. Internal Control Gap Analysis",
            [
                (
                    f"- {ctrl.control_name} [{ctrl.control_category}] | "
                    f"Classification: {ctrl.control_classification} | "
                    f"Status: {ctrl.effectiveness_status} | Completeness: {ctrl.completeness_score}/5 | "
                    f"Gaps: {'; '.join(ctrl.identified_gaps[:2]) or 'None recorded'}"
                )
                for ctrl in summary.control_assessments
            ]
            or ["No internal control assessments recorded yet."],
        ),
        (
            "6. Supporting Document Evidence",
            [
                (
                    f"- {item.document_name} (Page {item.supporting_page_number or '?'}): "
                    f"{item.control_gaps[0].evidence if item.control_gaps else 'See document text'}"
                )
                for item in summary.assessments
            ]
            or ["No supporting document evidence captured yet."],
        ),
        (
            "7. Recommended Corrective Actions & Treatment Plans",
            [
                (
                    f"- {item.risk_title or item.risk_category}: "
                    f"{item.treatment_plan or item.suggested_mitigation or (item.recommendations[0].recommendation if item.recommendations else 'Pending remediation plan')}"
                    f"{f' (Owner: {item.treatment_owner})' if item.treatment_owner else ''}"
                )
                for item in summary.assessments
            ]
            or ["No corrective actions recorded yet."],
        ),
        (
            "8. AI Model Governance Results",
            [
                (
                    f"- {ev.model_name} (v{ev.model_version}) [{ev.model_risk_level} Risk]: "
                    f"Accuracy={ev.measured_metrics.get('accuracy')}, "
                    f"F1={ev.measured_metrics.get('f1_weighted')}, "
                    f"Fairness={ev.fairness_status}, Explainability={ev.explainability_status}"
                )
                for ev in summary.model_evaluations
            ]
            or ["No AI model evaluations uploaded yet."],
        ),
        (
            "9. Reviewer Comments & 10. Approval Status",
            [
                (
                    f"- Finding #{item.id} ({item.risk_title or item.risk_category}): "
                    f"Status={item.status} | Comments={item.reviewer_notes or 'None'}"
                )
                for item in summary.assessments
            ]
            or ["No reviewer comments or decisions recorded yet."],
        ),
        (
            "11. Audit Information",
            [
                f"- {log.created_at.strftime('%Y-%m-%d %H:%M')} | {log.action} ({log.resource_type}): {log.details or ''}"
                for log in summary.recent_audit_logs[:20]
            ]
            or ["No audit events recorded yet."],
        ),
    ]

    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    y = 48.0

    def ensure_space(needed: float) -> None:
        nonlocal page, y
        if y + needed > 790.0:
            page = doc.new_page(width=595, height=842)
            y = 48.0

    page.insert_text(
        (46, y),
        "Enterprise Risk, Compliance & AI Governance Report",
        fontsize=15,
        fontname="helv",
        color=(0.12, 0.23, 0.37),
    )
    y += 26

    for heading, body_lines in sections:
        ensure_space(40)
        page.insert_text(
            (46, y),
            heading,
            fontsize=11.5,
            fontname="helv",
            color=(0.85, 0.33, 0.12),
        )
        y += 16
        for line in _wrap_lines(body_lines, width=90):
            ensure_space(16)
            page.insert_text(
                (52, y),
                line,
                fontsize=9.2,
                fontname="helv",
                color=(0.12, 0.14, 0.18),
            )
            y += 13
        y += 10

    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes
