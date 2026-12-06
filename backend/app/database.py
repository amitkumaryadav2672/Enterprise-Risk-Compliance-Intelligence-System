from collections.abc import Generator
import hashlib
import logging
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import NullPool

from app.config import get_settings

logger = logging.getLogger(__name__)


class Base(DeclarativeBase):
    """Base class for all SQLAlchemy ORM models."""


settings = get_settings()

connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
engine_kwargs: dict = {
    "pool_pre_ping": True,
    "connect_args": connect_args,
}
if settings.is_vercel and not settings.database_url.startswith("sqlite"):
    # Serverless functions should not hold long-lived connection pools.
    engine_kwargs["poolclass"] = NullPool

engine = create_engine(settings.database_url, **engine_kwargs)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

_PGVECTOR_AVAILABLE: bool | None = None


def is_pgvector_available() -> bool:
    """Lazily detect and cache whether the pgvector extension is available in PostgreSQL."""
    global _PGVECTOR_AVAILABLE
    if engine.dialect.name != "postgresql":
        return False
    if _PGVECTOR_AVAILABLE is not None:
        return _PGVECTOR_AVAILABLE
    try:
        with engine.connect() as conn:
            _PGVECTOR_AVAILABLE = bool(
                conn.execute(
                    text(
                        "SELECT EXISTS (SELECT 1 FROM pg_available_extensions WHERE name = 'vector')"
                    )
                ).scalar()
            )
    except Exception as exc:
        logger.warning("Could not inspect pg_available_extensions; defaulting to JSONB: %s", exc)
        _PGVECTOR_AVAILABLE = False
    return _PGVECTOR_AVAILABLE


def reset_pgvector_cache() -> None:
    """Reset cached pgvector availability (used in tests or re-init)."""
    global _PGVECTOR_AVAILABLE
    _PGVECTOR_AVAILABLE = None


def get_db() -> Generator[Session, None, None]:
    """Yield a database session per request and close it afterward."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


DEFAULT_CATEGORY_DEFINITIONS: list[tuple[str, str, str]] = [
    (
        "Operational",
        "Operational execution, incident response, continuity, change management, and SLA risks.",
        "Operations & Incident Management",
    ),
    (
        "Financial",
        "Payment approval, segregation of duties, reconciliation, and financial reporting risks.",
        "Financial Controls & Treasury",
    ),
    (
        "Compliance",
        "Regulatory alignment, policy governance, attestation, and audit evidence retention risks.",
        "Regulatory & Policy Compliance",
    ),
    (
        "Data Security",
        "Access control, authentication, encryption, data retention, and monitoring risks.",
        "Information & Data Security",
    ),
    (
        "Technology",
        "IT infrastructure, system resilience, endpoint security, patching, and architecture risks.",
        "Enterprise IT & Infrastructure",
    ),
    (
        "AI and Model",
        "AI/ML model governance, bias/fairness, explainability, drift, and dataset quality risks.",
        "AI & Model Lifecycle Governance",
    ),
    (
        "Third-Party",
        "Vendor due diligence, DPA, sub-processor oversight, and third-party offboarding risks.",
        "Vendor & Third-Party Risk Management",
    ),
]


def _add_columns_safely(alter_statements: list[tuple[str, str, str]]) -> None:
    """Apply idempotent ADD COLUMN statements without dropping or rewriting existing data."""
    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())

    with engine.begin() as conn:
        for table_name, col_name, col_ddl in alter_statements:
            if table_name not in existing_tables:
                continue
            cols = {col["name"] for col in inspector.get_columns(table_name)}
            if col_name not in cols:
                ddl = col_ddl
                if engine.dialect.name == "sqlite" and "REFERENCES" in ddl:
                    ddl = "INTEGER"
                if engine.dialect.name == "sqlite" and "TIMESTAMP WITH TIME ZONE" in ddl:
                    ddl = "DATETIME"
                conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {ddl}"))


def ensure_phase2_reference_data(db: Session) -> tuple[dict[str, object], dict[str, object]]:
    """Idempotently seed standardized 6+1 risk categories and default business processes."""
    from sqlalchemy import select
    from app.models import BusinessProcess, RiskCategoryRecord

    existing_cats = {c.name: c for c in db.scalars(select(RiskCategoryRecord)).all()}
    existing_procs = {p.process_name: p for p in db.scalars(select(BusinessProcess)).all()}
    changed = False

    for name, desc, proc_name in DEFAULT_CATEGORY_DEFINITIONS:
        display = f"{name} Risk" if not name.endswith("Risk") else name
        if name not in existing_cats:
            cat = RiskCategoryRecord(
                name=name,
                display_name=display,
                description=desc,
                default_process_name=proc_name,
            )
            db.add(cat)
            existing_cats[name] = cat
            changed = True
        elif not existing_cats[name].display_name:
            existing_cats[name].display_name = display
            changed = True
        if proc_name not in existing_procs:
            proc = BusinessProcess(
                process_name=proc_name,
                risk_domain=name,
                description=f"Default enterprise business process for {name} Risk",
            )
            db.add(proc)
            existing_procs[proc_name] = proc
            changed = True
        elif not existing_procs[proc_name].risk_domain:
            existing_procs[proc_name].risk_domain = name
            changed = True

    if changed:
        db.flush()
    return existing_cats, existing_procs


def load_reference_maps(db: Session) -> tuple[dict[str, object], dict[str, object]]:
    """Lightweight read of seeded risk categories and business processes (seeds only if empty)."""
    from sqlalchemy import select
    from app.models import BusinessProcess, RiskCategoryRecord

    cats = {c.name: c for c in db.scalars(select(RiskCategoryRecord)).all()}
    procs = {p.process_name: p for p in db.scalars(select(BusinessProcess)).all()}
    if len(cats) < len(DEFAULT_CATEGORY_DEFINITIONS):
        return ensure_phase2_reference_data(db)
    return cats, procs


DEFAULT_INTERNAL_CONTROL_CATALOG: list[tuple[str, str, str, str, list[str]]] = [
    (
        "CTRL-DS-01",
        "Periodic User Access Review & Recertification",
        "Ensure user access permissions are reviewed by a named owner on a defined cadence with approval, evidence retention, and revocation procedures.",
        "Data Security",
        [
            "Named reviewer or control owner",
            "Explicit review frequency (e.g. quarterly or monthly)",
            "Authorized access approver sign-off",
            "Retained audit evidence / review logs",
            "Remediation workflow when unauthorized access is found",
        ],
    ),
    (
        "CTRL-FN-01",
        "Financial Approval Matrix & Segregation of Duties",
        "Enforce tiered monetary approval limits, independent vendor bank verification, and separation between setup, approval, and payment execution.",
        "Financial",
        [
            "Monetary approval thresholds and named approvers",
            "Segregation of Duties (SoD) across setup and payment",
            "Independent callback verification for bank changes",
            "Scheduled bank & ledger reconciliation evidence",
            "Exception escalation for out-of-band transactions",
        ],
    ),
    (
        "CTRL-TP-01",
        "Third-Party Vendor Security Due Diligence & Offboarding",
        "Require pre-onboarding SOC 2/ISO 27001 review, signed DPA, encrypted transfer controls, annual reassessment, and data destruction verification.",
        "Third-Party",
        [
            "Designated vendor risk owner",
            "Annual reassessment frequency",
            "Procurement and security sign-off",
            "Signed DPA and SOC 2 evidence retention",
            "Offboarding access revocation & data destruction",
        ],
    ),
    (
        "CTRL-OP-01",
        "Incident Escalation SLA & Continuity Testing",
        "Define severity levels, escalation owners, containment SLAs, and scheduled backup restoration tests.",
        "Operational",
        [
            "Named incident commander / response owner",
            "Defined SLA response and backup test cadence",
            "Change/recovery sign-off authority",
            "Incident and restoration test evidence logs",
            "Containment and regulatory notification steps",
        ],
    ),
    (
        "CTRL-TC-01",
        "Privileged Access, MFA & Endpoint Compliance",
        "Enforce MFA, unique admin accountability, VPN/device checks, and time-bound elevated privilege expiration.",
        "Technology",
        [
            "IT Security ownership of privileged access",
            "Privilege expiration & quarterly review schedule",
            "Documented management approval for elevation",
            "Centralized session and authentication logging",
            "Immediate credential revocation upon anomalies",
        ],
    ),
    (
        "CTRL-CM-01",
        "Policy Governance, Exception Tracking & Audit Evidence",
        "Maintain policy attestation, compensating-control exception approvals with expiry, and auditable compliance records.",
        "Compliance",
        [
            "Compliance owner and attestation accountability",
            "Annual policy review & attestation frequency",
            "Formal exception approval with expiry date",
            "Retention of auditable compliance evidence",
            "Non-compliance escalation and remediation plan",
        ],
    ),
    (
        "CTRL-AI-01",
        "AI Model Validation, Fairness & Human Oversight",
        "Require dataset quality checks, subgroup fairness evaluation, explainability documentation, and human-in-the-loop oversight before deployment.",
        "AI and Model",
        [
            "Designated model owner and risk tier",
            "Periodic drift and performance review cadence",
            "Pre-release governance committee approval",
            "Versioned evaluation metrics & dataset evidence",
            "Fallback and rollback actions on degradation",
        ],
    ),
]


def ensure_phase3_reference_data(db: Session) -> dict[str, object]:
    """Idempotently seed baseline internal controls catalog without deleting user data."""
    from sqlalchemy import select
    from app.models import InternalControl

    existing = {c.control_code: c for c in db.scalars(select(InternalControl)).all()}
    changed = False
    for code, name, desc, cat, reqs in DEFAULT_INTERNAL_CONTROL_CATALOG:
        if code not in existing:
            item = InternalControl(
                control_code=code,
                control_name=name,
                control_description=desc,
                control_category=cat,
                expected_requirements=reqs,
            )
            db.add(item)
            existing[code] = item
            changed = True
    if changed:
        db.flush()
    return existing


def _apply_safe_column_migrations() -> None:
    """Run versioned, non-destructive database migrations tracked in schema_migrations."""
    from app.models import SchemaMigration

    v1_columns: list[tuple[str, str, str]] = [
        ("users", "is_active", "BOOLEAN NOT NULL DEFAULT TRUE"),
        ("users", "updated_at", "TIMESTAMP WITH TIME ZONE"),
        ("documents", "file_hash", "VARCHAR(64)"),
        ("documents", "file_data", "BYTEA" if engine.dialect.name == "postgresql" else "BLOB"),
        ("documents", "simplified_explanation", "TEXT"),
        ("documents", "analysis_summary", "TEXT"),
        ("risk_assessments", "inherent_likelihood", "INTEGER"),
        ("risk_assessments", "inherent_impact", "INTEGER"),
        ("risk_assessments", "inherent_score", "INTEGER"),
        ("risk_assessments", "inherent_level", "VARCHAR(30)"),
        (
            "risk_assessments",
            "control_effectiveness",
            "VARCHAR(30) NOT NULL DEFAULT 'not_evaluated'",
        ),
        ("risk_assessments", "residual_likelihood", "INTEGER"),
        ("risk_assessments", "residual_impact", "INTEGER"),
        ("risk_assessments", "residual_score", "INTEGER"),
        ("risk_assessments", "residual_level", "VARCHAR(30)"),
        ("risk_assessments", "reviewed_by", "INTEGER REFERENCES users(id) ON DELETE SET NULL"),
        ("risk_assessments", "reviewed_at", "TIMESTAMP WITH TIME ZONE"),
        ("recommendations", "is_accepted", "BOOLEAN NOT NULL DEFAULT FALSE"),
    ]

    v2_columns: list[tuple[str, str, str]] = [
        ("business_processes", "risk_domain", "VARCHAR(100)"),
        (
            "risk_assessments",
            "category_id",
            "INTEGER REFERENCES risk_categories(id) ON DELETE SET NULL",
        ),
        ("risk_assessments", "risk_title", "VARCHAR(255)"),
        ("risk_assessments", "supporting_page_number", "INTEGER"),
        ("risk_assessments", "potential_business_impact", "TEXT"),
        ("risk_assessments", "suggested_mitigation", "TEXT"),
        (
            "control_gaps",
            "gap_classification",
            "VARCHAR(40) NOT NULL DEFAULT 'documented_gap'",
        ),
        ("control_gaps", "supporting_page_number", "INTEGER"),
    ]

    v3_columns: list[tuple[str, str, str]] = [
        ("risk_assessments", "treatment_plan", "TEXT"),
        ("risk_assessments", "treatment_owner", "VARCHAR(150)"),
        ("risk_assessments", "target_date", "VARCHAR(40)"),
    ]

    v7_columns: list[tuple[str, str, str]] = [
        ("schema_migrations", "checksum", "VARCHAR(64)"),
        ("risk_categories", "display_name", "VARCHAR(120) NOT NULL DEFAULT ''"),
        ("risk_assessments", "treatment_status", "VARCHAR(40) NOT NULL DEFAULT 'not_started'"),
        (
            "risk_assessments",
            "created_by",
            "INTEGER REFERENCES users(id) ON DELETE SET NULL",
        ),
        (
            "control_assessments",
            "process_id",
            "INTEGER REFERENCES business_processes(id) ON DELETE SET NULL",
        ),
        ("control_assessments", "control_owner", "VARCHAR(150)"),
        ("control_assessments", "review_frequency", "VARCHAR(80)"),
        ("control_assessments", "ai_confidence", "VARCHAR(30) NOT NULL DEFAULT 'medium'"),
        (
            "control_assessments",
            "review_status",
            "VARCHAR(30) NOT NULL DEFAULT 'pending_review'",
        ),
        ("audit_logs", "outcome", "VARCHAR(20) NOT NULL DEFAULT 'success'"),
        (
            "audit_logs",
            "metadata_json",
            "JSONB" if engine.dialect.name == "postgresql" else "JSON",
        ),
    ]

    # Ensure additive columns always exist even on databases created before schema_migrations.
    _add_columns_safely(v1_columns)
    _add_columns_safely(v2_columns)
    _add_columns_safely(v3_columns)
    _add_columns_safely(v7_columns)

    with engine.begin() as conn:
        existing_tables = set(inspect(engine).get_table_names())
        if "risk_assessments" in existing_tables:
            conn.execute(
                text(
                    """
                    UPDATE risk_assessments
                    SET inherent_likelihood = likelihood,
                        inherent_impact = impact,
                        inherent_score = risk_score,
                        inherent_level = risk_level
                    WHERE inherent_score IS NULL
                    """
                )
            )
            if "documents" in existing_tables:
                conn.execute(
                    text(
                        """
                        UPDATE risk_assessments
                        SET created_by = (
                            SELECT uploaded_by FROM documents WHERE documents.id = risk_assessments.document_id
                        )
                        WHERE created_by IS NULL
                        """
                    )
                )

    db = SessionLocal()
    try:
        from sqlalchemy import select

        existing_records = {
            row.version: row for row in db.scalars(select(SchemaMigration)).all()
        }
        migrations = [
            (
                "v001_baseline_columns",
                "Initial user isolation, file_data persistence, and inherent/residual columns",
            ),
            (
                "v002_phase2_risk_and_process_mapping",
                "Structured risk titles, page evidence, control gap classification, and risk categories",
            ),
            (
                "v003_phase3_internal_controls",
                "Internal controls catalog and 5-element policy control gap assessments",
            ),
            (
                "v004_phase4_risk_treatment",
                "Risk treatment plan, treatment owner, and target date columns",
            ),
            (
                "v005_phase5_ai_model_governance",
                "AI model evaluations and model governance checklist tables",
            ),
            (
                "v006_phase6_review_approvals",
                "Human-in-the-loop review_approvals history table and RBAC workflow",
            ),
            (
                "v007_phase2_audit_treatment_and_mappings",
                "Treatment status, SoD creator tracking, control process/owner metadata, risk-control mappings, and structured audit outcome/metadata",
            ),
        ]
        for version, desc in migrations:
            digest = hashlib.sha256(f"{version}:{desc}".encode("utf-8")).hexdigest()[:16]
            if version not in existing_records:
                db.add(SchemaMigration(version=version, description=desc, checksum=digest))
            elif not existing_records[version].checksum:
                existing_records[version].checksum = digest

        ensure_phase2_reference_data(db)
        ensure_phase3_reference_data(db)
        db.commit()
    finally:
        db.close()


def init_db() -> None:
    """Initialize pgvector extension (when available), create tables, and migrate columns."""
    from app import models  # noqa: F401

    if engine.dialect.name == "postgresql":
        if is_pgvector_available():
            with engine.begin() as conn:
                conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        else:
            logger.warning(
                "pgvector extension is not installed on this PostgreSQL server; "
                "using JSONB for document_chunks.embedding."
            )

    Base.metadata.create_all(bind=engine)
    _apply_safe_column_migrations()
