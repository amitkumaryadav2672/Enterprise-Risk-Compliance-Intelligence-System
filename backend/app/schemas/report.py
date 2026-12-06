from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field

from app.schemas.control import ControlAssessmentOut
from app.schemas.governance import AiModelEvaluationOut
from app.schemas.risk import RiskAssessmentOut


class AuditLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int | None = None
    action: str
    resource_type: str
    resource_id: int | None = None
    outcome: str = "success"
    details: str | None = None
    metadata_json: dict | None = None
    created_at: datetime


class DocumentReportItem(BaseModel):
    id: int
    original_filename: str
    page_count: int
    chunk_count: int
    status: str
    uploaded_at: datetime


class ReportSummaryResponse(BaseModel):
    generated_at: datetime
    total_documents: int
    total_chunks: int
    total_assessments: int
    by_risk_level: dict[str, int]
    by_category: dict[str, int]
    by_status: dict[str, int]
    documents: list[DocumentReportItem]
    assessments: list[RiskAssessmentOut]
    control_assessments: list[ControlAssessmentOut] = Field(default_factory=list)
    model_evaluations: list[AiModelEvaluationOut] = Field(default_factory=list)
    recent_audit_logs: list[AuditLogOut]
