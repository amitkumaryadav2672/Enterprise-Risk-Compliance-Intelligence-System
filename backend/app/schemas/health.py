from pydantic import BaseModel


class HealthResponse(BaseModel):
    """Basic API health check response."""

    status: str
    app_name: str
    environment: str
    max_upload_size_mb: int = 10


class DatabaseHealthResponse(BaseModel):
    """Database connectivity and pgvector status response."""

    status: str
    database_dialect: str
    pgvector_enabled: bool | None = None
    detail: str | None = None
