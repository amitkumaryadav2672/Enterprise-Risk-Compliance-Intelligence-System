from fastapi import APIRouter, Depends
from fastapi.responses import PlainTextResponse, Response
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User
from app.schemas.report import ReportSummaryResponse
from app.services.auth_service import get_current_user
from app.services.pdf_report_service import render_pdf_report
from app.services.report_service import generate_report_summary, render_markdown_report


router = APIRouter(prefix="/api/v1/reports", tags=["Reports & Audit Trail"])


@router.get(
    "/summary",
    response_model=ReportSummaryResponse,
    summary="Generate structured executive risk & compliance report",
)
def get_report_summary(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReportSummaryResponse:
    """Return live risk metrics, findings, document inventory, and audit logs for user."""
    return generate_report_summary(db, current_user)


@router.get(
    "/export/markdown",
    response_class=PlainTextResponse,
    summary="Export structured risk report as Markdown",
)
def export_markdown_report(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PlainTextResponse:
    """Download the structured risk and compliance assessment report in Markdown format."""
    summary = generate_report_summary(db, current_user)
    markdown = render_markdown_report(summary)
    return PlainTextResponse(
        content=markdown,
        media_type="text/markdown",
        headers={"Content-Disposition": 'attachment; filename="enterprise-risk-report.md"'},
    )


@router.get(
    "/export/pdf",
    summary="Export structured enterprise risk, control, and AI governance report as PDF",
)
def export_pdf_report(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """Download stakeholder-ready multi-page PDF report."""
    summary = generate_report_summary(db, current_user)
    pdf_bytes = render_pdf_report(summary)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="enterprise-risk-report.pdf"'},
    )
