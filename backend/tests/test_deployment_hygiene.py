"""Guards for what leaves the repository: the tracked model checkpoint and the Docker build context."""
import pytest
from pathlib import Path

from ml.weights import download_weights as dw

ROOT = Path(__file__).resolve().parents[2]


def test_tracked_checkpoint_matches_the_pinned_digest():
    weights = ROOT / "ml" / "weights" / dw.TARGET_NAME
    if not weights.exists():
        pytest.skip("the weights are not part of the public source; python ml/weights/download_weights.py fetches them")
    assert dw.sha256_of(weights) == dw.EXPECTED_SHA256


def test_docker_context_excludes_secrets_databases_and_user_uploads():
    lines = {ln.strip() for ln in (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()}
    for must in (".git", "**/.env", "**/.env.*", "**/*.db", "**/uploads", "**/.venv", "**/node_modules"):
        assert must in lines, f".dockerignore must exclude {must}"
    # the example file is documentation and stays in the context
    assert "!**/.env.example" in lines


def test_dockerfile_copies_only_what_the_api_needs():
    text = (ROOT / "backend" / "Dockerfile").read_text(encoding="utf-8")
    # COPY --from=<stage> takes files from the frontend build stage, not from the build context
    copies = {
        src
        for ln in text.splitlines()
        if ln.startswith("COPY ") and "--from=" not in ln
        for src in ln.split()[1:-1]
    }
    assert copies <= {
        "backend/requirements.txt", "backend/constraints.txt", "ml", "ml/dataset/synthetic_samples",
        "backend", "bda/outputs", "knowledge", "frontend", "frontend/package.json", "frontend/package-lock.json",
    }
    assert "frontend/dist" in {ln.strip() for ln in (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()}
