from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.schemas.health import DatabaseHealthResponse, HealthResponse


router = APIRouter(tags=["Health"])


@router.get("/", summary="Root endpoint")
def home():
    """Return service banner matching Phase 1 milestone check."""
    return {
        "message": "Enterprise Risk Intelligence System is running!",
        "status": "success",
    }


@router.get("/health", response_model=HealthResponse, summary="Application health check")
def health_check() -> HealthResponse:
    """Return application status and active environment."""
    settings = get_settings()
    return HealthResponse(
        status="healthy",
        app_name=settings.app_name,
        environment=settings.app_env,
        max_upload_size_mb=settings.effective_max_upload_size_mb,
    )


@router.get(
    "/health/db",
    response_model=DatabaseHealthResponse,
    summary="Database and pgvector health check",
)
def database_health_check(db: Session = Depends(get_db)) -> DatabaseHealthResponse:
    """Verify PostgreSQL connectivity and whether pgvector extension is installed."""
    try:
        db.execute(text("SELECT 1"))
        dialect = db.bind.dialect.name if db.bind is not None else "unknown"
        pgvector_enabled: bool | None = None
        if dialect == "postgresql":
            result = db.execute(
                text("SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector')")
            ).scalar()
            pgvector_enabled = bool(result)
        return DatabaseHealthResponse(
            status="healthy",
            database_dialect=dialect,
            pgvector_enabled=pgvector_enabled,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Database connection failed: {exc}",
        ) from exc
