"""Relative local paths are anchored to backend/, never to the process working directory.

Regression: ``reports.py`` / the storage service wrote uploads to ``Path(settings.UPLOAD_DIR)`` (relative to
the working directory) while other code read ``settings.upload_path`` (anchored to backend/), so starting the
server from the repository root split uploads across two folders; a relative SQLite URL likewise created a
second database file wherever the server was started.
"""
from pathlib import Path

from app.core.config import Settings

BACKEND = Path(__file__).resolve().parent.parent


def test_relative_upload_dir_is_anchored_to_backend_regardless_of_cwd(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    s = Settings(UPLOAD_DIR="uploads", ENVIRONMENT="test")
    assert Path(s.UPLOAD_DIR) == (BACKEND / "uploads").resolve()
    assert s.upload_path == Path(s.UPLOAD_DIR)          # the two accessors can no longer disagree


def test_absolute_upload_dir_is_kept(tmp_path):
    assert Path(Settings(UPLOAD_DIR=str(tmp_path), ENVIRONMENT="test").UPLOAD_DIR) == tmp_path.resolve()


def test_relative_sqlite_url_is_anchored_but_other_urls_are_untouched(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    s = Settings(DATABASE_URL="sqlite+aiosqlite:///./paventra.db", ENVIRONMENT="test")
    assert s.DATABASE_URL == "sqlite+aiosqlite:///" + (BACKEND / "paventra.db").resolve().as_posix()
    memory = "sqlite+aiosqlite:///:memory:"
    assert Settings(DATABASE_URL=memory, ENVIRONMENT="test").DATABASE_URL == memory
    pg = "postgresql+asyncpg://u:p@db:5432/paventra"
    assert Settings(DATABASE_URL=pg, ENVIRONMENT="test").DATABASE_URL == pg
