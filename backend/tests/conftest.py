"""
conftest.py — Isolates the test environment from the real development database.

This file MUST be the first module-level code executed by pytest before any
app module is imported. pytest guarantees conftest.py in the tests/ directory
is loaded before collecting test files in the same directory.

However, because test_api.py imports `from app.main import app` at module level,
and `settings = Settings()` is a module-level singleton in config.py, we must
set the DATABASE_URL env var before pytest begins collecting.

We do this by using a pytest plugin hook (pytest_configure) which runs before
any test module is imported.
"""
import os
import pathlib

TEST_DB_PATH = pathlib.Path(__file__).parent / "test_paventra.db"


def pytest_configure(config):
    """Called by pytest before any test collection. Override DATABASE_URL here."""
    # PAVENTRA_TEST_DATABASE_URL (a disposable PostgreSQL database) runs the whole suite on PostgreSQL;
    # the default stays the throw-away SQLite file.
    os.environ["DATABASE_URL"] = os.environ.get("PAVENTRA_TEST_DATABASE_URL") or f"sqlite+aiosqlite:///{TEST_DB_PATH}"
    # YOLO is off by default (speed, and the public image has no YOLO). PAVENTRA_TEST_REAL_CV=1 turns it on so the
    # real-inference tests (tests/test_real_cv_workflow.py) run the actual weights instead of skipping.
    os.environ["MODEL_ENABLED"] = "true" if os.environ.get("PAVENTRA_TEST_REAL_CV") == "1" else "false"
    os.environ["ENVIRONMENT"] = "test"
    os.environ["FRONTEND_DIST_DIR"] = ""   # Keep SPA catch-all disabled during API tests


import pytest_asyncio  # noqa: E402


@pytest_asyncio.fixture(autouse=True)
async def _schema_ready_and_clean_limiter():
    """Make sure the schema exists and rate-limit counters never leak between tests."""
    from app.core.rate_limiter import _memory_limiter
    from app.db.database import engine, init_db

    # Every test runs in its own event loop; pooled PostgreSQL connections belong to the previous one.
    # Drop them without closing (closing would talk to a dead loop). A no-op for SQLite.
    await engine.dispose(close=False)
    await init_db()
    _memory_limiter.clear()
    yield
    _memory_limiter.clear()
