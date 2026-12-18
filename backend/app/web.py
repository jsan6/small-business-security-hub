"""Security Hub as a single app: the built frontend plus the API under /api.

Used by `python -m app.serve`. Development still runs the API and Vite
separately (see the README).
"""

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from . import backup
from .main import app as api_app

logger = logging.getLogger("security_hub")

API_DOC_PATHS = {"/api/docs", "/api/docs/oauth2-redirect", "/api/redoc", "/api/openapi.json"}

CONTENT_SECURITY_POLICY = "; ".join([
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self'",
    "img-src 'self' data: blob:",
    "font-src 'self' data:",
    "connect-src 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
])

AUTO_BACKUP_CHECK_SECONDS = 60 * 60


async def _automatic_backups() -> None:
    while True:
        try:
            made = await run_in_threadpool(backup.ensure_recent_backup)
            if made:
                logger.info("Automatic backup saved: %s", made.path)
        except Exception:  # keep the app running; try again next hour
            logger.exception("Automatic backup failed")
        await asyncio.sleep(AUTO_BACKUP_CHECK_SECONDS)


def create_app(
    frontend_dir: Path | None,
    *,
    auto_backup: bool = True,
    api_docs: bool = False,
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        task = None
        if auto_backup and backup.supported():
            backup.automatic_backups_enabled = True
            task = asyncio.create_task(_automatic_backups())
        try:
            yield
        finally:
            backup.automatic_backups_enabled = False
            if task:
                task.cancel()

    web = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)

    @web.middleware("http")
    async def protect(request: Request, call_next):
        path = request.url.path
        is_docs = path in API_DOC_PATHS

        if is_docs and not api_docs:
            return JSONResponse({"detail": "Not Found"}, status_code=404)

        response = await call_next(request)
        headers = response.headers
        headers.setdefault("X-Content-Type-Options", "nosniff")
        headers.setdefault("X-Frame-Options", "DENY")
        headers.setdefault("Referrer-Policy", "same-origin")
        if not is_docs:
            # The interactive API docs load scripts from a CDN, so they're exempt.
            headers.setdefault("Content-Security-Policy", CONTENT_SECURITY_POLICY)
        if request.url.scheme == "https":
            headers.setdefault("Strict-Transport-Security", "max-age=31536000")

        if path.startswith("/api/"):
            headers.setdefault("Cache-Control", "no-store")
        elif path.startswith("/assets/"):
            # Vite puts a content hash in these file names.
            headers.setdefault("Cache-Control", "public, max-age=31536000, immutable")
        else:
            headers.setdefault("Cache-Control", "no-cache")

        return response

    web.mount("/api", api_app)

    if frontend_dir is not None:
        web.mount("/", StaticFiles(directory=frontend_dir, html=True), name="frontend")

    return web
