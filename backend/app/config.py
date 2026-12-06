from functools import lru_cache
import os
from pathlib import Path
import secrets
from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_DIR = Path(__file__).resolve().parent.parent
_EPHEMERAL_DEV_SECRET = secrets.token_urlsafe(32)


class Settings(BaseSettings):
    """Application settings loaded from environment variables and backend/.env."""

    app_name: str = "Enterprise Risk Intelligence System"
    app_env: str = Field(
        default="development",
        validation_alias=AliasChoices("ENVIRONMENT", "APP_ENV"),
    )
    debug: bool = True

    database_url: str = Field(
        default="postgresql+psycopg2://postgres:postgres_password@localhost:5432/enterprise_risk_db",
        validation_alias=AliasChoices("DATABASE_URL"),
    )

    upload_dir: str = "uploads"
    max_upload_size_mb: int = 10

    llm_provider: str = "gemini"
    gemini_api_key: str = Field(
        default="",
        validation_alias=AliasChoices("GEMINI_API_KEY"),
    )
    gemini_model: str = "gemini-3-flash-preview"
    gemini_embedding_model: str = "gemini-embedding-001"
    embedding_dimensions: int = 768

    auth_secret: str = Field(
        default="",
        validation_alias=AliasChoices("SECRET_KEY", "AUTH_SECRET"),
    )
    access_token_ttl_seconds: int = 86_400
    remember_me_ttl_seconds: int = 604_800
    max_login_attempts: int = 5
    login_lockout_seconds: int = 300
    default_user_role: str = "risk_analyst"

    # Centralized pagination, risk scoring, and ML governance bounds (no scattered hardcoding)
    default_page_limit: int = 100
    max_page_limit: int = 500
    audit_recent_limit: int = 30
    risk_min_scale: int = 1
    risk_max_scale: int = 5
    min_model_eval_rows: int = 5
    fairness_min_subgroup_size: int = 5

    frontend_url: str = Field(
        default="",
        validation_alias=AliasChoices("FRONTEND_URL"),
    )
    cors_origins: str = (
        "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000,http://127.0.0.1:3000,"
        "https://enterprise-risk-compliance-intellig.vercel.app"
    )

    model_config = SettingsConfigDict(
        env_file=str(BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def is_production(self) -> bool:
        return self.app_env.strip().lower() == "production"

    @property
    def is_vercel(self) -> bool:
        return bool(os.getenv("VERCEL"))

    @property
    def effective_max_upload_size_mb(self) -> int:
        # Vercel serverless functions cap HTTP request bodies at 4.5 MB.
        if self.is_vercel or self.is_production:
            return min(self.max_upload_size_mb, 4)
        return self.max_upload_size_mb

    @property
    def effective_auth_secret(self) -> str:
        if self.auth_secret.strip():
            return self.auth_secret.strip()
        if self.is_production:
            raise RuntimeError("SECRET_KEY must be set in production environments.")
        return _EPHEMERAL_DEV_SECRET

    @property
    def upload_path(self) -> Path:
        if self.is_vercel:
            return Path("/tmp/eris_uploads")
        path = Path(self.upload_dir)
        if not path.is_absolute():
            path = BACKEND_DIR / path
        return path

    @property
    def cors_origin_list(self) -> list[str]:
        origins = [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]
        if self.frontend_url.strip():
            for url in self.frontend_url.split(","):
                clean = url.strip().rstrip("/")
                if clean and clean not in origins:
                    origins.append(clean)
        return origins


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
