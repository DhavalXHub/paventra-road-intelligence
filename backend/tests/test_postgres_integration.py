"""Migrations and the application against a real PostgreSQL.

Skipped unless PAVENTRA_TEST_POSTGRES_URL points at an EMPTY, disposable database, for example
    postgresql://postgres:postgres@localhost:5432/paventra_test
CI provides one (see .github/workflows/ci.yml). SQLite cannot catch PostgreSQL-only failures: it accepted
an Alembic revision id that is longer than PostgreSQL's default version column.
"""
import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import normalize_database_url

URL = os.environ.get("PAVENTRA_TEST_POSTGRES_URL", "")
pytestmark = pytest.mark.skipif(not URL, reason="PAVENTRA_TEST_POSTGRES_URL not set")
BACKEND = Path(__file__).resolve().parents[1]


def _config() -> Config:
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "migrations"))
    cfg.attributes["url"] = normalize_database_url(URL)
    return cfg


async def _scalar(sql: str):
    engine = create_async_engine(normalize_database_url(URL))
    try:
        async with engine.connect() as conn:
            return (await conn.execute(text(sql))).scalar()
    finally:
        await engine.dispose()


def _head() -> str:
    return ScriptDirectory.from_config(_config()).get_current_head()


async def test_migrations_apply_roll_back_and_reapply_on_postgresql():
    cfg = _config()
    import asyncio

    run = lambda fn, *a: asyncio.get_running_loop().run_in_executor(None, fn, cfg, *a)  # noqa: E731
    await run(command.downgrade, "base")
    await run(command.upgrade, "head")
    assert await _scalar("SELECT version_num FROM alembic_version") == _head()
    assert await _scalar("SELECT count(*) FROM information_schema.tables WHERE table_name='knowledge_chunks'") == 1
    await run(command.downgrade, "-1")
    assert await _scalar("SELECT version_num FROM alembic_version") == "0003_add_assessment_columns"
    # 0004's downgrade is deliberately non-destructive: the knowledge base stays, and re-applying is idempotent
    assert await _scalar("SELECT count(*) FROM information_schema.tables WHERE table_name='knowledge_chunks'") == 1
    await run(command.upgrade, "head")
    assert await _scalar("SELECT version_num FROM alembic_version") == _head()
    await run(command.check)                      # models and migrations agree: no drift


async def test_version_column_is_wide_enough_for_every_revision_id():
    longest = max(len(r.revision) for r in ScriptDirectory.from_config(_config()).walk_revisions())
    width = await _scalar(
        "SELECT character_maximum_length FROM information_schema.columns "
        "WHERE table_name='alembic_version' AND column_name='version_num'"
    )
    assert width is not None and width >= longest
