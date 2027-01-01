"""Breach alerts: "your email appeared in a new data breach". Switched OFF unless whoever runs the server turns it on.

  GET    /breach-watch        your watched addresses, and whether this is on. Nobody else's, also for an owner
  POST   /breach-watch        {address, agreed: true}: watch one. `agreed` is the yes to sending it out.
                              Your own confirmed address at once, any other after the code that's emailed to it
  POST   /breach-watch/code   {code}: the code from that email
  DELETE /breach-watch/code   never mind that other address
  PATCH  /breach-watch/{id}   {seen: true}: dealt with, so the bell stops
  DELETE /breach-watch/{id}   stop, and forget what was found

To be on it needs both BREACH_ALERTS=on and HIBP_API_KEY (a paid key: docs/plans/breach-alerts.md).

What leaves this server: the watched address itself, over HTTPS, to Have I Been
Pwned's API, once a day, and again an hour later only if there was no answer.
Nothing says whose it is. Only addresses that someone agreed to, one by one, and
showed are theirs with a code sent there, so nobody can look up someone else's: Have I Been Pwned's terms don't allow looking up people who didn't ask.
https://haveibeenpwned.com/API/v3 and https://haveibeenpwned.com/TermsOfUse

What it found before you started is shown, but only newer breaches ring the
bell. Breaches it marks as sensitive aren't in its answers, and the page says so.

The address and what was found are encrypted. The key and the addresses are never logged.
"""

import json
import logging
import os
import re
import threading
import time
from collections.abc import Callable
from datetime import timedelta
from http.client import HTTPConnection, HTTPSConnection
from typing import Annotated, Literal
from urllib.parse import quote, urlsplit

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from . import data_key, email_codes, email_sender, models, sealing, tenancy
from .audit import Audit
from .auth import _client_id, current_user, get_audit
from .database import get_db
from .security import plain_email

logger = logging.getLogger("security_hub.breach_watch")

SITE = "https://haveibeenpwned.com"
USER_AGENT = "SecurityHub-BreachAlerts"
TIMEOUT_SECONDS = 10.0
MAX_REPLY_BYTES = 2 * 1024 * 1024
EACH = 5  # addresses per person
CHECK_EVERY = timedelta(hours=24)
# The smallest plan allows 10 a minute.
SPACING_SECONDS = 6.5
MOST_AT_ONCE = 100  # in one hourly round, about 11 minutes
BREACHES_KEPT = 200

_KEY = re.compile(r"[0-9a-fA-F]{32}")
_ADDRESS = r"^[^@\s\x00-\x1f\x7f/?#]+@[^@\s\x00-\x1f\x7f/?#]+\.[^@\s\x00-\x1f\x7f/?#]+$"
_one_at_a_time = threading.Lock()
_last_asked = 0.0


class Unavailable(Exception):
    """No answer that can be used. Says why, never for which address."""


class TooMany(Unavailable):
    """The plan's limit is reached: stop for now."""


# -----------------------------------------
# Is it on?
# -----------------------------------------

def _key() -> str | None:
    key = os.getenv("HIBP_API_KEY", "").strip()
    return key if _KEY.fullmatch(key) else None


def enabled() -> bool:
    return os.getenv("BREACH_ALERTS", "").strip().lower() == "on" and _key() is not None


def startup_warning() -> str | None:
    if os.getenv("BREACH_ALERTS", "").strip().lower() == "on" and _key() is None:
        return "WARNING: BREACH_ALERTS is on, but HIBP_API_KEY is missing or isn't 32 letters and digits. Breach alerts stay off."
    return None


def _site() -> tuple[type[HTTPConnection], str, int | None]:
    """Have I Been Pwned, or a stand-in on this same computer for tests and trying it out."""
    stand_in = urlsplit(os.getenv("BREACH_ALERTS_TEST_URL", ""))
    if stand_in.scheme == "http" and stand_in.hostname == "127.0.0.1":
        return HTTPConnection, stand_in.hostname, stand_in.port
    return HTTPSConnection, urlsplit(SITE).hostname, None


# -----------------------------------------
# Asking
# -----------------------------------------

def _line(value, most: int) -> str:
    text = value if isinstance(value, str) else ""
    return " ".join("".join(char if char.isprintable() else " " for char in text).split())[:most]


def parse(body: bytes) -> list[dict]:
    """What's shown of each breach. Their descriptions are HTML, so those are left out."""
    try:
        data = json.loads(body)
    except ValueError:
        raise Unavailable("unreadable answer") from None
    if not isinstance(data, list):
        raise Unavailable("unexpected answer")
    found = []
    for item in data[:BREACHES_KEPT]:
        name = _line(item.get("Name"), 100) if isinstance(item, dict) else ""
        if not name or item.get("IsFabricated") is True or item.get("IsRetired") is True:
            continue
        leaked = item.get("DataClasses") if isinstance(item.get("DataClasses"), list) else []
        date = _line(item.get("BreachDate"), 10)
        found.append({
            "name": name, "title": _line(item.get("Title"), 100) or name, "domain": _line(item.get("Domain"), 100),
            "date": date if re.fullmatch(r"\d{4}-\d\d-\d\d", date) else None,
            "leaked": [text for text in (_line(one, 60) for one in leaked[:30]) if text],
        })
    return found


def look_up(address: str) -> list[dict]:
    """The breaches this address is in. Raises Unavailable, and nothing else, without an answer."""
    make, host, port = _site()
    connection = make(host, port, timeout=TIMEOUT_SECONDS)
    try:
        connection.request(
            "GET", f"/api/v3/breachedaccount/{quote(address, safe='')}?truncateResponse=false&IncludeUnverified=false",
            headers={"hibp-api-key": _key() or "", "User-Agent": USER_AGENT, "Accept": "application/json"},
        )
        answer = connection.getresponse()
        body = answer.read(MAX_REPLY_BYTES + 1)
    except Exception as error:  # noqa: BLE001 - its message could carry the address
        raise Unavailable(type(error).__name__) from None
    finally:
        connection.close()
    if answer.status == 404:
        return []
    if answer.status == 429:
        raise TooMany("too many requests")
    if answer.status != 200:  # also a redirect: the key and address go nowhere else
        raise Unavailable(f"status {answer.status}")
    if len(body) > MAX_REPLY_BYTES:
        raise Unavailable("answer too long")
    return parse(body)


def check(watch_id: int, pause: Callable[[float], None] = time.sleep) -> bool:
    """Look one up and keep what's new. False if there was no answer. Raises TooMany."""
    global _last_asked
    from .database import SessionLocal

    with SessionLocal() as db, tenancy.unscoped(db):
        watch = db.get(models.BreachWatch, watch_id)
        details = read(watch) if watch else None
    if details is None or not details.get("proven_at") or not enabled():
        return False  # nobody has shown that it's theirs
    with _one_at_a_time:
        wait = _last_asked + SPACING_SECONDS - time.monotonic()
        if _last_asked and wait > 0:
            pause(wait)
        try:
            breaches = look_up(details["address"])
        except TooMany:
            raise
        except Unavailable as problem:
            logger.warning("A breach check got no answer: %s", problem)
            return False
        finally:
            _last_asked = time.monotonic()
    with SessionLocal() as db, tenancy.unscoped(db):  # may have been taken off, or marked as seen, meanwhile
        watch = db.get(models.BreachWatch, watch_id)
        before = read(watch) if watch else None
        if before is None:
            return False
        known = {breach["name"]: breach["new"] for breach in before["breaches"]}
        first = watch.checked_at is None
        watch.details = {**before, "breaches": [{**breach, "new": known.get(breach["name"], not first)} for breach in breaches]}
        watch.checked_at = models.utc_now()
        db.commit()
    return True


def run_due(pause: Callable[[float], None] = time.sleep) -> int:
    """For the app server's hourly job: everyone who wasn't checked in the last day, longest ago first."""
    if not enabled():
        return 0
    from .database import SessionLocal

    with SessionLocal() as db, tenancy.unscoped(db):
        due = list(db.scalars(
            select(models.BreachWatch.id)
            .where(or_(models.BreachWatch.checked_at.is_(None), models.BreachWatch.checked_at <= models.utc_now() - CHECK_EVERY))
            .order_by(models.BreachWatch.checked_at.is_not(None), models.BreachWatch.checked_at, models.BreachWatch.id).limit(MOST_AT_ONCE)
        ))
    done = 0
    for watch_id in due:
        try:
            done += check(watch_id, pause)
        except TooMany:
            logger.warning("Breach checks stopped for now: the plan's limit is reached")
            break
    return done


def _check_soon(watch_id: int) -> None:
    try:
        check(watch_id)
    except TooMany:
        pass  # the hourly job tries again


# -----------------------------------------
# Routes
# -----------------------------------------

router = APIRouter(prefix="/breach-watch", tags=["breach alerts"])
Address = Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, max_length=254, pattern=_ADDRESS)]


class WatchAdd(BaseModel):
    model_config = ConfigDict(extra="forbid")
    address: Address
    agreed: Literal[True]


class WatchCode(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(min_length=1, max_length=40)


class WatchChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    seen: Literal[True]


def read(watch: models.BreachWatch) -> dict | None:
    try:
        return watch.details
    except sealing.Unreadable as error:
        sealing.log_unreadable(error)
        return None


def mine(db: Session, user: models.User) -> list[models.BreachWatch]:
    return list(db.scalars(select(models.BreachWatch).where(models.BreachWatch.user_id == user.id).order_by(models.BreachWatch.id)))


def _describe(watch: models.BreachWatch) -> dict:
    details = read(watch)
    breaches = sorted((details or {}).get("breaches", []), key=lambda one: (one["new"], one["date"] or ""), reverse=True)
    return {
        "id": watch.id, "address": details and details["address"], "unreadable": details is None, "breaches": breaches,
        "agreed_at": watch.agreed_at, "checked_at": watch.checked_at,
    }


def _page(db: Session, user: models.User) -> dict:
    row = email_codes.waiting(db, user, email_codes.WATCH)
    return {
        "on": enabled(), "most": EACH, "watches": [_describe(watch) for watch in mine(db, user)],
        # Your own address, if it can be watched without another code.
        "proven": user.email if email_codes.proven(user) else None, "can_send": email_sender.delivery() == "sent",
        "waiting": None if row is None else {
            "address": row.new_address, "reference": email_codes.reference(row), "expires_at": row.expires_at,
            "tries_left": row.tries_left, "not_sent": email_codes.was_not_sent(row)},
    }


def _room_for(db: Session, user: models.User, address: str) -> None:
    watches = mine(db, user)
    if len(watches) >= EACH:
        raise HTTPException(409, f"You can watch {EACH} addresses. Take one off first.")
    if any((read(watch) or {}).get("address") == address for watch in watches):
        raise HTTPException(409, "You already watch that address.")


def _start(db: Session, user: models.User, address: str, agreed_at, audit: Audit) -> int:
    """The address is shown to be theirs."""
    watch = models.BreachWatch(user_id=user.id, agreed_at=agreed_at, details={
        "address": address, "proven_at": models.utc_now().isoformat(), "breaches": []})
    db.add(watch)
    db.flush()
    audit.log("auth.breach_watch_on", "Agreed to check an email address of theirs for data breaches", entity_type="user", entity_id=user.id)
    db.commit()
    return watch.id


def _get(db: Session, user: models.User, watch_id: int) -> models.BreachWatch:
    watch = db.scalar(select(models.BreachWatch).where(models.BreachWatch.id == watch_id, models.BreachWatch.user_id == user.id))
    if watch is None:
        raise HTTPException(404, "That address isn't watched any more.")
    return watch


@router.get("")
def read_watches(db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    return _page(db, user)


@router.post("", status_code=201)
def add_watch(
    payload: WatchAdd, request: Request, later: BackgroundTasks, db: Session = Depends(get_db),
    user: models.User = Depends(current_user), audit: Audit = Depends(get_audit),
):
    if not enabled():
        raise HTTPException(409, "Breach alerts aren't switched on here.")
    _room_for(db, user, payload.address)
    if payload.address == user.email and email_codes.proven(user):
        later.add_task(_check_soon, _start(db, user, payload.address, models.utc_now(), audit))
        return _page(db, user)
    if email_sender.delivery() != "sent":
        # A code that's only kept on this computer shows nothing about who reads that mailbox.
        raise HTTPException(409, email_codes.CANT_CONFIRM)
    if not plain_email(payload.address):
        raise HTTPException(422, "We can't send a code to that address.")
    client = _client_id(request)
    if wait := email_codes.retry_after(user, client):
        raise HTTPException(429, "Too many emails for now. Try again later.", headers={"Retry-After": str(wait)})
    email_codes.count(user, client)
    row = email_codes.start(db, user, email_codes.WATCH, payload.address)
    db.commit()
    email_codes.send(row.id)
    return _page(db, user)


@router.post("/code", status_code=201)
def finish_adding(
    payload: WatchCode, later: BackgroundTasks, db: Session = Depends(get_db),
    user: models.User = Depends(current_user), audit: Audit = Depends(get_audit),
):
    """The code from the email: now it's shown that they read that mailbox."""
    if not enabled():
        raise HTTPException(409, "Breach alerts aren't switched on here.")
    row = email_codes.waiting(db, user, email_codes.WATCH)
    address, agreed_at = (row.new_address, row.created_at) if row else ("", None)
    if row:
        _room_for(db, user, address)
    try:
        email_codes.spend(db, row, address, payload.code)
    except email_codes.Wrong as error:
        raise HTTPException(400, str(error)) from None
    except data_key.DataKeyError:
        raise HTTPException(503, "Codes can't be checked right now. Whoever runs this Security Hub can see why.") from None
    later.add_task(_check_soon, _start(db, user, address, agreed_at, audit))
    return _page(db, user)


@router.delete("/code")
def stop_adding(db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    email_codes.stop(db, user, email_codes.WATCH)
    db.commit()
    return _page(db, user)


@router.patch("/{watch_id}")
def mark_seen(watch_id: int, payload: WatchChange, db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    watch = _get(db, user, watch_id)
    details = read(watch)
    if details is None:
        raise HTTPException(409, "What was found can't be read here, so it can't be changed.")
    watch.details = {**details, "breaches": [{**breach, "new": False} for breach in details["breaches"]]}
    db.commit()
    return _describe(watch)


@router.delete("/{watch_id}", status_code=204)
def stop_watching(
    watch_id: int, db: Session = Depends(get_db), user: models.User = Depends(current_user), audit: Audit = Depends(get_audit),
):
    db.delete(_get(db, user, watch_id))
    audit.log("auth.breach_watch_off", "Stopped checking an email address of theirs for data breaches", entity_type="user", entity_id=user.id)
    db.commit()
    return Response(status_code=204)
