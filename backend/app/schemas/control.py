from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


ControlClassification = Literal[
    "not_mentioned_in_policy",
    "incomplete_control",
    "documented_gap",
    "verified_effective",
]
ControlEffectivenessStatus = Literal[
    "undocumented",
    "incomplete",
    "ineffective",
    "partially_effective",
    "verified_effective",
]


class LlmControlEvaluationItem(BaseModel):
    control_name: str = Field(..., min_length=3, max_length=200)
    control_description: str = Field(..., min_length=5)
    control_category: str = Field(..., min_length=3, max_length=100)
    expected_requirements: list[str] = Field(default_factory=list)
    identified_gaps: list[str] = Field(default_factory=list)
    policy_evidence: str = Field(..., min_length=3)
    supporting_page_number: int | None = Field(default=None, ge=1)
    control_classification: ControlClassification = "incomplete_control"
    recommended_action: str = Field(default="", min_length=0)


class LlmControlAnalysisPayload(BaseModel):
    summary: str = ""
    controls: list[LlmControlEvaluationItem] = Field(default_factory=list)


class ControlAnalyzeRequest(BaseModel):
    focus_category: str | None = None
    replace_existing: bool = True


class ControlVerifyRequest(BaseModel):
    effectiveness_status: ControlEffectivenessStatus
    control_classification: ControlClassification | None = None
    reviewer_notes: str | None = None


class ControlAssessmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    document_id: int
    document_name: str = ""
    control_id: int | None = None
    control_name: str
    control_description: str
    control_category: str
    expected_requirements: list[str] = Field(default_factory=list)
    identified_gaps: list[str] = Field(default_factory=list)
    has_owner_reviewer: bool = False
    has_review_frequency: bool = False
    has_approver: bool = False
    has_evidence_maintained: bool = False
    has_unauthorized_action: bool = False
    completeness_score: int = 0
    policy_evidence: str
    supporting_page_number: int | None = None
    control_classification: str
    effectiveness_status: str
    recommended_action: str
    reviewer_notes: str | None = None
    verified_by: int | None = None
    verified_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class ControlAnalyzeResponse(BaseModel):
    document_id: int
    document_name: str
    summary: str
    controls_assessed: int
    assessments: list[ControlAssessmentOut]
