"""Sign-in history: recording each attempt, spotting new devices, and the 90-day clean-up.

Each attempt records only what a browser normally sends (its address and its
User-Agent header) plus an approximate location looked up on this server.
No fingerprinting, no passwords, and not the email typed for an account that
doesn't exist (people sometimes type a password into the email box).

Location comes from MaxMind's free GeoLite2 City file, read locally with
maxminddb, which has no network code. Addresses are never sent anywhere. Put
the file at backend/geoip/GeoLite2-City.mmdb or set GEOIP_DATABASE; without
it, location is simply left empty.

Routes are in login_events_api.py.
"""

import functools
import ipaddress
import logging
import os
import time
from datetime import timedelta
from pathlib import Path

import maxminddb
from fastapi import Request
from sqlalchemy import delete, or_, select, update
from sqlalchemy.orm import Session
from ua_parser import parse

from . import models
from .audit import Audit, request_details
from .security import login_limiter
from .tenancy import unscoped

logger = logging.getLogger(__name__)

# How long sign-in records, and the network details on sign-in audit entries, are kept.
RETENTION = timedelta(days=90)
# How long failed sign-ins with an email that has no account are kept, both
# the sign-in record and its audit entry. They belong to no workspace, and
# nothing about what was typed is stored for them (see auth.py).
UNKNOWN_ACCOUNT_RETENTION = timedelta(days=30)
_CLEAN_UP_EVERY_SECONDS = 60 * 60

FAILED_OUTCOMES = ("wrong_password", "deactivated", "rate_limited", "wrong_code", "code_locked")

DEFAULT_GEOIP_DATABASE = Path(__file__).resolve().parent.parent / "geoip" / "GeoLite2-City.mmdb"


# -----------------------------------------
# What the browser said
# -----------------------------------------

_OS_NAMES = {"Mac OS X": "macOS"}
_COMPUTER_SYSTEMS = {
    "Windows", "macOS", "Linux", "Ubuntu", "Debian", "Fedora", "Chrome OS", "ChromeOS", "FreeBSD", "OpenBSD",
}


def describe(user_agent: str | None) -> tuple[str | None, str | None, str]:
    """(browser, operating system, device type) from a User-Agent header.

    Device type is phone, tablet, computer or unknown. Android without
    "Mobile" is a tablet, the convention Android browsers follow.
    """
    if not user_agent:
        return None, None, "unknown"
    user_agent = user_agent[:1000]
    result = parse(user_agent)

    browser = result.user_agent.family if result.user_agent else None
    system = result.os.family if result.os else None
    browser = None if browser in (None, "Other") else browser[:60]
    system = None if system in (None, "Other") else _OS_NAMES.get(system, system)[:60]

    device = result.device.family if result.device else ""
    brand = (result.device.brand or "") if result.device else ""
    if device == "iPad" or "Tablet" in brand or (system == "Android" and "Mobile" not in user_agent):
        kind = "tablet"
    elif device == "iPhone" or system in ("iOS", "Android") or "Mobile" in user_agent:
        kind = "phone"
    elif system in _COMPUTER_SYSTEMS:
        kind = "computer"
    else:
        kind = "unknown"
    return browser, system, kind


# -----------------------------------------
# Approximate location, from a file on this server
# -----------------------------------------

_warned_missing: set[str] = set()


def _geoip_path() -> Path:
    return Path(os.getenv("GEOIP_DATABASE") or DEFAULT_GEOIP_DATABASE)


@functools.lru_cache(maxsize=2)
def _open(path: str, modified: float):
    """The reader for this file, reopened when the file is replaced (MaxMind updates it monthly)."""
    try:
        return maxminddb.open_database(path)
    except (OSError, ValueError, maxminddb.InvalidDatabaseError):
        logger.warning("Can't read the GeoLite2 file at %s, so sign-ins have no location", path)
        return None


def locate(ip: str | None) -> tuple[str | None, str | None]:
    """(city, two-letter country code) for a public address, or (None, None)."""
    try:
        address = ipaddress.ip_address(ip or "")
    except ValueError:
        return None, None
    if not address.is_global:  # this machine, a home or office network, and so on
        return None, None

    path = _geoip_path()
    try:
        modified = path.stat().st_mtime
    except OSError:
        if str(path) not in _warned_missing:
            _warned_missing.add(str(path))
            logger.warning("No GeoLite2 file at %s, so sign-ins have no location", path)
        return None, None

    reader = _open(str(path), modified)
    if reader is None:
        return None, None
    try:
        record = reader.get(str(address))
    except (ValueError, maxminddb.InvalidDatabaseError):
        return None, None
    if not isinstance(record, dict):
        return None, None

    city = ((record.get("city") or {}).get("names") or {}).get("en")
    country = (record.get("country") or {}).get("iso_code")
    return (
        city[:120] if isinstance(city, str) else None,
        country if isinstance(country, str) and len(country) == 2 else None,
    )


# -----------------------------------------
# Recording
# -----------------------------------------

def _is_new_device(db: Session, user: models.User, browser, system, country) -> bool:
    """New browser-and-system pair, or new country, compared with this account's kept sign-ins.

    Families only, never versions, so a browser update isn't "new". An account's
    first recorded sign-in isn't new either: there's nothing to compare with.
    """
    seen = db.execute(
        select(models.LoginEvent.browser, models.LoginEvent.os, models.LoginEvent.country).where(
            models.LoginEvent.user_id == user.id, models.LoginEvent.outcome == "success"
        )
    ).all()
    if not seen:
        return False
    if (browser, system) not in {(b, o) for b, o, _ in seen}:
        return True
    countries = {c for _, _, c in seen if c}
    return country is not None and country not in countries


def device_label(browser: str | None, system: str | None) -> str:
    return f"{browser or 'an unknown browser'} on {system or 'an unknown system'}"


def record(
    db: Session,
    request: Request,
    outcome: str,
    user: models.User | None = None,
    audit: Audit | None = None,
) -> models.LoginEvent:
    """Add one attempt to the caller's transaction.

    The session must already be in the user's workspace, or unscoped when
    there's no account. A new device also gets an audit entry (without its
    location: that's only kept here, for 90 days).
    """
    ip, user_agent = request_details(request)
    browser, system, kind = describe(user_agent)
    city, country = locate(ip)

    event = models.LoginEvent(
        user_id=user.id if user else None,
        occurred_at=models.utc_now(),
        outcome=outcome,
        ip_address=ip[:64] if ip else None,
        browser=browser,
        os=system,
        device_type=kind,
        city=city,
        country=country,
    )
    if outcome == "success" and user is not None:
        event.new_device = _is_new_device(db, user, browser, system, country)
    db.add(event)

    if event.new_device and audit is not None:
        audit.log(
            "auth.new_device",
            f"Signed in from a new device: {device_label(browser, system)}",
            entity_type="user",
            entity_id=user.id,
        )

    _clean_up_now_and_then(db)
    return event


def record_rate_limited(db: Session, request: Request, user: models.User | None) -> bool:
    """A blocked attempt, at most once per account and address per lock-out window.

    Blocked attempts can come thousands a minute; one row per window still
    shows that someone was locked out, without letting them fill the table.
    """
    ip, _ = request_details(request)
    since = models.utc_now() - timedelta(seconds=login_limiter.window)
    already = db.scalar(
        select(models.LoginEvent.id).where(
            (models.LoginEvent.user_id == user.id) if user else models.LoginEvent.user_id.is_(None),
            models.LoginEvent.ip_address == (ip[:64] if ip else None),
            models.LoginEvent.outcome == "rate_limited",
            models.LoginEvent.occurred_at >= since,
        ).limit(1)
    )
    if already is not None:
        return False
    record(db, request, "rate_limited", user)
    return True


# -----------------------------------------
# Keeping it for 90 days only
# -----------------------------------------

def delete_expired(db: Session) -> int:
    """Delete sign-in records older than RETENTION, in every workspace.

    Also clears the address and browser from sign-in audit entries that old.
    Who signed in and when stays in the audit log; only those network
    details go. Failed sign-ins with an email that has no account go entirely,
    audit entry included, after UNKNOWN_ACCOUNT_RETENTION. These are the only
    changes ever made to the audit log.
    """
    now = models.utc_now()
    cutoff = now - RETENTION
    unknown_cutoff = now - UNKNOWN_ACCOUNT_RETENTION
    with unscoped(db):
        removed = db.execute(
            delete(models.LoginEvent)
            .where(or_(
                models.LoginEvent.occurred_at < cutoff,
                (models.LoginEvent.outcome == "unknown_account") & (models.LoginEvent.occurred_at < unknown_cutoff),
            ))
            .execution_options(synchronize_session=False)
        ).rowcount
        db.execute(
            delete(models.AuditEvent)
            .where(
                models.AuditEvent.workspace_id.is_(None),
                models.AuditEvent.action == "auth.login_failed",
                models.AuditEvent.occurred_at < unknown_cutoff,
            )
            .execution_options(synchronize_session=False)
        )
        db.execute(
            update(models.AuditEvent)
            .where(
                models.AuditEvent.occurred_at < cutoff,
                or_(models.AuditEvent.action.like("auth.%"), models.AuditEvent.action == "user.invite_accept"),
                or_(models.AuditEvent.ip_address.is_not(None), models.AuditEvent.user_agent.is_not(None)),
            )
            .values(ip_address=None, user_agent=None)
            .execution_options(synchronize_session=False)
        )
    return removed


_last_clean_up: float | None = None


def _clean_up_now_and_then(db: Session) -> None:
    """At most hourly, so it also happens where no hourly job runs (development)."""
    global _last_clean_up
    now = time.monotonic()
    if _last_clean_up is None or now - _last_clean_up >= _CLEAN_UP_EVERY_SECONDS:
        _last_clean_up = now
        delete_expired(db)


def clean_up() -> int:
    """For the app server's hourly job."""
    from .database import SessionLocal

    with SessionLocal() as db:
        removed = delete_expired(db)
        db.commit()
        return removed
