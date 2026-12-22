"""Single-container mode: the API serves the built React app, and only when asked to."""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.spa import mount_frontend


@pytest.fixture()
def dist(tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "app.js").write_text("console.log('app')", encoding="utf-8")
    (tmp_path / "index.html").write_text("<html>shell</html>", encoding="utf-8")
    (tmp_path / "favicon.svg").write_text("<svg/>", encoding="utf-8")
    (tmp_path.parent / "secret.txt").write_text("outside the dist folder", encoding="utf-8")
    return tmp_path


def _app(dist_dir):
    app = FastAPI()

    @app.get("/api/ping")
    async def ping():
        return {"ok": True}

    return app, mount_frontend(app, str(dist_dir))


def test_off_by_default_mounts_nothing():
    app = FastAPI()
    assert mount_frontend(app, "") is False
    assert TestClient(app).get("/").status_code == 404


def test_missing_build_is_not_mounted(tmp_path):
    _, mounted = _app(tmp_path / "does-not-exist")
    assert mounted is False


def test_serves_shell_assets_files_and_client_routes(dist):
    app, mounted = _app(dist)
    assert mounted is True
    c = TestClient(app)
    assert "shell" in c.get("/").text
    assert "shell" in c.get("/dashboard/reports/42").text, "client-side routes get the app shell"
    assert c.get("/assets/app.js").text == "console.log('app')"
    assert c.get("/favicon.svg").text == "<svg/>"


def test_api_routes_win_and_unknown_api_paths_stay_404(dist):
    app, _ = _app(dist)
    c = TestClient(app)
    assert c.get("/api/ping").json() == {"ok": True}
    assert c.get("/api/v1/does-not-exist").status_code == 404
    assert c.get("/uploads/nope.jpg").status_code == 404


@pytest.mark.parametrize("path", ["../secret.txt", "..%2Fsecret.txt", "%2e%2e/secret.txt", "assets/../../secret.txt"])
def test_cannot_read_outside_the_dist_folder(dist, path):
    app, _ = _app(dist)
    r = TestClient(app).get("/" + path)
    assert "outside the dist folder" not in r.text


def test_head_requests_to_pages_succeed(dist):
    """Uptime monitors and link checkers send HEAD; a 405 would make a healthy site look broken."""
    app, _ = _app(dist)
    c = TestClient(app)
    for path in ("/", "/report", "/assets/app.js", "/favicon.svg"):
        assert c.head(path).status_code == 200, path


def test_cache_headers_fit_each_kind_of_file(dist):
    app, _ = _app(dist)
    c = TestClient(app)
    assert c.get("/assets/app.js").headers["cache-control"] == "public, max-age=31536000, immutable"
    assert c.get("/").headers["cache-control"] == "no-cache", "the shell must never be cached, it names the hashed files"
    assert "max-age=3600" in c.get("/favicon.svg").headers["cache-control"]
