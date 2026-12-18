"""Alembic migrations: fresh databases, legacy databases and idempotency (SQLite)."""
import io
import sqlite3
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory

BACKEND = Path(__file__).resolve().parents[1]
ASSESSMENT_COLUMNS = {
    "assessment_status", "ai_model_name", "ai_assessed_at", "original_severity",
    "original_priority_score", "override_reason", "override_by_id", "override_at",
}


LATEST = "0004_add_knowledge_base"


def _config(db_file: Path) -> Config:
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "migrations"))
    cfg.attributes["url"] = f"sqlite+aiosqlite:///{db_file.as_posix()}"
    return cfg


def _columns(db_file: Path, table: str) -> set[str]:
    with sqlite3.connect(db_file) as conn:
        return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def _rebuild_without(conn: sqlite3.Connection, table: str, drop: set[str]) -> None:
    """Recreate ``table`` without some columns (SQLite cannot drop FK/indexed columns in place)."""
    keep = [row[1] for row in conn.execute(f"PRAGMA table_info({table})") if row[1] not in drop]
    for (index_name,) in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='index' AND tbl_name=? AND sql IS NOT NULL", (table,)
    ).fetchall():
        conn.execute(f"DROP INDEX IF EXISTS {index_name}")
    cols = ", ".join(keep)
    conn.execute(f"CREATE TABLE {table}__old AS SELECT {cols} FROM {table}")
    conn.execute(f"DROP TABLE {table}")
    conn.execute(f"ALTER TABLE {table}__old RENAME TO {table}")


def _version(db_file: Path) -> str:
    with sqlite3.connect(db_file) as conn:
        return conn.execute("SELECT version_num FROM alembic_version").fetchone()[0]


def test_history_is_linear_with_a_single_head():
    script = ScriptDirectory(str(BACKEND / "migrations"))
    assert len(script.get_heads()) == 1
    chain = [rev.revision for rev in script.walk_revisions()]
    assert chain[0] == LATEST and chain[-1] == "0001_initial"


def test_upgrade_on_a_fresh_database_creates_everything(tmp_path):
    db = tmp_path / "fresh.db"
    command.upgrade(_config(db), "head")
    assert _version(db) == LATEST
    assert ASSESSMENT_COLUMNS <= _columns(db, "reports")
    assert {"claim_token"} <= _columns(db, "reports") and {"google_id"} <= _columns(db, "users")
    with sqlite3.connect(db) as conn:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"users", "reports", "repair_teams", "repair_assignments", "audit_events",
            "inspection_jobs", "inspection_frames", "notifications", "media_assets",
            "knowledge_documents", "knowledge_chunks"} <= tables


def test_upgrade_is_repeatable(tmp_path):
    db = tmp_path / "repeat.db"
    cfg = _config(db)
    command.upgrade(cfg, "head")
    command.upgrade(cfg, "head")                       # no-op, must not fail
    assert _version(db) == LATEST


def test_legacy_database_without_the_later_columns_is_brought_up_to_date(tmp_path):
    """A DB created before google_id / claim_token / the assessment columns existed."""
    db = tmp_path / "legacy.db"
    cfg = _config(db)
    command.upgrade(cfg, "0001_initial")               # builds the *current* schema ...
    with sqlite3.connect(db) as conn:                  # ... so rebuild two tables in an old shape
        _rebuild_without(conn, "users", {"google_id"})
        _rebuild_without(conn, "reports", {"claim_token", *ASSESSMENT_COLUMNS})
    assert not (ASSESSMENT_COLUMNS & _columns(db, "reports"))

    command.upgrade(cfg, "head")
    assert ASSESSMENT_COLUMNS <= _columns(db, "reports")
    assert "claim_token" in _columns(db, "reports") and "google_id" in _columns(db, "users")
    assert _version(db) == LATEST


def test_existing_rows_survive_the_upgrade(tmp_path):
    db = tmp_path / "rows.db"
    cfg = _config(db)
    command.upgrade(cfg, "0001_initial")
    with sqlite3.connect(db) as conn:
        conn.execute("INSERT INTO users (id,email,full_name,hashed_password,role,is_active,created_at,updated_at) "
                     "VALUES ('u1','a@example.test','A','x','CITIZEN',1,'2026-01-01','2026-01-01')")
    command.upgrade(cfg, "head")
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT email FROM users WHERE id='u1'").fetchone()[0] == "a@example.test"


def test_offline_sql_generation_works_without_a_sync_driver(tmp_path):
    """--sql mode must not need psycopg/psycopg2 even for a PostgreSQL URL.

    Offline mode cannot inspect a live schema, so the SQL assumes the legacy state
    (columns absent) - which is the case this script is for."""
    buffer = io.StringIO()
    cfg = Config(str(BACKEND / "alembic.ini"), output_buffer=buffer)
    cfg.set_main_option("script_location", str(BACKEND / "migrations"))
    cfg.attributes["url"] = "postgresql+asyncpg://user:pw@localhost/db"
    try:
        command.upgrade(cfg, "0002_add_google_id_and_claim_token:0003_add_assessment_columns", sql=True)
    except Exception as exc:                            # pragma: no cover - reported by the assertion below
        pytest.fail(f"offline generation failed: {exc}")
    sql = buffer.getvalue()
    assert "ADD COLUMN assessment_status" in sql and "ADD COLUMN override_at" in sql
    assert "ADD COLUMN original_severity severitylevel" in sql          # existing enum type is reused
    assert "ALTER TABLE reports ADD CONSTRAINT fk_reports_override_by_id_users" in sql   # PostgreSQL gets the FK


def test_knowledge_tables_are_added_to_a_pre_copilot_database_without_touching_its_data(tmp_path):
    """The Copilot migration is purely additive: a database from before the feature keeps every row."""
    db = tmp_path / "precopilot.db"
    cfg = _config(db)
    command.upgrade(cfg, "0003_add_assessment_columns")
    with sqlite3.connect(db) as conn:
        # 0001 builds tables from the current models, so remove these two to look like a database made before the feature
        conn.execute("DROP TABLE knowledge_chunks")
        conn.execute("DROP TABLE knowledge_documents")
        assert not {"knowledge_documents", "knowledge_chunks"} & {
            r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        conn.execute("INSERT INTO users (id,email,full_name,hashed_password,role,is_active,created_at,updated_at) "
                     "VALUES ('u9','keep@example.test','Keep','x','COORDINATOR',1,'2026-01-01','2026-01-01')")
    command.upgrade(cfg, "head")
    assert _version(db) == LATEST
    assert {"content_hash", "title"} <= _columns(db, "knowledge_documents")
    assert {"embedding", "document_id", "page_start"} <= _columns(db, "knowledge_chunks")
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT role FROM users WHERE id='u9'").fetchone()[0] == "COORDINATOR"
