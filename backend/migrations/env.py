"""Alembic environment - works with the application's async drivers (aiosqlite / asyncpg).

The database URL is, in order of precedence:
  1. ``config.attributes["url"]``  (set programmatically, e.g. by tests),
  2. ``settings.DATABASE_URL``     (the same value the application uses).

Async URLs run through an async engine, so no extra *sync* driver (psycopg, psycopg2) is needed.
A URL with a sync driver is still accepted.
"""
import asyncio
import sys
from logging.config import fileConfig
from pathlib import Path

from alembic import context
from sqlalchemy import create_engine, pool, text
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import create_async_engine

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.config import settings  # noqa: E402
from app.db.database import Base  # noqa: E402
from app.models import audit, inspection, notification, report, team, user  # noqa: F401,E402

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata
ASYNC_DRIVERS = ("+aiosqlite", "+asyncpg")


def _database_url() -> str:
    return config.attributes.get("url") or settings.DATABASE_URL


def _is_async(url: str) -> bool:
    return any(driver in url for driver in ASYNC_DRIVERS)


def _configure(connection: Connection | None = None, url: str | None = None, **kwargs) -> None:
    sqlite = (url or _database_url()).startswith("sqlite")
    context.configure(
        connection=connection,
        url=url,
        target_metadata=target_metadata,
        render_as_batch=sqlite,       # SQLite cannot ALTER most things in place
        **kwargs,
    )


def run_migrations_offline() -> None:
    _configure(url=_database_url(), literal_binds=True, dialect_opts={"paramstyle": "named"})
    with context.begin_transaction():
        context.run_migrations()


def _widen_version_table(connection: Connection) -> None:
    """Alembic creates alembic_version.version_num as VARCHAR(32). Revision 0002's id is 34 characters long:
    SQLite ignores the limit, PostgreSQL rejects it ("value too long"). Create the table wide instead of
    renaming revisions, so databases that already recorded the existing ids stay valid."""
    if connection.dialect.name != "postgresql":
        return
    connection.execute(text(
        "CREATE TABLE IF NOT EXISTS alembic_version (version_num VARCHAR(255) NOT NULL, "
        "CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num))"
    ))
    connection.execute(text("ALTER TABLE alembic_version ALTER COLUMN version_num TYPE VARCHAR(255)"))
    connection.commit()


def _run_with_connection(connection: Connection) -> None:
    _widen_version_table(connection)
    _configure(connection=connection)
    with context.begin_transaction():
        context.run_migrations()


async def _run_async(url: str) -> None:
    engine = create_async_engine(url, poolclass=pool.NullPool)
    try:
        async with engine.connect() as connection:
            await connection.run_sync(_run_with_connection)
    finally:
        await engine.dispose()


def run_migrations_online() -> None:
    url = _database_url()
    if _is_async(url):
        asyncio.run(_run_async(url))
        return
    engine = create_engine(url, poolclass=pool.NullPool)
    try:
        with engine.connect() as connection:
            _run_with_connection(connection)
    finally:
        engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
