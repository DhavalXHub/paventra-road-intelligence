"""Main FastAPI application."""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pathlib import Path
from starlette.middleware.gzip import GZipMiddleware

from app.core.config import INSECURE_SECRET_KEYS, settings
from app.db.database import init_db
from app.services.storage import StorageUnavailableError
from app.spa import mount_frontend
from app.api.v1.auth import router as auth_router
from app.api.v1.reports import router as reports_router
from app.api.v1.inspections import router as inspections_router
from app.api.v1.bda import router as bda_router
from app.api.v1.hotspots import router as hotspots_router
from app.api.v1.copilot import router as copilot_router
from app.api.v1.media import router as media_router
from app.api.v1.admin import router as admin_router
from app.api.v1.misc import (
    teams_router, notifications_router, analytics_router, audit_router, privacy_router
)

logging.basicConfig(level=logging.INFO if not settings.DEBUG else logging.DEBUG)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup: initialise DB. Shutdown: nothing needed for SQLite."""
    logger.info("Starting Paventra API...")
    # Defence in depth: Settings() already refuses a weak key outside local environments.
    if settings.ENVIRONMENT.lower() == "production" and settings.SECRET_KEY in INSECURE_SECRET_KEYS:
        raise RuntimeError(
            "Refusing to start: ENVIRONMENT=production requires a unique SECRET_KEY. "
            "Set a long random value in the host's secret store or backend/.env."
        )
    # Ensure upload directories exist
    for subdir in ("reports", "completions", "inspections"):
        Path(settings.UPLOAD_DIR, subdir).mkdir(parents=True, exist_ok=True)
    # Create tables (idempotent; Alembic is preferred for production)
    await init_db()
    logger.info("Database ready")
    # Background video jobs do not survive a restart: do not leave them 'processing' forever.
    from app.db.database import AsyncSessionLocal
    from app.services.vision.video_inspection import recover_interrupted_inspection_jobs
    await recover_interrupted_inspection_jobs(AsyncSessionLocal)
    # Pre-warm CV model if enabled
    model_ready = False
    if settings.MODEL_ENABLED:
        from app.services.vision.inference import detector
        model_ready = detector.is_available()
        if not model_ready:
            logger.warning("MODEL_ENABLED=true but weights could not be loaded. Inference will report unavailable.")
    # Pre-warm fuzzy engine
    from app.services.prioritization.fuzzy_engine import _engine
    _engine.initialize()
    logger.info("Paventra API ready (model_available=%s)", model_ready)
    yield
    logger.info("Shutting down Paventra API")


_docs_enabled = settings.effective_api_docs_enabled
app = FastAPI(
    title="Paventra API",
    version=settings.APP_VERSION,
    description="AI-Powered Road Damage Intelligence and Repair Management",
    lifespan=lifespan,
    docs_url="/api/docs" if _docs_enabled else None,
    redoc_url="/api/redoc" if _docs_enabled else None,
    openapi_url="/openapi.json" if _docs_enabled else None,
)

# Content-Security-Policy tailored for the React SPA, Leaflet + OpenStreetMap tiles, and Nominatim geocoding.
def build_csp(google_enabled: bool) -> str:
    """The Content-Security-Policy header. Google's sign-in button is drawn by Google Identity Services, which needs
    its script, an iframe for the button, its own stylesheet and API calls, so those are allowed only when Google
    sign-in is switched on (https://developers.google.com/identity/gsi/web/guides/get-google-api-clientid)."""
    g = google_enabled
    return "; ".join([
        "default-src 'self'",
        "base-uri 'self'",
        "object-src 'none'",
        "frame-ancestors 'none'",
        "img-src 'self' data: blob: https://*.tile.openstreetmap.org https://*.supabase.co",
        "style-src 'self' 'unsafe-inline'" + (" https://accounts.google.com/gsi/style" if g else ""),
        "script-src 'self'" + (" https://accounts.google.com/gsi/client" if g else ""),
        "connect-src 'self' https://nominatim.openstreetmap.org https://*.supabase.co"
        + (" https://accounts.google.com/gsi/ https://oauth2.googleapis.com" if g else ""),
        ("frame-src https://accounts.google.com/gsi/" if g else "frame-src 'none'"),
        "font-src 'self' data:",
        "form-action 'self'",
    ])


_GOOGLE_ON = bool(settings.GOOGLE_OAUTH_ENABLED and settings.GOOGLE_CLIENT_ID)
_CSP_HEADER = build_csp(_GOOGLE_ON)


def opener_policy(google_enabled: bool) -> str:
    """Cross-Origin-Opener-Policy. "same-origin" severs every popup from its opener, and Google's sign-in popup
    (accounts.google.com/gsi/transform) then cannot hand the result back and stays blank. Google's documented
    value for pop-up sign-in is "same-origin-allow-popups": the page stays isolated from cross-origin openers
    and only its own popups keep a link back. Strict "same-origin" is kept whenever Google sign-in is off."""
    return "same-origin-allow-popups" if google_enabled else "same-origin"


@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(self), geolocation=(self), microphone=()")
    response.headers.setdefault("Cross-Origin-Opener-Policy", opener_policy(_GOOGLE_ON))
    if not request.url.path.startswith(("/api/docs", "/api/redoc")):
        response.headers.setdefault("Content-Security-Policy", _CSP_HEADER)
    proto = request.headers.get("X-Forwarded-Proto", request.url.scheme).lower()
    if not settings.is_local_environment and proto == "https":
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    return response


app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Accept"],
)


class _TextOnlyGZip:
    """Compress JSON, HTML, JS and CSS. Photos and videos are already compressed, so they are left alone."""

    def __init__(self, app):
        self._app = app
        self._gzip = GZipMiddleware(app, minimum_size=1024)

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and not scope["path"].startswith(("/api/v1/media", "/uploads", "/api/v1/notifications/stream")):
            await self._gzip(scope, receive, send)
        else:
            await self._app(scope, receive, send)


app.add_middleware(_TextOnlyGZip)

# API routes
PREFIX = "/api/v1"
app.include_router(auth_router, prefix=PREFIX)
app.include_router(reports_router, prefix=PREFIX)
app.include_router(inspections_router, prefix=PREFIX)
app.include_router(bda_router, prefix=PREFIX)
app.include_router(hotspots_router, prefix=PREFIX)
app.include_router(copilot_router, prefix=PREFIX)
app.include_router(media_router, prefix=PREFIX)
app.include_router(admin_router, prefix=PREFIX)
app.include_router(teams_router, prefix=PREFIX)
app.include_router(notifications_router, prefix=PREFIX)
app.include_router(analytics_router, prefix=PREFIX)
app.include_router(audit_router, prefix=PREFIX)
app.include_router(privacy_router, prefix=PREFIX)


@app.exception_handler(StorageUnavailableError)
async def storage_unavailable_handler(request: Request, exc: StorageUnavailableError):
    return JSONResponse(status_code=503, content={"detail": "File storage is temporarily unavailable. Please try again."})


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    if settings.DEBUG:
        return JSONResponse(status_code=500, content={"detail": str(exc)})
    return JSONResponse(status_code=500, content={"detail": "An unexpected error occurred"})


if _docs_enabled:
    @app.get("/docs", include_in_schema=False)
    async def docs_redirect():
        return RedirectResponse(url="/api/docs")


@app.get("/health", include_in_schema=False)
@app.get("/api/health")
async def health():
    return {"status": "ok", "version": settings.APP_VERSION, "environment": settings.ENVIRONMENT}


@app.get("/api/ready")
async def ready():
    from app.db.database import engine
    from sqlalchemy import text
    from fastapi import HTTPException
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        model_available = False
        if settings.MODEL_ENABLED:
            from app.services.vision.inference import detector
            model_available = detector.is_available()
        from app.db.database import schema_status
        schema = await schema_status()
        # A deployed API must run against a migrated schema; local runs create tables themselves.
        if not settings.is_local_environment and not schema["up_to_date"]:
            logger.error("Schema is not at head: %s", schema)
            raise HTTPException(status_code=503, detail="Database schema is not migrated")
        return {
            "status": "ready",
            "database": "connected",
            "schema": schema,
            "model_enabled": settings.MODEL_ENABLED,
            "model_available": model_available,
        }
    except HTTPException:
        raise
    except Exception:
        logger.exception("Readiness check failed")
        raise HTTPException(status_code=503, detail="Database not ready")


# Serve uploaded files directly only when explicitly enabled (local/dev default).
# In deployed environments photos are served through signed/authenticated /api/v1/media/... links.
uploads_path = Path(settings.UPLOAD_DIR)
uploads_path.mkdir(parents=True, exist_ok=True)
if settings.effective_public_uploads_enabled:
    app.mount("/uploads", StaticFiles(directory=str(uploads_path)), name="uploads")


# Must stay the last route registered: it is the catch-all that returns the React app for client-side routes.
mount_frontend(app, settings.FRONTEND_DIST_DIR)
