"""Production configuration: database URLs, deployment-time validation, cloud storage and readiness."""
import httpx
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import Settings, normalize_database_url, settings
from app.services.storage import StorageUnavailableError
from app.services.storage.storage_service import StorageService

GOOD = dict(
    ENVIRONMENT="production",
    SECRET_KEY="x" * 48,
    CORS_ORIGINS="https://app.example.com",
    DATABASE_URL="postgresql+asyncpg://u:p@db.example.com:5432/paventra",
    STORAGE_BACKEND="local",
)


def make(**over):
    return Settings(_env_file=None, **{**GOOD, **over})


# ── database URL normalisation ───────────────────────────────────────────────

@pytest.mark.parametrize("given, expected", [
    ("postgres://u:p@h:5432/db", "postgresql+asyncpg://u:p@h:5432/db"),
    ("postgresql://u:p@h/db", "postgresql+asyncpg://u:p@h/db"),
    ("postgresql://u:p@h/db?sslmode=require", "postgresql+asyncpg://u:p@h/db?ssl=require"),
    ("postgresql://u:p@h/db?sslmode=require&channel_binding=require", "postgresql+asyncpg://u:p@h/db?ssl=require"),
    ("postgresql+asyncpg://u:p@h/db?ssl=require", "postgresql+asyncpg://u:p@h/db?ssl=require"),
    ("sqlite+aiosqlite:///./x.db", "sqlite+aiosqlite:///./x.db"),
])
def test_database_urls_are_made_usable_with_asyncpg(given, expected):
    assert normalize_database_url(given) == expected


def test_settings_apply_the_normalisation():
    assert make(DATABASE_URL="postgres://u:p@h/db?sslmode=require").DATABASE_URL == "postgresql+asyncpg://u:p@h/db?ssl=require"


# ── fail closed outside local environments ───────────────────────────────────

def test_a_good_production_configuration_is_accepted():
    s = make()
    assert not s.is_local_environment and s.CORS_ORIGINS == ["https://app.example.com"]


@pytest.mark.parametrize("origins", ["*", "http://localhost:5173,http://127.0.0.1:5173", ""])
def test_production_refuses_wildcard_or_local_only_cors(origins):
    with pytest.raises(ValueError, match="CORS_ORIGINS"):
        make(CORS_ORIGINS=origins)


@pytest.mark.parametrize("raw, expected", [
    ("https://app.example.com", ["https://app.example.com"]),
    ("https://a.example.com, https://b.example.com", ["https://a.example.com", "https://b.example.com"]),
    ('["https://a.example.com","https://b.example.com"]', ["https://a.example.com", "https://b.example.com"]),
])
def test_cors_origins_from_the_environment_accept_a_plain_or_json_list(monkeypatch, raw, expected):
    """The way a host's environment form supplies it (not as a constructor argument)."""
    monkeypatch.setenv("CORS_ORIGINS", raw)
    kw = {k: v for k, v in GOOD.items() if k != "CORS_ORIGINS"}
    assert Settings(_env_file=None, **kw).CORS_ORIGINS == expected


def test_local_environments_keep_their_defaults():
    s = Settings(_env_file=None, ENVIRONMENT="development")
    assert s.is_local_environment and "http://localhost:5173" in s.CORS_ORIGINS


def test_unknown_storage_backend_is_refused():
    with pytest.raises(ValueError, match="STORAGE_BACKEND"):
        make(STORAGE_BACKEND="s3")


def test_supabase_storage_needs_credentials_in_every_environment():
    with pytest.raises(ValueError, match="SUPABASE_URL"):
        make(STORAGE_BACKEND="supabase")
    with pytest.raises(ValueError, match="SUPABASE_URL"):
        Settings(_env_file=None, ENVIRONMENT="development", STORAGE_BACKEND="supabase")
    s = make(STORAGE_BACKEND="supabase", SUPABASE_URL="https://p.supabase.co", SUPABASE_KEY="k" * 40)
    assert s.STORAGE_BACKEND == "supabase"


# ── cloud storage (against a stub of the Supabase Storage HTTP API) ──────────

def _service(monkeypatch, handler, backend="supabase"):
    import sys

    mod = sys.modules["app.services.storage.storage_service"]   # the package re-exports an object of the same name
    real = httpx.AsyncClient
    monkeypatch.setattr(mod.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    svc = StorageService()
    svc.backend, svc.supabase_url, svc.supabase_key, svc.bucket_name = backend, "https://p.supabase.co", "svc-key", "b"
    return svc


async def test_cloud_upload_returns_the_public_url_and_sends_the_key(tmp_path, monkeypatch):
    seen = {}

    def handler(request: httpx.Request):
        seen["url"], seen["auth"], seen["body"] = str(request.url), request.headers["authorization"], request.content
        return httpx.Response(200, json={"Key": "ok"})

    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    svc = _service(monkeypatch, handler)
    url, name = await svc.save_file(b"img", "a.jpg", folder="reports")
    assert url == "https://p.supabase.co/storage/v1/object/public/b/reports/a.jpg" and name == "a.jpg"
    assert seen["url"] == "https://p.supabase.co/storage/v1/object/b/reports/a.jpg"
    assert seen["auth"] == "Bearer svc-key" and seen["body"] == b"img"
    assert svc.get_public_url("a.jpg", "reports") == url


@pytest.mark.parametrize("handler", [
    lambda request: httpx.Response(500, text="boom"),
    lambda request: httpx.Response(403, text="bucket policy"),
    lambda request: (_ for _ in ()).throw(httpx.ConnectError("down")),
])
async def test_a_failed_cloud_upload_fails_the_request_instead_of_pretending(tmp_path, monkeypatch, handler):
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    svc = _service(monkeypatch, handler)
    with pytest.raises(StorageUnavailableError):
        await svc.save_file(b"img", "a.jpg", folder="reports")


async def test_local_backend_never_calls_the_network(tmp_path, monkeypatch):
    def handler(request):
        raise AssertionError("local storage must not call out")

    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    svc = _service(monkeypatch, handler, backend="local")      # credentials present, but not selected
    assert not svc.is_cloud_enabled()
    path, name = await svc.save_file(b"img", "a.jpg", folder="reports")
    assert (tmp_path / "reports" / "a.jpg").read_bytes() == b"img" and path.endswith("a.jpg")
    assert svc.get_public_url("a.jpg") == "/uploads/reports/a.jpg"


async def test_the_api_turns_a_storage_failure_into_a_503():
    from app.main import app

    @app.get("/__storage_failure_probe", include_in_schema=False)
    async def probe():
        raise StorageUnavailableError("down")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        r = await c.get("/__storage_failure_probe")
    assert r.status_code == 503 and "storage" in r.json()["detail"].lower()


# ── schema ownership and readiness ───────────────────────────────────────────

def test_alembic_head_is_the_newest_revision():
    from app.db.database import alembic_head

    assert alembic_head() == "0004_add_knowledge_base"


async def test_deployed_environments_do_not_create_tables_themselves(tmp_path, monkeypatch):
    from app.db import database

    engine = create_async_engine(f"sqlite+aiosqlite:///{(tmp_path / 'empty.db').as_posix()}")
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    await database.init_db()
    async with engine.connect() as conn:
        tables = (await conn.execute(text("SELECT name FROM sqlite_master WHERE type='table'"))).fetchall()
    await engine.dispose()
    assert tables == []          # Alembic owns the schema when deployed


async def test_readiness_requires_a_migrated_schema_when_deployed(monkeypatch):
    from app.main import app

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        local = await c.get("/api/ready")                       # test environment: tables come from create_all
        assert local.status_code == 200 and "schema" in local.json()

        monkeypatch.setattr(settings, "ENVIRONMENT", "production")
        # The recorded revision (none on SQLite, or whatever an earlier migration test left on PostgreSQL) must not
        # match the code's head: pin the head to a revision no database has, so the result never depends on test order.
        monkeypatch.setattr("app.db.database.alembic_head", lambda: "0000_not_a_real_revision")
        deployed = await c.get("/api/ready")
        assert deployed.status_code == 503 and "not migrated" in deployed.json()["detail"]
