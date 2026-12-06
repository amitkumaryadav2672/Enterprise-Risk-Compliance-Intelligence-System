from collections.abc import Generator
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


def _apply_safe_column_migrations() -> None:
    """Add new columns to pre-existing tables without losing stored data."""
    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())

    alter_statements: list[tuple[str, str, str]] = [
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
