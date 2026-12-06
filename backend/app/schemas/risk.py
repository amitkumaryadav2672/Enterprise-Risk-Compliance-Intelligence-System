from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


RiskCategory = Literal[
    "Operational",
    "Financial",
    "Compliance",
    "Data Security",
    "Third-Party",
]
ConfidenceLevel = Literal["low", "medium", "high"]
PriorityLevel = Literal["low", "medium", "high", "critical"]
ReviewStatus = Literal["pending_review", "approved", "rejected", "modified"]
ControlEffectiveness = Literal[
    "not_evaluated",
    "ineffective",
    "partially_effective",
    "effective",
]


class LlmControlGap(BaseModel):
    gap_description: str = Field(..., min_length=3)
    is_confirmed: bool = True


class LlmRecommendation(BaseModel):
    recommendation: str = Field(..., min_length=3)
    priority: PriorityLevel = "medium"


class LlmRiskFinding(BaseModel):
    risk_category: RiskCategory
    risk_description: str = Field(..., min_length=5)
    evidence: str = Field(..., min_length=3)
    control_gaps: list[LlmControlGap] = Field(default_factory=list)
    recommendations: list[LlmRecommendation] = Field(default_factory=list)
    likelihood: int = Field(..., ge=1, le=5)
    impact: int = Field(..., ge=1, le=5)
    confidence: ConfidenceLevel = "medium"


class LlmRiskAnalysisPayload(BaseModel):
    summary: str = ""
    findings: list[LlmRiskFinding] = Field(default_factory=list)


class ControlGapOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    gap_description: str
    evidence: str
    is_confirmed: bool


class RecommendationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    recommendation: str
    priority: str
    is_accepted: bool = False


class RiskAssessmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    document_id: int
    document_name: str = ""
    process_name: str | None = None
    risk_category: str
    risk_description: str

    likelihood: int
    impact: int
    risk_score: int
    risk_level: str

    inherent_likelihood: int | None = None
    inherent_impact: int | None = None
    inherent_score: int | None = None
    inherent_level: str | None = None

    control_effectiveness: str = "not_evaluated"
    residual_likelihood: int | None = None
    residual_impact: int | None = None
    residual_score: int | None = None
    residual_level: str | None = None

    confidence: str
    status: str
    reviewer_notes: str | None = None
    reviewed_by: int | None = None
    reviewed_at: datetime | None = None
    control_gaps: list[ControlGapOut] = Field(default_factory=list)
    recommendations: list[RecommendationOut] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class AnalyzeDocumentRequest(BaseModel):
    process_name: str | None = None
    replace_existing: bool = True


class AnalyzeDocumentResponse(BaseModel):
    document_id: int
    document_name: str
    summary: str
    findings_created: int
    assessments: list[RiskAssessmentOut]


class RiskReviewUpdateRequest(BaseModel):
    status: ReviewStatus | None = None
    likelihood: int | None = Field(default=None, ge=1, le=5)
    impact: int | None = Field(default=None, ge=1, le=5)
    control_effectiveness: ControlEffectiveness | None = None
    residual_likelihood: int | None = Field(default=None, ge=1, le=5)
    residual_impact: int | None = Field(default=None, ge=1, le=5)
    reviewer_notes: str | None = None
    confirmed_gap_ids: list[int] | None = None
    accepted_recommendation_ids: list[int] | None = None
