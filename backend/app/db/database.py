"""Async SQLAlchemy engine and session factory."""
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase

from app.core.config import settings


class Base(DeclarativeBase):
    pass


engine_kwargs = {
    "echo": settings.DEBUG,
    "future": True,
}
if "sqlite" not in settings.DATABASE_URL:
    engine_kwargs["pool_pre_ping"] = True
    engine_kwargs["pool_recycle"] = 300

engine = create_async_engine(
    settings.DATABASE_URL,
    **engine_kwargs,
)

AsyncSessionLocal = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False,
)


async def get_db() -> AsyncSession:
    """FastAPI dependency that yields an async DB session."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


async def init_db() -> None:
    """Create all tables and apply backward-compatible schema enhancements."""
    async with engine.begin() as conn:
        from app.models import user, report, team, inspection, notification, audit, knowledge  # noqa: F401
        if not settings.is_local_environment:
            # Deployed: the schema belongs to Alembic (`alembic upgrade head`, run by the container entrypoint).
            # create_all here would pre-create the tables and make the first migration fail with "already exists".
            return
        await conn.run_sync(Base.metadata.create_all)

        def _migrate_sqlite_columns(sync_conn):
            from sqlalchemy import text
            res = sync_conn.execute(text("PRAGMA table_info(reports)"))
            existing = {row[1] for row in res.fetchall()}
            new_cols = [
                ("assessment_status", "VARCHAR(50) DEFAULT 'PENDING'"),
                ("ai_model_name", "VARCHAR(100)"),
                ("ai_assessed_at", "DATETIME"),
                ("original_severity", "VARCHAR(20)"),
                ("original_priority_score", "FLOAT"),
                ("override_reason", "TEXT"),
                ("override_by_id", "VARCHAR(36)"),
                ("override_at", "DATETIME"),
            ]
            for col_name, col_type in new_cols:
                if col_name not in existing:
                    sync_conn.execute(text(f"ALTER TABLE reports ADD COLUMN {col_name} {col_type}"))

        if "sqlite" in settings.DATABASE_URL:
            await conn.run_sync(_migrate_sqlite_columns)


def alembic_head() -> str | None:
    """The newest migration revision shipped with this code."""
    from pathlib import Path
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    backend_root = Path(__file__).resolve().parent.parent.parent
    cfg = Config(str(backend_root / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_root / "migrations"))
    return ScriptDirectory.from_config(cfg).get_current_head()


async def schema_status() -> dict:
    """Compare the database's recorded migration revision with the code's head."""
    from sqlalchemy import text

    head = alembic_head()
    try:
        async with engine.connect() as conn:
            current = (await conn.execute(text("SELECT version_num FROM alembic_version"))).scalar()
    except Exception:  # no alembic_version table: schema was never migrated
        current = None
    return {"current": current, "head": head, "up_to_date": current == head}
