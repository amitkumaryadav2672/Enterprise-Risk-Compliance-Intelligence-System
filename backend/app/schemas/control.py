from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.prompts.risk_prompt import normalize_risk_category


ControlClassification = Literal[
    "not_mentioned_in_policy",
    "incomplete_control_documentation",
    "incomplete_control",
    "documented_gap",
    "documented_sufficiently",
    "verified_effective",
]
ControlEffectivenessStatus = Literal[
    "undocumented",
    "incomplete",
    "documented",
    "ineffective",
    "partially_effective",
    "verified_effective",
]


class LlmControlEvaluationItem(BaseModel):
    control_name: str = Field(..., min_length=3, max_length=200)
    control_description: str = Field(..., min_length=5)
    control_category: str = Field(..., min_length=3, max_length=100)
    business_process: str | None = Field(default=None, max_length=150)
    control_owner: str | None = Field(default=None, max_length=150)
    review_frequency: str | None = Field(default=None, max_length=80)
    expected_requirements: list[str] = Field(default_factory=list)
    identified_gaps: list[str] = Field(default_factory=list)
    policy_evidence: str = Field(..., min_length=3)
    supporting_page_number: int | None = Field(default=None, ge=1)
    control_classification: ControlClassification = "incomplete_control_documentation"
    ai_confidence: Literal["low", "medium", "high"] = "medium"
    recommended_action: str = Field(default="", min_length=0)

    @field_validator("control_category", mode="before")
    @classmethod
    def normalize_category(cls, v: str) -> str:
        return normalize_risk_category(str(v))

    @field_validator("control_classification", mode="before")
    @classmethod
    def normalize_classification(cls, v: str) -> str:
        if isinstance(v, str) and v.strip() == "incomplete_control":
            return "incomplete_control_documentation"
        return v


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
    process_id: int | None = None
    process_name: str | None = None
    control_name: str
    control_description: str
    control_category: str
    control_owner: str | None = None
    review_frequency: str | None = None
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
    ai_confidence: str = "medium"
    review_status: str = "pending_review"
    recommended_action: str
    reviewer_notes: str | None = None
    verified_by: int | None = None
    verified_at: datetime | None = None
    linked_risk_ids: list[int] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class ControlAnalyzeResponse(BaseModel):
    document_id: int
    document_name: str
    summary: str
    controls_assessed: int
    assessments: list[ControlAssessmentOut]
