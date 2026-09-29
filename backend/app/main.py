"""FastAPI application entrypoint.

Ref: Master Plan WP01-T05. Health check must be green before anything else
is considered working; a raised exception anywhere must reach Sentry.
"""
from contextlib import asynccontextmanager

import sentry_sdk
from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.router import api_router
from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger
from app.core.redis import get_redis
from app.core.sentry import init_sentry
from app.db.session import get_db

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

# .rstrip("/") undoes AnyHttpUrl's normalization, which appends a
# trailing slash to any bare origin (e.g. "http://localhost:3000" becomes
# "http://localhost:3000/"). Browsers never send a trailing slash in the
# Origin header, so without this every request from a configured origin
# was rejected as "Disallowed CORS origin" — CORS was effectively broken
# for any deployment that set CORS_ORIGINS per the .env.example format,
# only appearing to work when the setting was left unset and the
# hardcoded fallback below was used instead. Also read by the exception
# handler below, so it's named at module scope rather than inlined into
# the middleware call.
ALLOWED_ORIGINS = [str(o).rstrip("/") for o in settings.CORS_ORIGINS] or ["http://localhost:3000"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    """Baseline response hardening for every API response: no MIME sniffing,
    no framing (the API never needs to be embedded), a minimal Referer, and
    HSTS in production only (sending it over plain-HTTP local dev would pin
    browsers to HTTPS for localhost)."""
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    if settings.ENVIRONMENT == "production":
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    return response


@app.exception_handler(RedisError)
async def redis_unavailable_handler(request: Request, exc: RedisError) -> JSONResponse:
    """A pentest pass found a Redis outage surfaced as a raw 500 on every
    login, OTP request and signed-in page: rate limits and the revoked-token
    check both depend on it. Those checks correctly fail *closed* (allowing a
    request through with no revocation check or brute-force limit would be
    worse), but the honest answer is a clean, retryable 503, not an
    "Internal server error" that pages like a code bug. Registered for
    `RedisError` (not the base `Exception`), so it runs inside CORSMiddleware
    and the browser can actually read the response."""
    logger.error("redis_unavailable", extra={"path": request.url.path, "error": str(exc)})
    return JSONResponse(
        status_code=503,
        content={"detail": "Service temporarily unavailable. Please try again shortly."},
        headers={"Retry-After": "5"},
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """A real bug, found by testing catalog image upload against a live
    backend: an unhandled exception (e.g. the Cloudinary SDK raising on
    a network/auth failure, as it does with no real credentials
    configured in this environment) reached the browser as a 500 with no
    Access-Control-Allow-Origin header — the browser reported a
    confusing "blocked by CORS policy" error instead of the real 500,
    and the frontend's error handling (which reads
    `err.response.data.detail`) never even got a response object to
    read, since a CORS-blocked response looks like a network error to
    axios.

    Registering this handler for the base `Exception` class does turn
    the crash into a clean JSON response — but Starlette's own
    `build_middleware_stack()` special-cases a handler registered for
    `Exception` (or status 500): it's pulled out and used as
    `ServerErrorMiddleware`'s handler specifically, rather than being
    added to `ExceptionMiddleware`'s table like every other handler.
    `ServerErrorMiddleware` sits *outside* `CORSMiddleware` (deliberately
    — it exists to catch failures even when other middleware is broken),
    so its response never passes back through `CORSMiddleware`'s
    response wrapper and still gets no CORS header, even from inside a
    registered handler. There is no middleware-ordering fix for that;
    the header is added by hand below instead."""
    logger.exception("unhandled_exception", extra={"path": request.url.path})
    sentry_sdk.capture_exception(exc)  # no-op if SENTRY_DSN is unset
    response = JSONResponse(status_code=500, content={"detail": "Internal server error"})
    origin = request.headers.get("origin")
    if origin in ALLOWED_ORIGINS:
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Access-Control-Allow-Credentials"] = "true"
        response.headers["Vary"] = "Origin"
    return response


app.include_router(api_router, prefix=settings.API_V1_PREFIX)


@app.get("/health", tags=["health"])
def health() -> dict:
    """Process liveness only. Deployment/traffic checks must use /ready."""
    return {"status": "ok"}


@app.get("/ready", tags=["health"])
def ready(db: Session = Depends(get_db)) -> JSONResponse:
    """Check mandatory dependencies without disclosing connection details."""
    try:
        db.execute(text("SELECT 1"))
        get_redis().ping()
    except (SQLAlchemyError, RedisError):
        return JSONResponse(status_code=503, content={"status": "unavailable"}, headers={"Cache-Control": "no-store"})
    return JSONResponse(content={"status": "ok"}, headers={"Cache-Control": "no-store"})
