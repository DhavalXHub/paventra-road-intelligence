"""Copy a live SQLite database with the online backup API and verify the copy.

Usage: python sqlite_backup.py <source.db> <backup.db>
Prints "<integrity_check result> <table count>" and exits 0 only when the copy passes PRAGMA integrity_check.
"""
import sqlite3
import sys


def main(source: str, target: str) -> int:
    src = sqlite3.connect(source, timeout=30)
    dst = sqlite3.connect(target)
    try:
        src.backup(dst)
        result = dst.execute("PRAGMA integrity_check").fetchone()[0]
        tables = dst.execute("SELECT count(*) FROM sqlite_master WHERE type = 'table'").fetchone()[0]
    finally:
        dst.close()
        src.close()
    print(result, tables)
    return 0 if result == "ok" and tables > 0 else 1


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: sqlite_backup.py <source.db> <backup.db>")
    sys.exit(main(sys.argv[1], sys.argv[2]))
