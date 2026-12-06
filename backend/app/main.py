from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.database import SessionLocal, init_db
from app.routes.auth import router as auth_router
from app.routes.documents import router as documents_router
from app.routes.health import router as health_router
from app.routes.rag import router as rag_router
from app.routes.reports import router as reports_router
from app.routes.risks import router as risks_router
from app.services.auth_service import seed_demo_user
from app.services.sample_policies import ensure_sample_policy_pdfs


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Initialize database schema and local dev sample assets on startup."""
    settings = get_settings()
    init_db()
    if not settings.is_vercel:
        ensure_sample_policy_pdfs(overwrite=True)
    db = SessionLocal()
    try:
        seed_demo_user(db)
    finally:
        db.close()
    yield


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    settings = get_settings()
    application = FastAPI(
        title=settings.app_name,
        description="GenAI-powered enterprise risk and compliance intelligence platform",
        version="1.1.0",
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_origin_regex=r"^https://enterprise-risk-compliance-intellig(?:-[a-z0-9-]+)?\.vercel\.app$",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    application.include_router(health_router)
    application.include_router(auth_router)
    application.include_router(documents_router)
    application.include_router(rag_router)
    application.include_router(risks_router)
    application.include_router(reports_router)
    return application


app = create_app()
