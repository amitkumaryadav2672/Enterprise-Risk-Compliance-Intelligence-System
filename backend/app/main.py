from contextlib import asynccontextmanager
import logging
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import get_settings
from app.database import SessionLocal, init_db
from app.routes.audit import router as audit_router
from app.routes.auth import router as auth_router
from app.routes.controls import router as controls_router
from app.routes.documents import router as documents_router
from app.routes.governance import router as governance_router
from app.routes.health import router as health_router
from app.routes.processes import router as processes_router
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

    # Register inner error middleware BEFORE CORSMiddleware so 500 responses keep CORS headers.
    @application.middleware("http")
    async def catch_unhandled_exceptions(request: Request, call_next):
        try:
            return await call_next(request)
        except Exception as exc:
            logging.getLogger(__name__).exception(
                "Unhandled error on %s %s", request.method, request.url.path
            )
            return JSONResponse(
                status_code=500,
                content={"detail": f"Internal server error ({type(exc).__name__})."},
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
    application.include_router(controls_router)
    application.include_router(processes_router)
    application.include_router(governance_router)
    application.include_router(reports_router)
    application.include_router(audit_router)
    return application


app = create_app()
