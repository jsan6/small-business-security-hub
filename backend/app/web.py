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
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import backup, bad_day, breach_watch, caught_emails, email_codes, email_summaries, login_events, outbox, score, signup_links, two_step
from .demo import demo_on
from .main import app as api_app
from .guards import ONE_ADDRESS
from . import app_watch, certificate_watch, makers, network, weaknesses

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

# Things the pages never use, so nothing that gets into a page can either.
PERMISSIONS_POLICY = "camera=(), geolocation=(), microphone=(), payment=(), usb=()"

HOURLY_SECONDS = 60 * 60


async def _hourly_tasks(auto_backup: bool) -> None:
    while True:
        if auto_backup:
            try:
                made = await run_in_threadpool(backup.ensure_recent_backup)
                if made:
                    logger.info("Automatic backup saved: %s", made.path)
            except Exception:  # keep the app running; try again next hour
                logger.exception("Automatic backup failed")

        try:
            # Actions become overdue as days pass, which changes the score.
            await run_in_threadpool(score.record_now)
        except Exception:
            logger.exception("Recording the security score failed")

        try:
            # Sign-in records are kept for 90 days (see login_events.py).
            await run_in_threadpool(login_events.clean_up)
        except Exception:
            logger.exception("Deleting old sign-in records failed")

        try:
            # Devices not seen on the home network for 90 days (network.py).
            await run_in_threadpool(network.forget_old_everywhere)
        except Exception:
            logger.exception("Forgetting old network devices failed")

        # The public list of device makers, once a month. Off unless it's switched on (makers.py). Never raises.
        await run_in_threadpool(makers.update)
        try:
            # The list of known weaknesses, once a day, if anyone here uses the Network page or has a Mac that sends app versions (weaknesses.py).
            if await run_in_threadpool(network.anyone_agreed) or await run_in_threadpool(app_watch.anyone_uses):
                await run_in_threadpool(weaknesses.update)
        except Exception:
            logger.exception("Updating the list of known weaknesses failed")

        try:
            # Certificates of verified domains, where an owner asked for that (certificate_watch.py).
            await run_in_threadpool(certificate_watch.run_due)
        except Exception:
            logger.exception("Looking at certificates failed")

        try:
            # Two-step setups abandoned for over 15 minutes lose their unused secret.
            await run_in_threadpool(two_step.clean_up)
        except Exception:
            logger.exception("Clearing abandoned two-step setups failed")

        try:
            # Sign-up links that ran out unused get one "expired" audit entry.
            await run_in_threadpool(signup_links.log_expired_now)
        except Exception:
            logger.exception("Noting expired sign-up links failed")

        try:
            # Caught emails are deleted after an hour (caught_emails.py).
            await run_in_threadpool(caught_emails.clean_up)
        except Exception:
            logger.exception("Deleting old caught emails failed")

        try:
            # Emailed codes that have run out (email_codes.py).
            await run_in_threadpool(email_codes.clean_up)
        except Exception:
            logger.exception("Deleting old email codes failed")

        try:
            # "I think I got hacked": 30 days after the last change (bad_day.py).
            await run_in_threadpool(bad_day.clean_up)
        except Exception:
            logger.exception("Deleting old hacked-account progress failed")

        try:
            # Weekly summaries go out on Monday morning in each person's time zone.
            sent = await run_in_threadpool(email_summaries.send_due)
            if sent["sent"] or sent["failed"]:
                logger.info("Weekly email summaries: %s sent, %s failed", sent["sent"], sent["failed"])
        except Exception:
            logger.exception("Sending weekly email summaries failed")

        try:
            # Watched email addresses, once a day each (breach_watch.py). Off unless it's switched on. Last: it can take minutes.
            await run_in_threadpool(breach_watch.run_due)
        except Exception:
            logger.exception("Checking for data breaches failed")

        await asyncio.sleep(HOURLY_SECONDS)


def create_app(
    frontend_dir: Path | None,
    *,
    auto_backup: bool = True,
    api_docs: bool = False,
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        backups_on = auto_backup and backup.supported()
        backup.automatic_backups_enabled = backups_on
        task = asyncio.create_task(_hourly_tasks(backups_on))
        try:
            yield
        finally:
            backup.automatic_backups_enabled = False
            outbox.outbox.stop()  # first, and it doesn't wait
            task.cancel()

    web = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)

    @web.middleware("http")
    async def protect(request: Request, call_next):
        path = request.url.path
        is_docs = path in API_DOC_PATHS

        if is_docs and not api_docs:
            return JSONResponse({"detail": "Not Found"}, status_code=404)

        request.scope[ONE_ADDRESS] = True
        response = await call_next(request)
        headers = response.headers
        headers.setdefault("X-Content-Type-Options", "nosniff")
        headers.setdefault("X-Frame-Options", "DENY")
        headers.setdefault("Referrer-Policy", "same-origin")
        headers.setdefault("Permissions-Policy", PERMISSIONS_POLICY)
        # Other sites can't load anything from here, or keep hold of its window.
        headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
        headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        if not is_docs:
            # The interactive API docs load scripts from a CDN, so they're exempt.
            headers.setdefault("Content-Security-Policy", CONTENT_SECURITY_POLICY)
        if request.url.scheme == "https":
            headers.setdefault("Strict-Transport-Security", "max-age=31536000")

        if path.startswith("/api/"):
            headers.setdefault("Cache-Control", "no-store")
        elif path.startswith("/assets/") and response.status_code < 400:
            # Vite puts a content hash in these file names. (Not for a missing one: a
            # browser would then remember for a year that it isn't there.)
            headers.setdefault("Cache-Control", "public, max-age=31536000, immutable")
        else:
            headers.setdefault("Cache-Control", "no-cache")

        return response

    web.mount("/api", api_app)

    if frontend_dir is not None:
        index_page = frontend_dir / "index.html"

        # The app shows these pages by their address, signed in or not:
        # privacy, what we can see, help, the 2-minute check, and "I think I got hacked".
        @web.get("/privacy", include_in_schema=False)
        @web.get("/help", include_in_schema=False)
        @web.get("/hacked", include_in_schema=False)
        @web.get("/check", include_in_schema=False)
        @web.get("/trust", include_in_schema=False)
        def public_page():
            return FileResponse(index_page)

        # The demo is all in the browser: made-up answers that come with the page, no
        # requests to this server (frontend/src/demo/). Off unless it's switched on here.
        if demo_on():
            web.get("/demo", include_in_schema=False)(public_page)

        web.mount("/", StaticFiles(directory=frontend_dir, html=True), name="frontend")

    return web
