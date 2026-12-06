from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    LargeBinary,
    String,
    Text,
    TypeDecorator,
    UniqueConstraint,
    cast,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from pgvector.sqlalchemy import Vector

from app.database import Base, is_pgvector_available


class EmbeddingVectorType(TypeDecorator):
    """Stores 768-d embeddings as pgvector when available, or JSONB/JSON fallback."""

    impl = JSON
    cache_ok = True

    class comparator_factory(TypeDecorator.Comparator):
        """Expose pgvector distance operators on the TypeDecorator column."""

        def cosine_distance(self, other):
            return cast(self.expr, Vector(768)).cosine_distance(other)

    def load_dialect_impl(self, dialect):
        if dialect.name == "postgresql":
            if is_pgvector_available():
                return dialect.type_descriptor(Vector(768))
            return dialect.type_descriptor(JSONB())
        return dialect.type_descriptor(JSON())


def utc_now() -> datetime:
    """Return current UTC timestamp."""
    return datetime.now(timezone.utc)


class User(Base):
    """Platform user (e.g., risk consultant, compliance reviewer, admin)."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(50), default="consultant", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )

    documents: Mapped[list["Document"]] = relationship(back_populates="uploader")
    audit_logs: Mapped[list["AuditLog"]] = relationship(back_populates="user")


class Document(Base):
    """Uploaded corporate policy, project spec, or compliance document."""

    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    file_path: Mapped[str] = mapped_column(String(500), nullable=False)
    file_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    file_data: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    content_type: Mapped[str] = mapped_column(String(100), default="application/pdf")
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    page_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    extracted_text: Mapped[str] = mapped_column(Text, default="", nullable=False)
    simplified_explanation: Mapped[str | None] = mapped_column(Text, nullable=True)
    analysis_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(50), default="processed", nullable=False)
    uploaded_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    uploader: Mapped["User | None"] = relationship(back_populates="documents")
    chunks: Mapped[list["DocumentChunk"]] = relationship(
        back_populates="document", cascade="all, delete-orphan"
    )
    assessments: Mapped[list["RiskAssessment"]] = relationship(
        back_populates="document", cascade="all, delete-orphan"
    )


class DocumentChunk(Base):
    """Text chunk and vector embedding belonging to a document for RAG retrieval."""

    __tablename__ = "document_chunks"
    __table_args__ = (
        UniqueConstraint("document_id", "chunk_index", name="uq_document_chunk_index"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    # Uses native pgvector on PostgreSQL when available and JSONB/JSON fallback otherwise.
    embedding: Mapped[list[float] | None] = mapped_column(
        EmbeddingVectorType(),
        nullable=True,
    )

    document: Mapped["Document"] = relationship(back_populates="chunks")


class SchemaMigration(Base):
    """Tracks applied versioned database migrations for safe non-destructive upgrades."""

    __tablename__ = "schema_migrations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    version: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    checksum: Mapped[str | None] = mapped_column(String(64), nullable=True)
    applied_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class RiskCategoryRecord(Base):
    """Standardized enterprise risk categories with default business process mapping."""

    __tablename__ = "risk_categories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False, index=True)
    display_name: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    default_process_name: Mapped[str] = mapped_column(String(150), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    assessments: Mapped[list["RiskAssessment"]] = relationship(back_populates="category_ref")


class BusinessProcess(Base):
    """Business process evaluated during risk and compliance reviews."""

    __tablename__ = "business_processes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    process_name: Mapped[str] = mapped_column(String(150), unique=True, nullable=False)
    risk_domain: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    assessments: Mapped[list["RiskAssessment"]] = relationship(back_populates="process")


class RiskAssessment(Base):
    """Identified risk finding, inherent/residual scoring, and consultant review state."""

    __tablename__ = "risk_assessments"
    __table_args__ = (
        Index("ix_risk_assessments_category_level", "risk_category", "risk_level"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    process_id: Mapped[int | None] = mapped_column(
        ForeignKey("business_processes.id", ondelete="SET NULL"), nullable=True
    )
    category_id: Mapped[int | None] = mapped_column(
        ForeignKey("risk_categories.id", ondelete="SET NULL"), nullable=True, index=True
    )
    risk_title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    risk_category: Mapped[str] = mapped_column(String(100), nullable=False)
    risk_description: Mapped[str] = mapped_column(Text, nullable=False)
    supporting_page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    potential_business_impact: Mapped[str | None] = mapped_column(Text, nullable=True)
    suggested_mitigation: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Active score (reflects inherent initially, or residual once consultant reviews controls)
    likelihood: Mapped[int] = mapped_column(Integer, nullable=False)
    impact: Mapped[int] = mapped_column(Integer, nullable=False)
    risk_score: Mapped[int] = mapped_column(Integer, nullable=False)
    risk_level: Mapped[str] = mapped_column(String(30), nullable=False)

    # Inherent risk (before controls)
    inherent_likelihood: Mapped[int | None] = mapped_column(Integer, nullable=True)
    inherent_impact: Mapped[int | None] = mapped_column(Integer, nullable=True)
    inherent_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    inherent_level: Mapped[str | None] = mapped_column(String(30), nullable=True)

    # Consultant control evaluation & residual risk (calculated only after human review)
    control_effectiveness: Mapped[str] = mapped_column(
        String(30), default="not_evaluated", nullable=False
    )
    residual_likelihood: Mapped[int | None] = mapped_column(Integer, nullable=True)
    residual_impact: Mapped[int | None] = mapped_column(Integer, nullable=True)
    residual_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    residual_level: Mapped[str | None] = mapped_column(String(30), nullable=True)

    confidence: Mapped[str] = mapped_column(String(30), default="medium", nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="pending_review", nullable=False)
    treatment_status: Mapped[str] = mapped_column(
        String(40), default="not_started", nullable=False
    )
    treatment_plan: Mapped[str | None] = mapped_column(Text, nullable=True)
    treatment_owner: Mapped[str | None] = mapped_column(String(150), nullable=True)
    target_date: Mapped[str | None] = mapped_column(String(40), nullable=True)
    reviewer_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )

    document: Mapped["Document"] = relationship(back_populates="assessments")
    process: Mapped["BusinessProcess | None"] = relationship(back_populates="assessments")
    category_ref: Mapped["RiskCategoryRecord | None"] = relationship(back_populates="assessments")
    reviewer: Mapped["User | None"] = relationship(foreign_keys=[reviewed_by])
    control_gaps: Mapped[list["ControlGap"]] = relationship(
        back_populates="assessment", cascade="all, delete-orphan"
    )
    recommendations: Mapped[list["Recommendation"]] = relationship(
        back_populates="assessment", cascade="all, delete-orphan"
    )
    approvals: Mapped[list["ReviewApproval"]] = relationship(
        back_populates="finding", cascade="all, delete-orphan"
    )
    control_mappings: Mapped[list["RiskControlMapping"]] = relationship(
        back_populates="risk", cascade="all, delete-orphan"
    )


class ReviewApproval(Base):
    """Human-in-the-loop approval decision audit trail for a risk finding."""

    __tablename__ = "review_approvals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    finding_id: Mapped[int] = mapped_column(
        ForeignKey("risk_assessments.id", ondelete="CASCADE"), nullable=False, index=True
    )
    reviewer_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    previous_status: Mapped[str] = mapped_column(String(40), nullable=False)
    new_status: Mapped[str] = mapped_column(String(40), nullable=False)
    review_comments: Mapped[str | None] = mapped_column(Text, nullable=True)
    decision_timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, index=True
    )

    finding: Mapped["RiskAssessment"] = relationship(back_populates="approvals")
    reviewer: Mapped["User | None"] = relationship(foreign_keys=[reviewer_id])


class ControlGap(Base):
    """Control gap and supporting evidence tied to a risk assessment."""

    __tablename__ = "control_gaps"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    assessment_id: Mapped[int] = mapped_column(
        ForeignKey("risk_assessments.id", ondelete="CASCADE"), nullable=False, index=True
    )
    gap_description: Mapped[str] = mapped_column(Text, nullable=False)
    evidence: Mapped[str] = mapped_column(Text, nullable=False)
    gap_classification: Mapped[str] = mapped_column(
        String(40), default="documented_gap", nullable=False
    )
    supporting_page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_confirmed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    assessment: Mapped["RiskAssessment"] = relationship(back_populates="control_gaps")


class Recommendation(Base):
    """Corrective action recommended for a risk assessment."""

    __tablename__ = "recommendations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    assessment_id: Mapped[int] = mapped_column(
        ForeignKey("risk_assessments.id", ondelete="CASCADE"), nullable=False, index=True
    )
    recommendation: Mapped[str] = mapped_column(Text, nullable=False)
    priority: Mapped[str] = mapped_column(String(30), default="medium", nullable=False)
    is_accepted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    assessment: Mapped["RiskAssessment"] = relationship(back_populates="recommendations")


class InternalControl(Base):
    """Reference baseline internal control definition across enterprise risk categories."""

    __tablename__ = "internal_controls"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    control_code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    control_name: Mapped[str] = mapped_column(String(200), nullable=False)
    control_description: Mapped[str] = mapped_column(Text, nullable=False)
    control_category: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    expected_requirements: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    assessments: Mapped[list["ControlAssessment"]] = relationship(back_populates="control")


class ControlAssessment(Base):
    """Policy-level internal control gap evaluation and operating effectiveness verification."""

    __tablename__ = "control_assessments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    control_id: Mapped[int | None] = mapped_column(
        ForeignKey("internal_controls.id", ondelete="SET NULL"), nullable=True, index=True
    )
    process_id: Mapped[int | None] = mapped_column(
        ForeignKey("business_processes.id", ondelete="SET NULL"), nullable=True, index=True
    )
    assessed_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    control_name: Mapped[str] = mapped_column(String(200), nullable=False)
    control_description: Mapped[str] = mapped_column(Text, nullable=False)
    control_category: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    control_owner: Mapped[str | None] = mapped_column(String(150), nullable=True)
    review_frequency: Mapped[str | None] = mapped_column(String(80), nullable=True)
    expected_requirements: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    identified_gaps: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)

    has_owner_reviewer: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    has_review_frequency: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    has_approver: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    has_evidence_maintained: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    has_unauthorized_action: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    policy_evidence: Mapped[str] = mapped_column(Text, nullable=False)
    supporting_page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    control_classification: Mapped[str] = mapped_column(
        String(40), default="incomplete_control_documentation", nullable=False
    )
    effectiveness_status: Mapped[str] = mapped_column(
        String(40), default="incomplete", nullable=False
    )
    ai_confidence: Mapped[str] = mapped_column(String(30), default="medium", nullable=False)
    review_status: Mapped[str] = mapped_column(
        String(30), default="pending_review", nullable=False
    )
    recommended_action: Mapped[str] = mapped_column(Text, default="", nullable=False)
    reviewer_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    verified_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )

    document: Mapped["Document"] = relationship()
    control: Mapped["InternalControl | None"] = relationship(back_populates="assessments")
    process: Mapped["BusinessProcess | None"] = relationship()
    verifier: Mapped["User | None"] = relationship(foreign_keys=[verified_by])
    risk_mappings: Mapped[list["RiskControlMapping"]] = relationship(
        back_populates="control_assessment", cascade="all, delete-orphan"
    )


class RiskControlMapping(Base):
    """Explicit many-to-many link associating enterprise risks with internal control assessments."""

    __tablename__ = "risk_control_mappings"
    __table_args__ = (
        UniqueConstraint("risk_id", "control_assessment_id", name="uq_risk_control_pair"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    risk_id: Mapped[int] = mapped_column(
        ForeignKey("risk_assessments.id", ondelete="CASCADE"), nullable=False, index=True
    )
    control_assessment_id: Mapped[int] = mapped_column(
        ForeignKey("control_assessments.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    risk: Mapped["RiskAssessment"] = relationship(back_populates="control_mappings")
    control_assessment: Mapped["ControlAssessment"] = relationship(back_populates="risk_mappings")


class AiModelEvaluation(Base):
    """Measured ML model evaluation, data quality, fairness, explainability, and AI summary."""

    __tablename__ = "ai_model_evaluations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    evaluated_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    model_name: Mapped[str] = mapped_column(String(150), nullable=False)
    model_version: Mapped[str] = mapped_column(String(64), default="1.0", nullable=False)
    dataset_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    target_column: Mapped[str] = mapped_column(String(100), nullable=False)
    prediction_column: Mapped[str] = mapped_column(String(100), nullable=False)
    protected_column: Mapped[str | None] = mapped_column(String(100), nullable=True)
    row_count: Mapped[int] = mapped_column(Integer, nullable=False)
    column_count: Mapped[int] = mapped_column(Integer, nullable=False)

    measured_metrics: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    confusion_matrix_data: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    data_quality_report: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    fairness_status: Mapped[str] = mapped_column(String(60), nullable=False)
    fairness_report: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    explainability_status: Mapped[str] = mapped_column(String(60), nullable=False)
    explainability_report: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    model_risk_level: Mapped[str] = mapped_column(String(30), nullable=False)
    ai_business_explanation: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    evaluator: Mapped["User | None"] = relationship(foreign_keys=[evaluated_by])
    checklist_items: Mapped[list["ModelGovernanceChecklistItem"]] = relationship(
        back_populates="evaluation", cascade="all, delete-orphan"
    )


class ModelGovernanceChecklistItem(Base):
    """Governance checklist tracking readiness for an AI model evaluation."""

    __tablename__ = "model_governance_checklists"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    evaluation_id: Mapped[int] = mapped_column(
        ForeignKey("ai_model_evaluations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    item_key: Mapped[str] = mapped_column(String(80), nullable=False)
    item_label: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(String(40), default="not_evaluated", nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )

    evaluation: Mapped["AiModelEvaluation"] = relationship(back_populates="checklist_items")


class AuditLog(Base):
    """Immutable audit trail of system and consultant actions."""

    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(50), nullable=False)
    resource_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    outcome: Mapped[str] = mapped_column(String(20), default="success", nullable=False)
    details: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, index=True
    )

    user: Mapped["User | None"] = relationship(back_populates="audit_logs")
