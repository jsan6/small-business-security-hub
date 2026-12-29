"""Who may create a new account, and the admin's sign-up links.

SIGNUP_MODE, read the same way on a shared server (SECURITY_HUB_HOSTED=1)
and on a copy run locally, so sign-up links can be tried before deploying:

  closed  nobody can sign up (also when the setting is missing or invalid)
  invite  only with a sign-up link from the server's admin
  open    anyone can sign up

A copy someone installs for themselves normally leaves SIGNUP_MODE unset, so
it has no sign-up: the first account is made at first run, and others join
by workspace invite.

Sign-up links and workspace invites are different things:
  - a sign-up link (this file) creates an account in a NEW workspace;
  - a workspace invite (invites.py) adds an account to an EXISTING workspace.
Each is checked only against its own table, so neither can stand in for
the other.

A link's token is shown to the admin once. Only its SHA-256 hash is stored,
it travels after "#" in the link (browsers never send that part to a
server), and it's never written to the audit log or the server log.
"""

import hashlib
import logging
import os
import secrets
from datetime import timedelta

from fastapi import HTTPException, Request
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from . import models, tenancy
from .audit import Audit
from .security import LoginLimiter, _utc

logger = logging.getLogger("security_hub")

MODES = ("closed", "invite", "open")
LIFETIME = timedelta(days=14)
MAX_PENDING = 50

# Wrong, used, expired or cancelled links: 10 per address and 50 in total per
# 15 minutes, so tokens can't be guessed. (A sign-in limiter; "email" is a key.)
link_limiter = LoginLimiter(max_per_email=50, max_per_client=10)
_LINK_KEY = "signup-link"

INVALID = "This sign-up link isn't valid. Links work once, for 14 days. Ask for a new one."


def configured_mode() -> str | None:
    """SIGNUP_MODE as set, or None if it's missing or not one of MODES."""
    value = os.getenv("SIGNUP_MODE", "").strip().lower()
    return value if value in MODES else None


def mode() -> str:
    """Who may sign up right now. Anything unclear means closed, never open."""
    return configured_mode() or "closed"


def startup_warning() -> str | None:
    """For the server's startup message, when sign-up is closed by accident:
    SIGNUP_MODE misspelled anywhere, or missing on a shared server."""
    raw = os.getenv("SIGNUP_MODE", "").strip()
    if configured_mode() is None and (raw or tenancy.hosted()):
        reason = f'SIGNUP_MODE="{raw}" isn\'t closed, invite or open' if raw else "SIGNUP_MODE isn't set"
        return f"Sign-up is closed: {reason}. For the beta, set SIGNUP_MODE=invite."
    return None


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_token() -> str:
    return secrets.token_urlsafe(32)


def status(link: models.SignupLink, now=None) -> str:
    """unused, used, expired or cancelled."""
    now = now or models.utc_now()
    if link.used_at is not None:
        return "used"
    if link.cancelled_at is not None:
        return "cancelled"
    if _utc(link.expires_at) <= now:
        return "expired"
    return "unused"


def _client_id(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def check_limit(request: Request) -> str:
    """The client's key, or 429 if they've had too many wrong links."""
    client = _client_id(request)
    wait = link_limiter.retry_after(_LINK_KEY, client)
    if wait:
        raise HTTPException(429, "Too many sign-up link attempts. Try again later.", headers={"Retry-After": str(wait)})
    return client


def usable(db: Session, request: Request, token: str | None) -> models.SignupLink:
    """The unused, unexpired, uncancelled link for this token. Otherwise 400, counted against the client."""
    client = check_limit(request)
    link = None
    if token and len(token) <= 200:
        link = db.scalar(select(models.SignupLink).where(models.SignupLink.token_hash == hash_token(token)))
    if link is None or status(link) != "unused":
        link_limiter.record_failure(_LINK_KEY, client)
        raise HTTPException(400, INVALID)
    return link


def claim(db: Session, link: models.SignupLink) -> None:
    """Mark the link used, in one statement, so two people can't both use it."""
    now = models.utc_now()
    claimed = db.execute(
        update(models.SignupLink)
        .where(
            models.SignupLink.id == link.id,
            models.SignupLink.used_at.is_(None),
            models.SignupLink.cancelled_at.is_(None),
            models.SignupLink.expires_at > now,
        )
        .values(used_at=now)
        .execution_options(synchronize_session=False)
    ).rowcount
    if claimed != 1:
        db.rollback()
        raise HTTPException(400, INVALID)


def describe(link: models.SignupLink) -> str:
    return f'"{link.label}"' if link.label else f"#{link.id}"


def log_for_creator(db: Session, link: models.SignupLink, action: str, summary: str,
                    ip_address: str | None = None, user_agent: str | None = None) -> None:
    """Record something about a link in its creator's own workspace audit log.

    Uses a separate session, because the caller's session may belong to
    another workspace (a sign-up's brand new one). Skipped if the creator's
    account was deleted. Never includes the token.
    """
    if link.created_by_user_id is None:
        return
    with Session(bind=db.get_bind()) as other:
        with tenancy.unscoped(other):
            creator = other.get(models.User, link.created_by_user_id)
        if creator is None:
            return
        tenancy.use_workspace(other, creator.workspace_id)
        Audit(other, None, ip_address, user_agent).log(
            action, summary, entity_type="signup_link", entity_id=link.id,
        )
        other.commit()


def log_expired(db: Session) -> int:
    """Write "expired" to the audit log once for each link that ran out unused. Returns how many."""
    now = models.utc_now()
    links = db.scalars(
        select(models.SignupLink).where(
            models.SignupLink.used_at.is_(None),
            models.SignupLink.cancelled_at.is_(None),
            models.SignupLink.expiry_logged_at.is_(None),
            models.SignupLink.expires_at <= now,
        ).order_by(models.SignupLink.id)
    ).all()
    for link in links:
        log_for_creator(db, link, "admin.signup_link_expired", f"Sign-up link {describe(link)} expired without being used")
        link.expiry_logged_at = now
    if links:
        db.commit()
    return len(links)


def log_expired_now() -> int:
    """For the app server's hourly job."""
    from .database import SessionLocal

    with SessionLocal() as db:
        return log_expired(db)
