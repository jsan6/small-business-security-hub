"""Who made a device, from the first half of its hardware address.

`maker(...)` is the only way in. In this order:
  1. a private (made-up) address: no maker, and it's never looked up;
  2. the public IEEE list, kept on this server;
  3. what the device says about itself;
  4. None: the page says "Maker unknown".

The list is a file next to the database's folder (never in the repository). The
whole list is downloaded and searched here, so no address is ever sent out.
Downloading is OFF unless SECURITY_HUB_MAKER_LIST=on, until its terms have been
checked, and then happens at most once a month.
"""

import csv
import io
import logging
import os
import re
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

from .database import BACKEND_DIR

logger = logging.getLogger("security_hub")

LIST_URL = "https://standards-oui.ieee.org/oui/oui.csv"
DOWNLOAD_EVERY = 30 * 24 * 3600
TRY_AGAIN_AFTER = 24 * 3600
MOST_BYTES = 20 * 1024 * 1024
MOST_LENGTH = 120

_lock = threading.Lock()
_loaded: tuple[float, dict[str, str]] | None = None


def list_path() -> Path:
    return Path(os.getenv("SECURITY_HUB_LISTS_DIR", BACKEND_DIR / "lists")) / "makers.csv"


def is_private(hardware: str | None) -> bool:
    """True for an address the device made up, so it can't be followed from one Wi-Fi to the next."""
    return bool(hardware) and bool(int(hardware[:2], 16) & 2)


def parse(text: str) -> dict[str, str]:
    """{"001A2B": "Example Inc."} from the IEEE's file (Registry, Assignment, Organization Name, Organization Address)."""
    found = {}
    for row in csv.reader(io.StringIO(text)):
        if len(row) >= 3 and row[0] == "MA-L" and re.fullmatch(r"[0-9A-Fa-f]{6}", row[1]):
            name = tidy(row[2])
            if name and name.lower() != "private":
                found[row[1].upper()] = name
    return found


def tidy(name: str | None) -> str | None:
    """ "NETGEAR" stays; "Example Technologies Co.,Ltd." loses its ending."""
    text = " ".join("".join(char if char.isprintable() else " " for char in name or "").split())
    before = None
    while text != before:
        before = text
        text = re.sub(
            r"[\s,.]+(inc|llc|ltd|limited|corp|corporation|co|gmbh|ag|s\.?a|b\.?v|company|incorporated)\.?$", "", text, flags=re.I,
        ).strip(" ,")
    return text[:MOST_LENGTH] or None


def _list() -> dict[str, str]:
    global _loaded
    try:
        changed = list_path().stat().st_mtime
    except OSError:
        return {}
    with _lock:
        if _loaded is None or _loaded[0] != changed:
            try:
                _loaded = (changed, parse(list_path().read_text(encoding="utf-8", errors="replace")))
            except OSError:
                return {}
        return _loaded[1]


def forget() -> None:
    global _loaded
    _loaded = None


def maker(hardware: str | None, announced: str | None = None) -> str | None:
    if hardware and not is_private(hardware):
        if found := _list().get(hardware.replace(":", "").upper()[:6]):
            return found
    return tidy(announced)


# -----------------------------------------
# Keeping the list up to date
# -----------------------------------------

def downloading() -> bool:
    return os.getenv("SECURITY_HUB_MAKER_LIST", "").strip().lower() == "on"


def _fetch(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "SecurityHub"})
    with urllib.request.urlopen(request, timeout=60) as answer:
        body = answer.read(MOST_BYTES + 1)
    if len(body) > MOST_BYTES:
        raise ValueError("too big")
    return body


def update(fetch=_fetch, now: float | None = None) -> bool:
    """Download the list if that's on and it's a month old. Never raises: an old list, or none, still works."""
    if not downloading():
        return False
    now = time.time() if now is None else now
    path = list_path()
    tried = path.with_suffix(".tried")
    try:
        if path.exists() and now - path.stat().st_mtime < DOWNLOAD_EVERY:
            return False
        if tried.exists() and now - tried.stat().st_mtime < TRY_AGAIN_AFTER:
            return False
        path.parent.mkdir(parents=True, exist_ok=True)
        tried.touch()
        os.utime(tried, (now, now))
        body = fetch(LIST_URL)
        if len(parse(body.decode("utf-8", "replace"))) < 1000:  # an error page, or cut short
            raise ValueError("doesn't look like the list")
        handle, temporary = tempfile.mkstemp(dir=path.parent)
        with os.fdopen(handle, "wb") as file:
            file.write(body)
        os.replace(temporary, path)
        os.utime(path, (now, now))
        return True
    except Exception as error:  # noqa: BLE001 - nothing about this may stop the site
        logger.warning("The list of device makers couldn't be updated: %s", type(error).__name__)
        return False
