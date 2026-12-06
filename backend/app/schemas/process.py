from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.prompts.risk_prompt import normalize_risk_category


class BusinessProcessCreate(BaseModel):
    process_name: str = Field(..., min_length=2, max_length=150)
    risk_domain: str | None = Field(default=None, max_length=100)
    description: str = Field(default="", max_length=1000)

    @field_validator("process_name", mode="before")
    @classmethod
    def clean_name(cls, v: str) -> str:
        return " ".join(str(v).strip().split())

    @field_validator("risk_domain", mode="before")
    @classmethod
    def clean_domain(cls, v: str | None) -> str | None:
        if v is None or not str(v).strip():
            return None
        return normalize_risk_category(str(v))


class BusinessProcessUpdate(BaseModel):
    process_name: str | None = Field(default=None, min_length=2, max_length=150)
    risk_domain: str | None = Field(default=None, max_length=100)
    description: str | None = Field(default=None, max_length=1000)

    @field_validator("process_name", mode="before")
    @classmethod
    def clean_name(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return " ".join(str(v).strip().split())

    @field_validator("risk_domain", mode="before")
    @classmethod
    def clean_domain(cls, v: str | None) -> str | None:
        if v is None or not str(v).strip():
            return None
        return normalize_risk_category(str(v))


class BusinessProcessOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    process_name: str
    risk_domain: str | None = None
    description: str = ""
    risk_count: int = 0
    control_count: int = 0
    unresolved_gap_count: int = 0
    created_at: datetime


class RiskControlMappingCreate(BaseModel):
    risk_id: int = Field(..., ge=1)
    control_assessment_id: int = Field(..., ge=1)
    notes: str | None = Field(default=None, max_length=500)


class RiskControlMappingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    risk_id: int
    risk_title: str | None = None
    risk_category: str = ""
    process_name: str | None = None
    control_assessment_id: int
    control_name: str = ""
    control_category: str = ""
    effectiveness_status: str = ""
    notes: str | None = None
    created_by: int | None = None
    created_at: datetime
