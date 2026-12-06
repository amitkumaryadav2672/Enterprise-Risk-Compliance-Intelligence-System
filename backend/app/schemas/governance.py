from datetime import datetime
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field


ChecklistStatus = Literal["passed", "attention_needed", "not_evaluated"]


class ChecklistItemUpdateRequest(BaseModel):
    status: ChecklistStatus
    notes: str | None = Field(default=None, max_length=1000)


class ModelGovernanceChecklistItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    evaluation_id: int
    item_key: str
    item_label: str
    status: str
    notes: str | None = None
    updated_by: int | None = None
    updated_at: datetime


class AiModelEvaluationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    evaluated_by: int | None = None
    model_name: str
    model_version: str
    dataset_filename: str
    target_column: str
    prediction_column: str
    protected_column: str | None = None
    row_count: int
    column_count: int
    measured_metrics: dict[str, Any]
    confusion_matrix_data: dict[str, Any]
    data_quality_report: dict[str, Any]
    fairness_status: str
    fairness_report: dict[str, Any]
    explainability_status: str
    explainability_report: dict[str, Any]
    model_risk_level: str
    ai_business_explanation: str | None = None
    checklist_items: list[ModelGovernanceChecklistItemOut] = Field(default_factory=list)
    created_at: datetime
