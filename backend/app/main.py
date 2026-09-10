"""FastAPI application entrypoint.

Ref: Master Plan WP01-T05. Health check must be green before anything else
is considered working; a raised exception anywhere must reach Sentry.
"""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger
from app.core.sentry import init_sentry

settings = get_settings()
configure_logging()
init_sentry()
logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("app_startup", extra={"environment": settings.ENVIRONMENT})
    yield
    logger.info("app_shutdown")


app = FastAPI(
    title=settings.PROJECT_NAME,
    docs_url="/docs" if settings.ENABLE_DOCS else None,
    redoc_url="/redoc" if settings.ENABLE_DOCS else None,
    openapi_url="/openapi.json" if settings.ENABLE_DOCS else None,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[str(o) for o in settings.CORS_ORIGINS] or ["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router, prefix=settings.API_V1_PREFIX)


@app.get("/health", tags=["health"])
def health() -> dict:
    """Liveness/readiness probe. Polled by the deploy pipeline (Master Plan
    §9) and the production uptime cron (Reconciled Spec, Logging &
    Observability)."""
    return {"status": "ok"}
