"""Repository hygiene: the secret scanner works, and the tracked tree is clean."""
import importlib.util
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCANNER = REPO_ROOT / "scripts" / "ci" / "check_secrets.py"


@pytest.fixture(scope="module")
def scanner():
    if not SCANNER.exists():
        pytest.skip("scanner not present in this checkout")
    spec = importlib.util.spec_from_file_location("check_secrets", SCANNER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_tracked_tree_contains_no_forbidden_credentials(scanner):
    assert scanner.scan(REPO_ROOT) == []


def test_scanner_detects_planted_secrets(scanner, tmp_path):
    # Planted values are assembled at runtime so this file itself never contains them.
    literal = "Paventra" + "2024!"
    key_header = "-----BEGIN " + "RSA PRIVATE KEY-----"
    jwt_like = ".".join(["ey" + "JhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9", "ey" + "JzdWIiOiIxMjM0NTY3ODkwIiwibmFtZSI6", "SflKxwRJSMeKKF2QT4"])
    (tmp_path / "notes.md").write_text(f"login with {literal} please\n", encoding="utf-8")
    (tmp_path / "key.txt").write_text(f"{key_header}\nabc\n", encoding="utf-8")
    (tmp_path / "t.txt").write_text(f"tok={jwt_like}\n", encoding="utf-8")
    (tmp_path / ".env").write_text("SECRET_KEY=averyrealsecretvalue1234567890\n", encoding="utf-8")
    (tmp_path / "prod.env").write_text("SECRET_KEY=another_real_looking_value_xyz\n", encoding="utf-8")
    findings = "\n".join(scanner.scan(tmp_path))
    for expected in ("notes.md:1: forbidden credential literal", "key.txt:1: private key block",
                     "t.txt:1: JWT-shaped token", ".env:1: committed environment file",
                     "prod.env:1: non-empty secret value in an env file"):
        assert expected in findings, findings
    assert "averyrealsecretvalue" not in findings            # matched values are never echoed


def test_scanner_allows_placeholders_and_example_files(scanner, tmp_path):
    (tmp_path / ".env.example").write_text("SECRET_KEY=\nSUPABASE_KEY=your-supabase-anon-or-service-key\n", encoding="utf-8")
    (tmp_path / "ok.md").write_text("Set SECRET_KEY to a long random value.\n", encoding="utf-8")
    assert scanner.scan(tmp_path) == []
