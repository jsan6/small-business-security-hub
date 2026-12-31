"""Password hashing, sessions and sign-in rate limiting."""

import hashlib
import ipaddress
import os
import re
import secrets
import threading
import time
from collections import Counter, defaultdict, deque
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from sqlalchemy import delete
from sqlalchemy.orm import Session

from . import models

# -----------------------------------------
# Settings
# -----------------------------------------

SESSION_COOKIE = "sh_session"
SESSION_LIFETIME = timedelta(days=14)

# Browsers only send cookies marked Secure over HTTPS. Leave this off for
# local http://localhost development and turn it on for any HTTPS deployment.
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "false").lower() in {"1", "true", "yes"}

# Every state-changing request must carry this header. Browsers cannot add a
# custom header to a cross-site request without a CORS preflight, and CORS only
# allows the app's own frontend, so other sites cannot forge requests that ride
# on the session cookie (CSRF).
CSRF_HEADER = "X-Requested-With"
CSRF_HEADER_VALUE = "SecurityHub"

PASSWORD_MIN_LENGTH = 12
PASSWORD_MAX_LENGTH = 256

# One plain address and nothing else: no comma, bracket, quote or space that a
# mail program would read as a name or as a second address, such as
# "x,victim@example.com". Letters of any alphabet are fine.
_EMAIL_LOCAL = r"[\w!#$%&'*+/=?^`{|}~-]+(?:\.[\w!#$%&'*+/=?^`{|}~-]+)*"
_EMAIL_LABEL = r"[^\W_](?:[\w-]*[^\W_])?"
EMAIL_PATTERN = re.compile(rf"{_EMAIL_LOCAL}@{_EMAIL_LABEL}(?:\.{_EMAIL_LABEL})+")


def plain_email(email: str) -> bool:
    return EMAIL_PATTERN.fullmatch(email) is not None


# -----------------------------------------
# Passwords
# -----------------------------------------

_hasher = PasswordHasher()  # Argon2id with the library's recommended costs

# Verified against when an email is unknown, so a failed sign-in takes about
# as long whether or not the account exists.
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))


def normalize_email(email: str) -> str:
    return email.strip().lower()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and bool(
            password_hash
        )
    except (VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


def password_problem(password: str, email: str | None = None) -> str | None:
    """A human-readable reason the password is not acceptable, or None."""
    if len(password) < PASSWORD_MIN_LENGTH:
        return f"Use at least {PASSWORD_MIN_LENGTH} characters."
    if len(password) > PASSWORD_MAX_LENGTH:
        return f"Use at most {PASSWORD_MAX_LENGTH} characters."
    if not password.strip():
        return "The password cannot be only spaces."
    if email and password.strip().lower() == normalize_email(email):
        return "The password cannot be your email address."
    return None


# -----------------------------------------
# Sessions
# -----------------------------------------

def _utc(value: datetime) -> datetime:
    # SQLite returns naive datetimes; they are stored in UTC.
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _token_id(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(db: Session, user: models.User) -> str:
    """Create a session and return the token to put in the cookie."""
    token = secrets.token_urlsafe(32)
    now = models.utc_now()

    db.add(
        models.UserSession(
            id=_token_id(token),
            user_id=user.id,
            created_at=now,
            expires_at=now + SESSION_LIFETIME,
            last_seen_at=now,
        )
    )

    return token


def session_for_token(db: Session, token: str | None) -> models.UserSession | None:
    if not token:
        return None

    session = db.get(models.UserSession, _token_id(token))

    if session is None:
        return None

    now = models.utc_now()

    if _utc(session.expires_at) <= now:
        db.delete(session)
        db.commit()
        return None

    # Avoid a write on every request.
    if now - _utc(session.last_seen_at) > timedelta(minutes=5):
        session.last_seen_at = now
        db.commit()

    return session


def delete_session(db: Session, token: str | None) -> None:
    if token:
        db.execute(
            delete(models.UserSession).where(
                models.UserSession.id == _token_id(token)
            )
        )


def delete_user_sessions(
    db: Session, user_id: int, keep_token: str | None = None
) -> None:
    statement = delete(models.UserSession).where(
        models.UserSession.user_id == user_id
    )

    if keep_token:
        statement = statement.where(models.UserSession.id != _token_id(keep_token))

    db.execute(statement)


def cookie_settings() -> dict:
    return {
        "key": SESSION_COOKIE,
        "httponly": True,
        "secure": COOKIE_SECURE,
        "samesite": "lax",
        "path": "/",
    }


# -----------------------------------------
# Sign-in rate limiting
# -----------------------------------------

def network_of(address: str) -> str:
    """What a limit should count as one place. One person can have billions of IPv6 addresses,
    all in the same /64, so those count together."""
    try:
        found = ipaddress.ip_address(address.partition("%")[0])
    except ValueError:
        return address
    if found.version == 6:
        found = found.ipv4_mapped or ipaddress.ip_network((found, 64), strict=False)
    return str(found)


class Try:
    """One password or code being checked. `wait`: seconds until another is allowed, or 0 if this one is."""

    def __init__(self, wait: int = 0):
        self.wait = wait
        self.was_wrong = False

    def wrong(self) -> None:
        self.was_wrong = True


class LoginLimiter:
    """Counts failed sign-ins per email and per client address (see network_of).

    Kept in memory, so it resets when the API restarts and is per process.
    That is enough to slow down password guessing against a single
    self-hosted instance.
    """

    LONGEST_CHECK = 30  # seconds to wait for tries that are still being checked

    def __init__(
        self,
        window_seconds: int = 15 * 60,
        max_per_email: int = 5,
        max_per_client: int = 20,
    ):
        self.window = window_seconds
        self.max_per_email = max_per_email
        self.max_per_client = max_per_client
        self._failures: dict[str, deque[float]] = defaultdict(deque)
        self._forget_at = 0.0
        # Tries being checked right now, by key. They take up a place, so many at
        # the same moment get no more than the limit.
        self._checking: Counter[str] = Counter()
        self._lock = threading.Lock()
        self._settled = threading.Condition(self._lock)

    def _recent(self, key: str, now: float) -> deque[float]:
        attempts = self._failures.get(key, deque())  # asking about someone doesn't remember them
        while attempts and attempts[0] <= now - self.window:
            attempts.popleft()
        return attempts

    def _forget_old(self, now: float) -> None:
        """Now and then, so a flood of made-up emails doesn't fill up the memory."""
        if now < self._forget_at:
            return
        self._forget_at = now + min(self.window, 15 * 60)
        for key in [key for key, attempts in self._failures.items() if not attempts or attempts[-1] <= now - self.window]:
            del self._failures[key]

    def retry_after(self, email: str, client: str) -> int:
        """Seconds until another attempt is allowed; 0 if allowed now."""
        now = time.monotonic()
        with self._lock:
            waits = []
            for key, limit in (
                (f"email:{email}", self.max_per_email),
                (f"client:{network_of(client)}", self.max_per_client),
            ):
                attempts = self._recent(key, now)
                if len(attempts) >= limit:
                    waits.append(attempts[0] + self.window - now)
            return max(1, int(max(waits)) + 1) if waits else 0

    def email_retry_after(self, email: str) -> int:
        """Seconds until this email may try again from anywhere; 0 if it isn't locked."""
        now = time.monotonic()
        with self._lock:
            attempts = self._recent(f"email:{email}", now)
            if len(attempts) < self.max_per_email:
                return 0
            return max(1, int(attempts[0] + self.window - now) + 1)

    def record_failure(self, email: str, client: str) -> None:
        now = time.monotonic()
        with self._lock:
            self._forget_old(now)
            self._failures[f"email:{email}"].append(now)
            self._failures[f"client:{network_of(client)}"].append(now)

    @contextmanager
    def trying(self, email: str, client: str | None = None) -> Iterator[Try]:
        """For checking a password or a code. The place is taken before it's checked:

            with limiter.trying(key, client) as attempt:
                if not attempt.wait and not right(...):
                    attempt.wrong()

        Only a wrong one counts. While tries that are still being checked fill the last
        places, another waits for them, so a right password is never refused because of them.
        """
        limits = {f"email:{email}": self.max_per_email}
        if client is not None:
            limits[f"client:{network_of(client)}"] = self.max_per_client
        attempt = Try(self._take_place(limits))
        try:
            yield attempt
        finally:
            if not attempt.wait:
                self._give_back_place(limits, attempt.was_wrong)

    def _take_place(self, limits: dict[str, int]) -> int:
        give_up = time.monotonic() + self.LONGEST_CHECK
        with self._settled:
            while True:
                now = time.monotonic()
                recent = {key: self._recent(key, now) for key in limits}
                waits = [recent[key][0] + self.window - now for key, limit in limits.items() if len(recent[key]) >= limit]
                if waits:
                    return max(1, int(max(waits)) + 1)
                if all(len(recent[key]) + self._checking[key] < limit for key, limit in limits.items()):
                    self._checking.update(limits.keys())
                    return 0
                if not self._settled.wait(give_up - now):
                    return 1

    def _give_back_place(self, limits: dict[str, int], was_wrong: bool) -> None:
        now = time.monotonic()
        with self._settled:
            if was_wrong:
                self._forget_old(now)
            for key in limits:
                self._checking[key] -= 1
                if self._checking[key] <= 0:
                    del self._checking[key]
                if was_wrong:
                    self._failures[key].append(now)
            self._settled.notify_all()

    def record_success(self, email: str) -> None:
        with self._lock:
            self._failures.pop(f"email:{email}", None)

    def reset(self) -> None:
        with self._lock:
            self._failures.clear()
            self._forget_at = 0.0


login_limiter = LoginLimiter()
