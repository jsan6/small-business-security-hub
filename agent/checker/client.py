"""Talking to Security Hub: pairing this device, sending reports, and keeping its token.

Requests only ever go to the address given when pairing. Without network
scanning there are two kinds, both POSTs: /api/devices/pair and
/api/devices/reports, and what's sent is exactly the report the checker prints
without --pretty. Turning on network scanning adds two more, which
network_run.py describes.

The device token lives in the macOS Keychain, as one generic password item
(service "Security Hub device checker", account = the server address). That
item is the only thing the checker stores unless you turn on network scanning
(network_home.py), and only when you pair.
"""

from __future__ import annotations

import ipaddress
import json
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from typing import Callable, Optional, Tuple

from . import CHECKER_VERSION

REQUEST_TIMEOUT = 30  # seconds
KEYCHAIN_SERVICE = "Security Hub device checker"
SECURITY = "/usr/bin/security"
CSRF_HEADER = ("X-Requested-With", "SecurityHub")  # required by the API on every POST


class ClientError(Exception):
    """A problem to show the person, in plain words."""


# -----------------------------------------
# The server address
# -----------------------------------------

def _is_local(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def normalize_server(server: str) -> str:
    """Check the address people paste from the Devices page, e.g. "https://hub.example.com".

    HTTPS is required, except for this computer itself (localhost), so the
    device token never crosses a network unencrypted.
    """
    text = server.strip().rstrip("/")
    parts = urllib.parse.urlsplit(text)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ClientError(f"{server!r} isn't a web address. Copy it from the Devices page, e.g. https://hub.example.com")
    if parts.username or parts.password or parts.query or parts.fragment:
        raise ClientError("The server address shouldn't contain a user name, password, ? or #.")
    if parts.scheme == "http" and not _is_local(parts.hostname):
        raise ClientError(
            "Use an https:// address. Plain http:// is only allowed for this computer (localhost), "
            "so the device's token isn't sent over the network unencrypted."
        )
    if any(char in text for char in ' "\\'):
        raise ClientError("The server address can't contain spaces, quotes or backslashes.")
    if text.endswith("/api"):
        text = text[: -len("/api")]
    return text


def api_url(server: str, path: str) -> str:
    return f"{server}/api{path}"


# -----------------------------------------
# HTTP
# -----------------------------------------

class _NoRedirects(urllib.request.HTTPRedirectHandler):
    """urllib would copy the Authorization header to wherever a redirect points."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ClientError(f"The server redirected to {newurl}. Check the address on the Devices page.")


_opener = urllib.request.build_opener(_NoRedirects())


def post_json(url: str, payload: dict, token: Optional[str] = None, timeout: float = REQUEST_TIMEOUT) -> dict:
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": f"SecurityHubChecker/{CHECKER_VERSION}",
        CSRF_HEADER[0]: CSRF_HEADER[1],
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, data=json.dumps(payload).encode(), headers=headers, method="POST")
    try:
        with _opener.open(request, timeout=timeout) as response:
            body = response.read()
    except urllib.error.HTTPError as error:
        raise ClientError(_error_message(error)) from None
    except urllib.error.URLError as error:
        raise ClientError(f"Couldn't reach Security Hub at {url}: {error.reason}") from None
    except (TimeoutError, OSError) as error:
        raise ClientError(f"Couldn't reach Security Hub at {url}: {error}") from None
    try:
        return json.loads(body or b"{}")
    except ValueError:
        raise ClientError(f"Security Hub sent back something unexpected from {url}.") from None


def _error_message(error: urllib.error.HTTPError) -> str:
    try:
        detail = json.loads(error.read() or b"{}").get("detail")
    except (ValueError, AttributeError):
        detail = None
    if isinstance(detail, list):  # FastAPI validation errors
        detail = "; ".join(str(item.get("msg", item)) for item in detail[:3] if isinstance(item, dict))
    return f"Security Hub said no ({error.code}): {detail or error.reason}"


# -----------------------------------------
# The Keychain
# -----------------------------------------

Run = Callable[..., subprocess.CompletedProcess]

NOT_IN_KEYCHAIN = 44  # what `security` exits with when there's no such item


def _security(args, run: Run, stdin: Optional[str] = None) -> subprocess.CompletedProcess:
    return run(
        [SECURITY, *args], shell=False, timeout=15, capture_output=True, text=True,
        input=stdin, stdin=None if stdin is not None else subprocess.DEVNULL,
    )


def save_pairing(server: str, token: str, run: Run = subprocess.run) -> None:
    """Keep the token in the login Keychain, replacing any earlier pairing.

    Sent through `security -i` on stdin, so the token never appears in the
    list of running processes (as it would as a command-line argument).
    """
    forget_pairing(run)
    if any(char in token for char in ' "\\\n'):
        raise ClientError("The server sent a token in an unexpected format.")
    command = (
        f'add-generic-password -U -s "{KEYCHAIN_SERVICE}" -l "{KEYCHAIN_SERVICE}" '
        f'-a "{server}" -w "{token}"\n'
    )
    result = _security(["-i"], run, stdin=command)
    if result.returncode != 0 or "error" in (result.stderr or "").lower():
        raise ClientError(f"Couldn't save to the Keychain: {(result.stderr or '').strip() or result.returncode}")


def load_pairing(run: Run = subprocess.run) -> Optional[Tuple[str, str]]:
    """(server, token) if this Mac is paired, else None."""
    found = _security(["find-generic-password", "-s", KEYCHAIN_SERVICE], run)
    if found.returncode != 0:
        return None
    server = None
    for line in found.stdout.splitlines():
        line = line.strip()
        if line.startswith('"acct"<blob>="') and line.endswith('"'):
            server = line[len('"acct"<blob>="'):-1]
    token = _security(["find-generic-password", "-s", KEYCHAIN_SERVICE, "-w"], run)
    if not server or token.returncode != 0 or not token.stdout.strip():
        return None
    return server, token.stdout.strip()


def is_unpaired(run: Run = subprocess.run) -> bool:
    """True only if macOS says there's no pairing. A Keychain that's locked, or busy, isn't the same thing."""
    return _security(["find-generic-password", "-s", KEYCHAIN_SERVICE], run).returncode == NOT_IN_KEYCHAIN


def forget_pairing(run: Run = subprocess.run) -> bool:
    """Delete this checker's Keychain item(s). True if there was one."""
    removed = False
    for _ in range(10):  # more than one only if something went wrong before
        if _security(["delete-generic-password", "-s", KEYCHAIN_SERVICE], run).returncode != 0:
            break
        removed = True
    return removed


# -----------------------------------------
# Pairing and sending
# -----------------------------------------

def pair(server: str, code: str, report: dict, run: Run = subprocess.run, post=post_json) -> dict:
    """Trade a one-time code for a token, send the first report, and save the token."""
    server = normalize_server(server)
    answer = post(api_url(server, "/devices/pair"), {"code": code, "report": report})
    token = answer.get("token")
    if not isinstance(token, str) or not token.startswith("shd_"):
        raise ClientError("Security Hub didn't send back a device token.")
    try:
        save_pairing(server, token, run)
    except ClientError as error:
        raise ClientError(
            f"{error} This Mac now shows on the Devices page but can't send reports: remove it there "
            "and pair again."
        ) from None
    return {"server": server, "name": answer.get("name"), "device_id": answer.get("device_id")}


def send(report: dict, run: Run = subprocess.run, post=post_json) -> str:
    """Send a report with the saved token. Returns the server address."""
    pairing = load_pairing(run)
    if pairing is None:
        raise ClientError(
            "This Mac isn't paired yet. On the Devices page, click Add a device and run the command it shows."
        )
    server, token = pairing
    try:
        post(api_url(server, "/devices/reports"), report, token=token)
    except ClientError as error:
        if "(401)" in str(error):
            raise ClientError(
                "Security Hub doesn't recognise this Mac any more (it may have been removed). "
                "Pair it again from the Devices page."
            ) from None
        raise
    return server
