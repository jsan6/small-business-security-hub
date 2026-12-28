"""Leaked-password check: is a password on Have I Been Pwned's list?

How it works (k-anonymity):
1. Hash the password with SHA-1 (40 hex characters) and split it: the first
   5 characters (the prefix) and the other 35 (the suffix).
2. Ask https://api.pwnedpasswords.com/range/<prefix>. Only the prefix leaves
   this server. The reply lists the suffix of every leaked hash that starts
   with it, 800 to 1,000 lines with Add-Padding: true.
3. Look for our suffix in that list, here on the server.

Have I Been Pwned's terms: no key, no payment and no rate limit for this API,
and no attribution required (the privacy page credits them anyway).

Two rules this file keeps:
- An outage never blocks anyone. If the check can't answer within
  TIMEOUT_SECONDS, or answers with anything unexpected, the password is
  allowed and a warning is logged.
- Nothing about the password is logged, stored or kept: no password, hash,
  prefix or suffix. Errors are caught here and only their type is logged, so
  no message or traceback can carry them. HashParts hides its values from
  repr(). If error reporting (Sentry) is added, turn off its capture of local
  variables (include_local_variables=False), or scrub this module's functions
  (see docs/deploy.md).

The sign-in check (for passwords set before this existed) runs after the
sign-in response is sent. It gets only the HashParts, never the password,
and keeps a yes/no answer for that session in memory: one process only,
see docs/deploy.md.

PASSWORD_BREACH_CHECK=off turns it all off (for development or tests).
"""

import hashlib
import logging
import os
import re
import ssl
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPSConnection
from typing import Literal

logger = logging.getLogger("security_hub.password_check")

HOST = "api.pwnedpasswords.com"
USER_AGENT = "SecurityHub-PasswordCheck"
TIMEOUT_SECONDS = 2.0
# A padded reply is about 40 KB. Anything far bigger isn't a range reply.
MAX_REPLY_BYTES = 256 * 1024
# How long GET /auth/password-warning waits for a sign-in check that's still running.
WARNING_WAIT_SECONDS = 3.0

BREACHED_MESSAGE = (
    "This password has appeared in data breaches, so it's easy for attackers "
    "to guess. Please choose a different one."
)
UNAVAILABLE_MESSAGE = (
    "Couldn't reach the leaked-password check, so this password wasn't "
    "checked against known data breaches."
)

Result = Literal["found", "clear", "unavailable", "off"]

_LINE = re.compile(r"^[0-9A-F]{35}:\d+$")


def enabled() -> bool:
    return os.getenv("PASSWORD_BREACH_CHECK", "on").strip().lower() not in {"off", "0", "false", "no"}


def startup_warning() -> str | None:
    """For the server's startup output: Python can't make secure connections,
    so every check would quietly let passwords through.

    The python.org installer for Mac ships without trusted certificates until
    its "Install Certificates.command" is run. Some Linux systems keep their
    certificates in a folder that's only read when needed, so its count shows
    0; a non-empty folder there means all is well. No network is used.
    """
    if not enabled():
        return None
    if ssl.create_default_context().cert_store_stats().get("x509_ca", 0) > 0:
        return None
    capath = ssl.get_default_verify_paths().capath
    if capath and os.path.isdir(capath) and any(os.scandir(capath)):
        return None
    return (
        "WARNING: Python has no trusted certificates, so it can't make secure connections. "
        "The leaked-password check will let every password through, and the domain check's "
        "website tests and email won't work. On a Mac with Python from python.org, open "
        '"Install Certificates.command" in the Applications > Python folder. '
        "Set PASSWORD_BREACH_CHECK=off to hide this warning."
    )


class UnexpectedReply(Exception):
    """The service answered, but not with a range reply. Carries no reply text."""


class HashParts:
    """The two halves of a password's SHA-1 hash. Hidden from repr(), so they
    can't show up in a log line, a traceback or an error report."""

    __slots__ = ("prefix", "suffix")

    def __init__(self, prefix: str, suffix: str):
        self.prefix = prefix
        self.suffix = suffix

    def __repr__(self) -> str:
        return "HashParts(hidden)"


def hash_parts(password: str) -> HashParts:
    digest = hashlib.sha1(password.encode("utf-8")).hexdigest().upper()
    return HashParts(digest[:5], digest[5:])


def fetch_range(prefix: str) -> str:
    """The only network call: the reply for one 5-character prefix. Tests replace it."""
    connection = HTTPSConnection(HOST, timeout=TIMEOUT_SECONDS, context=ssl.create_default_context())
    try:
        connection.request("GET", f"/range/{prefix}", headers={
            "User-Agent": USER_AGENT,
            "Add-Padding": "true",
            "Accept": "text/plain",
        })
        reply = connection.getresponse()
        if reply.status != 200:
            raise UnexpectedReply()
        body = reply.read(MAX_REPLY_BYTES + 1)
        if len(body) > MAX_REPLY_BYTES:
            raise UnexpectedReply()
        return body.decode("ascii")
    finally:
        connection.close()


def _found(reply: str, suffix: str) -> bool:
    found = False
    for line in reply.splitlines():
        line = line.strip().upper()
        if not line:
            continue
        if not _LINE.match(line):
            raise UnexpectedReply()
        listed, count = line.split(":")
        # Padding lines always have a count of 0: they're not real matches.
        if listed == suffix and int(count) > 0:
            found = True
    return found


# A few threads, so the 2-second limit holds even if the connection hangs:
# we stop waiting, and the stuck request ends at its own socket timeout.
_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="password-check")


def check_parts(parts: HashParts) -> Result:
    if not enabled():
        return "off"
    try:
        reply = _pool.submit(fetch_range, parts.prefix).result(timeout=TIMEOUT_SECONDS)
        return "found" if _found(reply, parts.suffix) else "clear"
    except Exception as error:  # noqa: BLE001 - an outage must never block anyone
        # Only the type of error: its message or traceback could hold the hash.
        logger.warning("Leaked-password check unavailable (%s); password allowed", type(error).__name__)
        return "unavailable"


def check(password: str) -> Result:
    """For a password being set. Hashes it here; the password goes no further."""
    if not enabled():
        return "off"
    return check_parts(hash_parts(password))


# -----------------------------------------
# Passwords set before the check existed: checked after sign-in
# -----------------------------------------

class _SignInCheck:
    __slots__ = ("done", "found", "dismissed", "started")

    def __init__(self):
        self.done = threading.Event()
        self.found: bool | None = None
        self.dismissed = False
        self.started = time.monotonic()


# Session id (the SHA-256 the database stores) -> that sign-in's answer.
# Only a yes/no: no hash or prefix is kept. In memory, so one process only.
_sign_in_checks: dict[str, _SignInCheck] = {}
_lock = threading.Lock()
# Entries older than a session can be are dropped as new ones are added.
_KEEP_SECONDS = 31 * 24 * 3600


def start_sign_in_check(session_id: str) -> None:
    """Called during the sign-in request, so the app's question can wait for the answer."""
    now = time.monotonic()
    with _lock:
        for key in [k for k, v in _sign_in_checks.items() if now - v.started > _KEEP_SECONDS]:
            del _sign_in_checks[key]
        _sign_in_checks[session_id] = _SignInCheck()


def run_sign_in_check(session_id: str, parts: HashParts) -> None:
    """Runs after the sign-in response has been sent."""
    with _lock:
        entry = _sign_in_checks.get(session_id)
    if entry is None:
        return
    result = check_parts(parts)
    entry.found = True if result == "found" else False if result == "clear" else None
    entry.done.set()


def sign_in_warning(session_id: str | None) -> bool | None:
    """True if this session's password was found, False if not, None if unknown."""
    with _lock:
        entry = _sign_in_checks.get(session_id) if session_id else None
    if entry is None or entry.dismissed:
        return None if entry is None else False
    entry.done.wait(WARNING_WAIT_SECONDS)
    return entry.found


def dismiss_sign_in_warning(session_id: str | None) -> None:
    with _lock:
        entry = _sign_in_checks.get(session_id) if session_id else None
        if entry is not None:
            entry.dismissed = True


def forget_sign_in_check(session_id: str | None) -> None:
    """After a password change, the old answer no longer applies."""
    with _lock:
        _sign_in_checks.pop(session_id or "", None)


def reset() -> None:
    """For tests."""
    with _lock:
        _sign_in_checks.clear()
