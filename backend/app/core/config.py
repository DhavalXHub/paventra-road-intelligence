"""Application configuration loaded from environment variables."""
import logging
import secrets
from pathlib import Path
from typing import Annotated, Optional, Any
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from pydantic import field_validator, model_validator

_log = logging.getLogger(__name__)

# Placeholder values that have been published in this repository. They are never
# acceptable as a signing key, in any environment.
INSECURE_SECRET_KEYS = frozenset({
    "change-me-in-production-use-a-long-random-string",
    "change-me-to-a-long-random-secret-key-before-production",
})
MIN_SECRET_KEY_LENGTH = 32
# Only these environments may run without a configured key (an ephemeral random key is
# generated per process). Anything else - staging, production, or a typo - must configure one.
LOCAL_ENVIRONMENTS = frozenset({"development", "dev", "local", "test", "testing"})


def normalize_database_url(url: str) -> str:
    """Make the connection strings that hosts hand out usable with the async drivers.

    Render, Supabase, Neon and Heroku give ``postgres://`` or ``postgresql://``; the app needs the asyncpg
    driver name. asyncpg also does not understand libpq's ``sslmode`` (it takes ``ssl``)."""
    from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

    url = (url or "").strip()
    for plain in ("postgres://", "postgresql://"):
        if url.startswith(plain):
            url = "postgresql+asyncpg://" + url[len(plain):]
            break
    if url.startswith("postgresql+asyncpg://"):
        parts = urlsplit(url)
        query = []
        for key, value in parse_qsl(parts.query, keep_blank_values=True):
            if key == "sslmode":
                key = "ssl"
            if key == "channel_binding":  # libpq-only option some providers append
                continue
            query.append((key, value))
        url = urlunsplit(parts._replace(query=urlencode(query)))
    return url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(
            str(Path(__file__).resolve().parent.parent.parent / ".env"),
            ".env",
        ),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    APP_NAME: str = "Paventra"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = False
    # No usable default: set a unique random value of >= 32 characters. In a local
    # environment an unset/placeholder key is replaced by an ephemeral random key.
    SECRET_KEY: str = ""
    ENVIRONMENT: str = "development"

    # Database
    DATABASE_URL: str = "sqlite+aiosqlite:///./paventra.db"

    # Auth
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 8  # 8 hours
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    # Google OAuth
    GOOGLE_OAUTH_ENABLED: bool = False
    GOOGLE_CLIENT_ID: Optional[str] = None
    GOOGLE_CLIENT_SECRET: Optional[str] = None
    GOOGLE_REDIRECT_URI: Optional[str] = None

    # File storage
    UPLOAD_DIR: str = "uploads"
    # Folder holding the built React app (npm run build). When set, the API serves it from the same origin, so one
    # container is the whole application. Empty (the default) leaves development and the split deployment unchanged.
    FRONTEND_DIST_DIR: str = ""
    MAX_UPLOAD_SIZE_MB: int = 10
    MAX_IMAGE_PIXELS: int = 25_000_000
    ALLOWED_IMAGE_TYPES: list[str] = ["image/jpeg", "image/png", "image/webp"]
    ALLOWED_VIDEO_TYPES: list[str] = ["video/mp4", "video/quicktime", "video/avi", "video/x-msvideo"]
    # Photo & docs privacy: None means automatic (open in local/test, private/disabled in production).
    PUBLIC_UPLOADS_ENABLED: Optional[bool] = None
    ENABLE_API_DOCS: Optional[bool] = None
    MEDIA_URL_TTL_SECONDS: int = 3600
    # Privacy & retention policy configuration (recommended default pending explicit owner approval).
    DATA_RETENTION_DAYS: int = 365
    RETENTION_POLICY_APPROVED: bool = False
    PRIVACY_CONTACT: str = ""
    DEMO_HOSTED_NOTICE: str = ""

    # CV Model — defaults keep inference off unless explicitly configured
    MODEL_ENABLED: bool = False
    MODEL_WEIGHTS_PATH: str = ""
    MODEL_CONFIDENCE_THRESHOLD: float = 0.20
    MODEL_DEVICE: str = "cpu"
    MAX_VIDEO_UPLOAD_SIZE_MB: int = 100

    # CORS
    # NoDecode: an environment value such as https://a.com,https://b.com is not JSON; the validator below
    # accepts a comma-separated list or a JSON list.
    CORS_ORIGINS: Annotated[list[str], NoDecode] = [
        "http://localhost:5173",
        "http://localhost:3000",
        "http://127.0.0.1:5173",
        "http://localhost:5174",
        "http://127.0.0.1:5174",
    ]

    # Supabase Object Storage (for persistent cloud file uploads)
    SUPABASE_URL: Optional[str] = None
    SUPABASE_KEY: Optional[str] = None
    SUPABASE_BUCKET_NAME: str = "paventra-uploads"
    STORAGE_BACKEND: str = "local"  # "local" or "supabase"

    # Rate limiting & Proxy configuration
    # Master switch for every limit below (0 on an individual limit also disables that one).
    RATE_LIMIT_ENABLED: bool = True
    RATE_LIMIT_REPORTS_PER_HOUR: int = 10          # report submissions, per IP and per account/e-mail
    RATE_LIMIT_LOGIN_FAILURES: int = 5             # failed sign-ins per (IP, e-mail) per window
    RATE_LIMIT_LOGIN_IP_FAILURES: int = 30         # failed sign-ins per IP per window
    RATE_LIMIT_LOGIN_WINDOW_SECONDS: int = 900
    RATE_LIMIT_REGISTER_PER_HOUR: int = 5          # registrations per IP
    RATE_LIMIT_GOOGLE_PER_10MIN: int = 20          # Google sign-in attempts per IP (each makes an outbound call)
    RATE_LIMIT_TRACK_PER_MINUTE: int = 60          # public tracking lookups per IP
    RATE_LIMIT_EVIDENCE_PER_HOUR: int = 10         # public evidence uploads per IP and per report
    RATE_LIMIT_CLAIM_PER_HOUR: int = 10            # guest-report claims per IP and per user
    RATE_LIMIT_SIMULATE_PER_MINUTE: int = 30       # public fuzzy-simulator calls per IP
    # Only honoured with BEHIND_TRUSTED_PROXY=true: how many trusted proxies sit in front of the
    # app. The client IP is the X-Forwarded-For entry this many positions from the right.
    BEHIND_TRUSTED_PROXY: bool = False
    TRUSTED_PROXY_HOPS: int = 1
    REDIS_URL: Optional[str] = None                # reserved: no Redis-backed limiter exists yet

    # Hotspot analysis (coordinator map layer). OFF by default; off means the endpoint reports enabled=false.
    HOTSPOT_ANALYSIS_ENABLED: bool = False
    HOTSPOT_EPS_METERS: float = 150.0      # reports closer than this (great-circle metres) can belong to one hotspot
    HOTSPOT_MIN_REPORTS: int = 3
    HOTSPOT_MAX_POINTS: int = 20000        # most recent reports considered, so one request stays cheap
    # AI Copilot (coordinator-facing, retrieval-augmented). OFF by default: with it off the endpoints answer
    # 404 and the site behaves exactly as before. The LLM never decides priority or severity; the YOLO and
    # fuzzy outputs stay authoritative.
    AI_COPILOT_ENABLED: bool = False
    COPILOT_EMBEDDING_MODEL: str = "sentence-transformers/all-MiniLM-L6-v2"   # runs locally, no API cost
    COPILOT_TOP_K: int = 5
    COPILOT_HYBRID_SEARCH: bool = True     # fuse dense similarity with BM25 keyword ranking (see copilot_eval)
    COPILOT_MIN_SCORE: float = 0.30        # cosine similarity below which a passage counts as not relevant
    COPILOT_CHUNK_CHARS: int = 900
    COPILOT_CHUNK_OVERLAP: int = 150
    COPILOT_MAX_UPLOAD_MB: int = 15
    COPILOT_MAX_PDF_PAGES: int = 600
    COPILOT_ASK_PER_MINUTE: int = 20       # per user and per IP
    COPILOT_CORPUS_DIR: str = "../knowledge/corpus"
    # Generation. "none" = retrieval only (cited passages, no generated text). "openai_compatible" works with
    # Groq, Ollama, OpenAI, Gemini (OpenAI endpoint) and similar. The key comes only from the environment.
    LLM_PROVIDER: str = "none"
    LLM_BASE_URL: str = "https://api.groq.com/openai/v1"
    LLM_MODEL: str = "llama-3.3-70b-versatile"
    LLM_API_KEY: Optional[str] = None
    LLM_TIMEOUT_SECONDS: float = 30.0
    LLM_MAX_TOKENS: int = 600

    # Analytics
    ANALYTICS_EXPORT_DIR: str = "analytics_exports"
    BDA_OUTPUT_DIR: str = "../bda/outputs/api"

    @model_validator(mode="after")
    def _normalise_database_url(self) -> "Settings":
        self.DATABASE_URL = normalize_database_url(self.DATABASE_URL)
        return self

    @model_validator(mode="after")
    def _anchor_relative_paths(self) -> "Settings":
        """Resolve relative local paths against backend/ once, so that the process working directory can
        never make two parts of the app disagree (uploads were written to a CWD-relative folder but read
        back from a backend-anchored one, and a relative SQLite file silently became a second database)."""
        backend_root = Path(__file__).resolve().parent.parent.parent
        upload = Path(self.UPLOAD_DIR)
        self.UPLOAD_DIR = str(upload if upload.is_absolute() else (backend_root / upload).resolve())
        prefix = "sqlite+aiosqlite:///"
        if self.DATABASE_URL.startswith(prefix):
            target = self.DATABASE_URL[len(prefix):]
            if target and not target.startswith(":memory:") and not Path(target).is_absolute() and not target.startswith("/"):
                self.DATABASE_URL = prefix + (backend_root / target).resolve().as_posix()
        return self

    @model_validator(mode="after")
    def _ensure_strong_secret_key(self) -> "Settings":
        """Fail closed on a missing/placeholder/short signing key outside local environments."""
        key = (self.SECRET_KEY or "").strip()
        weak = (not key) or key in INSECURE_SECRET_KEYS or len(key) < MIN_SECRET_KEY_LENGTH
        if not weak:
            self.SECRET_KEY = key
            return self
        environment = (self.ENVIRONMENT or "").strip().lower()
        if environment in LOCAL_ENVIRONMENTS:
            self.SECRET_KEY = secrets.token_urlsafe(64)
            _log.warning(
                "SECRET_KEY is not set (or is a published placeholder): using an ephemeral random key. "
                "Sessions will not survive a restart. Set SECRET_KEY in backend/.env to persist them."
            )
            return self
        raise ValueError(
            f"SECRET_KEY must be set to a unique random value of at least {MIN_SECRET_KEY_LENGTH} "
            f"characters when ENVIRONMENT is '{self.ENVIRONMENT}'. "
            "Generate one with: python -c \"import secrets; print(secrets.token_urlsafe(64))\""
        )

    @model_validator(mode="after")
    def _validate_deployment_settings(self) -> "Settings":
        """Refuse settings that would run silently wrong in a deployed (non-local) environment."""
        backend = (self.STORAGE_BACKEND or "").strip().lower()
        if backend not in ("local", "supabase"):
            raise ValueError("STORAGE_BACKEND must be 'local' or 'supabase'")
        self.STORAGE_BACKEND = backend
        if backend == "supabase" and not (self.SUPABASE_URL and self.SUPABASE_KEY):
            raise ValueError("STORAGE_BACKEND=supabase requires SUPABASE_URL and SUPABASE_KEY")
        if self.is_local_environment:
            return self
        origins = [o.strip() for o in self.CORS_ORIGINS]
        if "*" in origins:
            raise ValueError("CORS_ORIGINS must list the real frontend origin(s); '*' is refused outside local environments")
        if not any(o and "localhost" not in o and "127.0.0.1" not in o for o in origins):
            raise ValueError(
                f"CORS_ORIGINS must contain your real frontend origin (for example https://app.example.com) "
                f"when ENVIRONMENT is '{self.ENVIRONMENT}'; it only lists local addresses"
            )
        if self.DATABASE_URL.startswith("sqlite"):
            _log.warning("ENVIRONMENT=%s uses SQLite. A container's disk is ephemeral: set DATABASE_URL to PostgreSQL.", self.ENVIRONMENT)
        if backend == "local":
            _log.warning("ENVIRONMENT=%s stores uploads on local disk. Mount a persistent volume at UPLOAD_DIR, "
                         "or set STORAGE_BACKEND=supabase.", self.ENVIRONMENT)
        return self

    @property
    def is_local_environment(self) -> bool:
        return (self.ENVIRONMENT or "").strip().lower() in LOCAL_ENVIRONMENTS

    @property
    def effective_public_uploads_enabled(self) -> bool:
        if self.PUBLIC_UPLOADS_ENABLED is not None:
            return bool(self.PUBLIC_UPLOADS_ENABLED)
        return self.is_local_environment

    @property
    def effective_api_docs_enabled(self) -> bool:
        if self.ENABLE_API_DOCS is not None:
            return bool(self.ENABLE_API_DOCS)
        return self.is_local_environment

    @field_validator("MEDIA_URL_TTL_SECONDS")
    @classmethod
    def validate_media_ttl(cls, v: int) -> int:
        if v < 60 or v > 86400:
            raise ValueError("MEDIA_URL_TTL_SECONDS must be between 60 and 86400")
        return v

    @field_validator("DATA_RETENTION_DAYS")
    @classmethod
    def validate_retention_days(cls, v: int) -> int:
        if v < 7 or v > 3650:
            raise ValueError("DATA_RETENTION_DAYS must be between 7 and 3650")
        return v

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def assemble_cors_origins(cls, v: Any) -> list[str]:
        import json
        if isinstance(v, str):
            v = v.strip()
            if v.startswith("[") and v.endswith("]"):
                try:
                    return json.loads(v)
                except Exception:
                    pass
            return [origin.strip() for origin in v.split(",") if origin.strip()]
        elif isinstance(v, (list, tuple)):
            return list(v)
        return v

    @field_validator("MAX_UPLOAD_SIZE_MB")
    @classmethod
    def validate_upload_size(cls, v: int) -> int:
        if v < 1 or v > 100:
            raise ValueError("MAX_UPLOAD_SIZE_MB must be between 1 and 100")
        return v

    @property
    def upload_path(self) -> Path:
        base = Path(self.UPLOAD_DIR)
        if not base.is_absolute():
            backend_root = Path(__file__).resolve().parent.parent.parent
            return (backend_root / base).resolve()
        return base.resolve()

    @property
    def max_upload_bytes(self) -> int:
        return self.MAX_UPLOAD_SIZE_MB * 1024 * 1024

    @property
    def max_video_upload_bytes(self) -> int:
        return self.MAX_VIDEO_UPLOAD_SIZE_MB * 1024 * 1024

    @property
    def bda_output_path(self) -> Path:
        base = Path(self.BDA_OUTPUT_DIR)
        if not base.is_absolute():
            backend_root = Path(__file__).resolve().parent.parent.parent
            return (backend_root / base).resolve()
        return base.resolve()


settings = Settings()
