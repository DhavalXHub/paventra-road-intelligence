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
        app.mount("/assets", StaticFiles(directory=str(assets)), name="spa-assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa(full_path: str):
        if full_path.startswith(_API_PREFIXES):
            raise HTTPException(status_code=404, detail="Not found")
        candidate = (dist / full_path).resolve()
        # A real file inside dist (favicon, robots.txt, ...) is served as is; everything else is a client-side route.
        if full_path and candidate.is_file() and dist in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(index, headers={"Cache-Control": "no-cache"})

    logger.info("Serving the frontend from %s", dist)
    return True
