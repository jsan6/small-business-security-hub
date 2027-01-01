"""Two-step sign-in: a code from an authenticator app, or a recovery code.

Codes (TOTP, RFC 6238): HMAC-SHA1 of the 30-second time step under a shared
secret, cut to 6 digits. The code from one step either side is accepted too,
for clock drift, and a step can't be used twice (users.two_step_last_step),
not even by two requests at the same moment.
Candidates are compared with hmac.compare_digest, in constant time.

Recovery codes: 10 per person, 12 characters from an alphabet without look-
alikes, shown once as XXXX-XXXX-XXXX. Typed codes are tidied first (upper
case, spaces and dashes removed). Only a SHA-256 hash is stored; a code is
found by its hash AND the account signing in, in one UPDATE that also marks
it used, so nothing is compared character by character and a code can't be
spent twice or by someone else.

The halfway ticket: after a correct password, sign-in isn't finished until a
code is given. The ticket lives in an HttpOnly, SameSite=Strict cookie (never
a URL, body or browser storage) and here, in memory: 5 minutes, 5 tries. It
can only finish sign-in; every other route reads the session cookie, so it's
signed out there. One process only (docs/deploy.md). Wrong codes also count
per account, across tickets: 10 an hour.

The secret is encrypted in the database (sealing.py). If it can't be opened (a
lost key), two-step stays ON: app codes stop working, and recovery codes still do.
"""

import base64
import hashlib
import hmac
import logging
import secrets
import struct
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from urllib.parse import quote, urlencode

import segno
from fastapi import HTTPException, Response
from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import set_committed_value

from . import models, pwned_passwords, sealing, tenancy
from .security import COOKIE_SECURE, LoginLimiter

logger = logging.getLogger("security_hub")

ISSUER = "Security Hub"
STEP_SECONDS = 30
DIGITS = 6
DRIFT_STEPS = 1
RECOVERY_CODE_COUNT = 10
_RECOVERY_ALPHABET = "23456789ABCDEFGHJKMNPQRSTVWXYZ"  # no 0/O, 1/I/L, U

TICKET_COOKIE = "security_hub_two_step"
TICKET_SECONDS = 5 * 60
TICKET_TRIES = 5

# How long an owner has used two-step before they can turn it off for someone else. Whoever got into an
# owner's email could otherwise turn it on for themselves, and reach everyone's account a minute later.
OWNER_WAITS = timedelta(days=3)

# Wrong codes per account across all tickets, so starting again from the
# password can't be used to keep guessing: 10 an hour.
wrong_code_limiter = LoginLimiter(window_seconds=60 * 60, max_per_email=10, max_per_client=50)

WRONG_CODE = "That code isn't right. Check your authenticator app and try again."
CODE_NEEDED = "Enter the 6-digit code from your authenticator app, or a recovery code."
CANT_READ = (
    "Codes from your authenticator app can't be checked, because this site can't read your two-step key. "
    "Use a recovery code. If you have none, ask an owner, or whoever runs this site, to turn off two-step sign-in for you."
)
TOO_MANY = "Too many wrong codes. Try again later."
NO_STORE = {"Cache-Control": "no-store"}


def enabled(user: models.User) -> bool:
    # The stored value, not the opened one: a secret that can't be read must never turn two-step off.
    return user.two_step_enabled_at is not None and bool(user.two_step_secret_stored)


def readable_secret(user: models.User) -> str | None:
    """The secret, or None if there isn't one or it can't be opened."""
    try:
        return user.two_step_secret
    except sealing.Unreadable as error:
        sealing.log_unreadable(error)
        return None


def wrong_code(user: models.User) -> str:
    """What to say about a code that didn't work."""
    return CANT_READ if user.two_step_secret_stored and readable_secret(user) is None else WRONG_CODE


# -----------------------------------------
# Authenticator codes (TOTP)
# -----------------------------------------

def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def _key(secret: str) -> bytes:
    return base64.b32decode(secret + "=" * (-len(secret) % 8), casefold=True)


def code_at(secret: str, step: int, digits: int = DIGITS, digest=hashlib.sha1) -> str:
    mac = hmac.new(_key(secret), struct.pack(">Q", step), digest).digest()
    offset = mac[-1] & 0x0F
    number = struct.unpack(">I", mac[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(number % 10 ** digits).zfill(digits)


def current_step(now: float | None = None) -> int:
    return int((time.time() if now is None else now) // STEP_SECONDS)


def matching_step(secret: str, code: str, last_step: int | None, now: float | None = None) -> int | None:
    """The time step this code belongs to, if it's valid and not used before."""
    code = "".join(code.split())
    if len(code) != DIGITS or not code.isdecimal():  # not isdigit: that also says yes to "²"
        return None
    code = "".join(str(int(digit)) for digit in code)  # some keyboards type other digits, such as Arabic ones
    found = None
    step = current_step(now)
    # Check every candidate, so the time taken doesn't depend on which matched.
    for candidate in range(step - DRIFT_STEPS, step + DRIFT_STEPS + 1):
        if hmac.compare_digest(code_at(secret, candidate), code) and found is None:
            found = candidate
    if found is None or (last_step is not None and found <= last_step):
        return None
    return found


def setup_uri(secret: str, email: str) -> str:
    label = quote(f"{ISSUER}:{email}")
    query = urlencode({"secret": secret, "issuer": ISSUER, "algorithm": "SHA1", "digits": DIGITS, "period": STEP_SECONDS})
    return f"otpauth://totp/{label}?{query}"


def qr_image(uri: str) -> str:
    """The setup link as a QR code, drawn here with segno: an SVG data URI for an <img>.

    (svg_inline would leave out the xmlns an <img> needs to show it.)
    """
    return segno.make(uri, error="m").svg_data_uri(scale=5, border=2, dark="#0b1220", light="#ffffff")


def grouped(secret: str) -> str:
    """The key in groups of four, easier to type into an app."""
    return " ".join(secret[i:i + 4] for i in range(0, len(secret), 4))


# -----------------------------------------
# Recovery codes
# -----------------------------------------

def normalise_recovery_code(code: str) -> str:
    return "".join(ch for ch in code.upper() if ch not in " -\t\r\n")


def hash_recovery_code(code: str) -> str:
    return hashlib.sha256(normalise_recovery_code(code).encode()).hexdigest()


def new_recovery_codes(db: Session, user: models.User) -> list[str]:
    """Replace this person's recovery codes. Returns them, the only time they're seen."""
    db.execute(delete(models.RecoveryCode).where(models.RecoveryCode.user_id == user.id))
    codes = []
    for _ in range(RECOVERY_CODE_COUNT):
        raw = "".join(secrets.choice(_RECOVERY_ALPHABET) for _ in range(12))
        codes.append(f"{raw[:4]}-{raw[4:8]}-{raw[8:]}")
        db.add(models.RecoveryCode(user_id=user.id, code_hash=hash_recovery_code(raw)))
    return codes


def recovery_codes_left(db: Session, user: models.User) -> int:
    return db.scalar(
        select(func.count()).select_from(models.RecoveryCode)
        .where(models.RecoveryCode.user_id == user.id, models.RecoveryCode.used_at.is_(None))
    ) or 0


def _spend_recovery_code(db: Session, user: models.User, code: str) -> bool:
    """Only this account's unused code with this hash; marked used in the same statement."""
    spent = db.execute(
        update(models.RecoveryCode)
        .where(
            models.RecoveryCode.user_id == user.id,
            models.RecoveryCode.code_hash == hash_recovery_code(code),
            models.RecoveryCode.used_at.is_(None),
        )
        .values(used_at=models.utc_now())
        .execution_options(synchronize_session=False)
    ).rowcount
    return spent == 1


# -----------------------------------------
# Checking a code
# -----------------------------------------

def _use_step(db: Session, user: models.User, step: int) -> bool:
    """Use up this code's time step, in one statement: False if another request just did."""
    used = db.execute(
        update(models.User)
        .where(
            models.User.id == user.id,
            or_(models.User.two_step_last_step.is_(None), models.User.two_step_last_step < step),
        )
        .values(two_step_last_step=step)
        .execution_options(synchronize_session=False)
    ).rowcount
    if used == 1:
        set_committed_value(user, "two_step_last_step", step)
    return used == 1


def check_code(db: Session, user: models.User, code: str) -> str | None:
    """'app' or 'recovery' if the code is right (and then it's used up), else None."""
    code = (code or "").strip()
    if not code or not enabled(user):
        return None
    secret = readable_secret(user)
    step = matching_step(secret, code, user.two_step_last_step) if secret else None
    if step is not None and _use_step(db, user, step):
        return "app"
    if len(normalise_recovery_code(code)) == 12 and _spend_recovery_code(db, user, code):
        return "recovery"
    return None


def confirm(db: Session, user: models.User, code: str | None) -> str | None:
    """For sensitive actions: the code is needed only when two-step is on."""
    if not enabled(user):
        return None
    with wrong_code_limiter.trying(f"user:{user.id}") as attempt:
        if attempt.wait:
            raise HTTPException(429, TOO_MANY)
        if not code or not code.strip():
            raise HTTPException(400, CODE_NEEDED)
        used = check_code(db, user, code)
        if used is None:
            attempt.wrong()
            raise HTTPException(400, wrong_code(user))
        return used


def owner_waits_until(owner: models.User, now: datetime | None = None) -> datetime | None:
    """When this owner can turn it off for someone else. None: now."""
    until = _aware(owner.two_step_enabled_at) + OWNER_WAITS
    return until if (now or models.utc_now()) < until else None


def turn_off(db: Session, user: models.User) -> None:
    user.two_step_secret = None
    user.two_step_enabled_at = None
    user.two_step_last_step = None
    user.two_step_started_at = None
    db.execute(delete(models.RecoveryCode).where(models.RecoveryCode.user_id == user.id))


# -----------------------------------------
# Setting up: one key for 15 minutes
# -----------------------------------------

# Leaving Safari for the authenticator app can reload the page. Starting again
# within this long shows the same key, so the entry already added still works.
PENDING_SETUP = timedelta(minutes=15)


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def setup_pending(user: models.User, now: datetime | None = None) -> bool:
    """Off, with a setup started less than 15 minutes ago."""
    if enabled(user) or not user.two_step_secret_stored or user.two_step_started_at is None:
        return False
    return (now or models.utc_now()) - _aware(user.two_step_started_at) < PENDING_SETUP


def start_setup(user: models.User, now: datetime | None = None) -> str:
    """The secret to show: the pending one if it's recent, otherwise a new one."""
    if setup_pending(user, now) and (pending := readable_secret(user)):
        return pending
    secret = new_secret()
    user.two_step_secret = secret
    user.two_step_started_at = now or models.utc_now()
    user.two_step_last_step = None
    return secret


def clear_abandoned_setups(db: Session, now: datetime | None = None) -> int:
    """For the hourly job: pending secrets over 15 minutes old (or with no start
    time) are cleared. Accounts with two-step on are never touched."""
    cutoff = (now or models.utc_now()) - PENDING_SETUP
    with tenancy.unscoped(db):
        return db.execute(
            update(models.User)
            .where(
                models.User.two_step_enabled_at.is_(None),
                models.User.two_step_secret_stored.is_not(None),
                or_(models.User.two_step_started_at.is_(None), models.User.two_step_started_at < cutoff),
            )
            .values(two_step_secret_stored=None, two_step_started_at=None, two_step_last_step=None)
            .execution_options(synchronize_session=False)
        ).rowcount


def clean_up() -> int:
    """For the app server's hourly job."""
    from .database import SessionLocal

    with SessionLocal() as db:
        cleared = clear_abandoned_setups(db)
        db.commit()
        return cleared


# -----------------------------------------
# The halfway ticket
# -----------------------------------------

@dataclass
class Ticket:
    user_id: int
    email: str
    # The password's hash halves for the leaked-password check after sign-in.
    # Never the password. Hidden from repr() (pwned_passwords.HashParts).
    parts: "pwned_passwords.HashParts | None"
    # How the password was stored then. If that has changed, so has the password,
    # and the ticket no longer counts. Hidden from repr() too.
    password_hash: str
    expires: float = field(default_factory=lambda: time.monotonic() + TICKET_SECONDS)
    tries_left: int = TICKET_TRIES

    def __repr__(self) -> str:
        return f"Ticket(user_id={self.user_id})"


_tickets: dict[str, Ticket] = {}
_lock = threading.Lock()


def _ticket_id(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def start_ticket(response: Response, user: models.User, parts) -> None:
    token = secrets.token_urlsafe(32)
    now = time.monotonic()
    with _lock:
        for key in [k for k, t in _tickets.items() if t.expires <= now]:
            del _tickets[key]
        _tickets[_ticket_id(token)] = Ticket(user.id, user.email, parts, user.password_hash)
    response.set_cookie(
        TICKET_COOKIE, token, max_age=TICKET_SECONDS, httponly=True,
        secure=COOKIE_SECURE, samesite="strict", path="/",
    )


def ticket(token: str | None) -> Ticket | None:
    if not token:
        return None
    with _lock:
        found = _tickets.get(_ticket_id(token))
        if found is not None and found.expires <= time.monotonic():
            del _tickets[_ticket_id(token)]
            return None
        return found


def take_try(token: str) -> int | None:
    """One try at a code on this ticket, taken before the code is checked.

    Returns the tries left after it, or None if there was none to take. The last one ends the ticket.
    """
    with _lock:
        found = _tickets.get(_ticket_id(token))
        if found is None:
            return None
        found.tries_left -= 1
        if found.tries_left <= 0:
            del _tickets[_ticket_id(token)]
        return found.tries_left


def end_ticket(response: Response, token: str | None) -> None:
    if token:
        with _lock:
            _tickets.pop(_ticket_id(token), None)
    response.delete_cookie(TICKET_COOKIE, path="/", httponly=True, secure=COOKIE_SECURE, samesite="strict")


def reset() -> None:
    """For tests."""
    with _lock:
        _tickets.clear()
    wrong_code_limiter.reset()
