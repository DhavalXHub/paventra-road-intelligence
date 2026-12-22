"""Optional single-container mode: serve the built React app from the API process.

Set FRONTEND_DIST_DIR to the folder produced by `npm run build`. The browser then talks to the same origin that
served the page, so there is no CORS to configure and no API address to bake into the frontend. When the setting is
empty nothing is mounted and development (Vite proxy) works exactly as before.
"""
import logging
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

logger = logging.getLogger(__name__)

# Paths that belong to the API. A missing one must be a real 404, never the SPA shell.
_API_PREFIXES = ("api/", "uploads/", "docs", "openapi.json", "redoc", "health")


class _ImmutableAssets(StaticFiles):
    """Vite puts a content hash in every file name under /assets, so browsers may keep them for a year."""

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        if response.status_code == 200:
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response


def mount_frontend(app: FastAPI, dist_dir: str) -> bool:
    """Mount the SPA at the end of the route table. Returns True when it was mounted."""
    if not dist_dir:
        return False
    dist = Path(dist_dir).resolve()
    index = dist / "index.html"
    if not index.is_file():
        logger.warning("FRONTEND_DIST_DIR=%s has no index.html; the frontend is NOT served", dist)
        return False

    assets = dist / "assets"
    if assets.is_dir():
        app.mount("/assets", _ImmutableAssets(directory=str(assets)), name="spa-assets")

    # HEAD is allowed as well, so uptime monitors and link checkers get a 200 instead of a 405.
    @app.api_route("/{full_path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    async def spa(full_path: str):
        if full_path.startswith(_API_PREFIXES):
            raise HTTPException(status_code=404, detail="Not found")
        candidate = (dist / full_path).resolve()
        # A real file inside dist (favicon, robots.txt, ...) is served as is; everything else is a client-side route.
        if full_path and candidate.is_file() and dist in candidate.parents:
            return FileResponse(candidate, headers={"Cache-Control": "public, max-age=3600"})
        return FileResponse(index, headers={"Cache-Control": "no-cache"})

    logger.info("Serving the frontend from %s", dist)
    return True
