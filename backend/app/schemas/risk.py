from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.prompts.risk_prompt import normalize_risk_category


RiskCategory = Literal[
    "Operational",
    "Financial",
    "Compliance",
    "Data Security",
    "Technology",
    "AI and Model",
    "Third-Party",
]
ConfidenceLevel = Literal["low", "medium", "high"]
PriorityLevel = Literal["low", "medium", "high", "critical"]
ReviewStatus = Literal[
    "draft",
    "pending_review",
    "approved",
    "rejected",
    "modified",
    "changes_requested",
]
TreatmentStatus = Literal["not_started", "in_progress", "mitigated", "accepted"]
ApprovalDecision = Literal["approved", "rejected", "changes_requested"]
GapClassification = Literal[
    "documented_gap",
    "incomplete_control_documentation",
    "incomplete_control",
    "not_mentioned_in_policy",
    "documented_sufficiently",
    "verified_effective",
]
ControlEffectiveness = Literal[
    "not_evaluated",
    "ineffective",
    "partially_effective",
    "effective",
    "verified_effective",
]


class LlmControlGap(BaseModel):
    gap_description: str = Field(..., min_length=3)
    gap_classification: GapClassification = "documented_gap"
    supporting_page_number: int | None = Field(default=None, ge=1)
    is_confirmed: bool = True

    @field_validator("gap_classification", mode="before")
    @classmethod
    def normalize_gap_classification(cls, v: str) -> str:
        if isinstance(v, str) and v.strip() == "incomplete_control":
            return "incomplete_control_documentation"
        return v


class LlmRecommendation(BaseModel):
    recommendation: str = Field(..., min_length=3)
    priority: PriorityLevel = "medium"


class LlmRiskFinding(BaseModel):
    risk_title: str | None = Field(default=None, min_length=3, max_length=255)
    risk_category: RiskCategory

    @field_validator("risk_category", mode="before")
    @classmethod
    def normalize_category(cls, v: str) -> str:
        if isinstance(v, str):
            return normalize_risk_category(v)
        return v
    business_process: str | None = Field(default=None, max_length=150)
    risk_description: str = Field(..., min_length=5)
    supporting_page_number: int | None = Field(default=None, ge=1)
    evidence: str = Field(..., min_length=3)
    potential_business_impact: str | None = None
    suggested_mitigation: str | None = None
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
    gap_classification: str = "documented_gap"
    supporting_page_number: int | None = None
    is_confirmed: bool


class RecommendationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    recommendation: str
    priority: str
    is_accepted: bool = False


class ReviewApprovalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    finding_id: int
    reviewer_id: int | None = None
    reviewer_name: str | None = None
    previous_status: str
    new_status: str
    review_comments: str | None = None
    decision_timestamp: datetime


class RiskAssessmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    document_id: int
    document_name: str = ""
    process_id: int | None = None
    process_name: str | None = None
    process_domain: str | None = None
    risk_title: str | None = None
    risk_category: str
    risk_category_display: str = ""
    risk_description: str
    supporting_page_number: int | None = None
    potential_business_impact: str | None = None
    suggested_mitigation: str | None = None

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
    residual_calculation_method: str | None = None

    confidence: str
    status: str
    treatment_status: str = "not_started"
    treatment_plan: str | None = None
    treatment_owner: str | None = None
    target_date: str | None = None
    reviewer_notes: str | None = None
    created_by: int | None = None
    reviewed_by: int | None = None
    reviewed_at: datetime | None = None
    control_gaps: list[ControlGapOut] = Field(default_factory=list)
    recommendations: list[RecommendationOut] = Field(default_factory=list)
    approvals: list[ReviewApprovalOut] = Field(default_factory=list)
    linked_control_ids: list[int] = Field(default_factory=list)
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
    treatment_status: TreatmentStatus | None = None
    likelihood: int | None = Field(default=None, ge=1, le=5)
    impact: int | None = Field(default=None, ge=1, le=5)
    control_effectiveness: ControlEffectiveness | None = None
    residual_likelihood: int | None = Field(default=None, ge=1, le=5)
    residual_impact: int | None = Field(default=None, ge=1, le=5)
    treatment_plan: str | None = None
    treatment_owner: str | None = Field(default=None, max_length=150)
    target_date: str | None = Field(default=None, max_length=40)
    reviewer_notes: str | None = None
    confirmed_gap_ids: list[int] | None = None
    accepted_recommendation_ids: list[int] | None = None


class RiskHeatmapCell(BaseModel):
    likelihood: int
    impact: int
    score: int
    severity: str
    count: int


class RiskHeatmapResponse(BaseModel):
    total_risks: int
    by_severity: dict[str, int]
    by_category: dict[str, int]
    by_status: dict[str, int]
    matrix: list[RiskHeatmapCell]
    assessments: list[RiskAssessmentOut]


class ApprovalDecisionRequest(BaseModel):
    decision: ApprovalDecision
    review_comments: str | None = Field(default=None, max_length=2000)


class RiskCategoryMeta(BaseModel):
    id: int
    name: str
    display_name: str
    description: str
    default_process_name: str


class SeverityBandMeta(BaseModel):
    label: str
    min_score: int
    max_score: int
    color_token: str


class RiskMetadataResponse(BaseModel):
    categories: list[RiskCategoryMeta]
    severity_bands: list[SeverityBandMeta]
    review_statuses: list[str]
    treatment_statuses: list[str]
    gap_classifications: list[str]
    residual_calculation_documentation: dict[str, str]
