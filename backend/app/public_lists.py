"""Public lists kept as files on this server, next to its data key: outside the folder with the code.

A whole list is downloaded and searched here, so nothing about anyone's devices
is ever sent out. Each list has a setting that turns its download "on" or "off".
"""

import logging
import os
import tempfile
import threading
import time
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from . import data_key

logger = logging.getLogger("security_hub")

TRY_AGAIN_AFTER = 24 * 3600
MOST_BYTES = 20 * 1024 * 1024


def folder() -> Path:
    chosen = os.getenv("SECURITY_HUB_LISTS_DIR", "").strip()
    return Path(chosen).expanduser().absolute() if chosen else data_key.key_path().parent / "lists"


def _fetch(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "SecurityHub"})
    with urllib.request.urlopen(request, timeout=60) as answer:
        # Only from the site it was asked from, over https: a redirect elsewhere isn't the list.
        if urlsplit(answer.url)[:2] != urlsplit(url)[:2]:
            raise ValueError("sent elsewhere")
        body = answer.read(MOST_BYTES + 1)
    if len(body) > MOST_BYTES:
        raise ValueError("too big")
    return body


@dataclass
class PublicList:
    file: str
    url: str
    setting: str  # the environment variable that turns downloading on or off
    every: int  # seconds
    fewest: int  # fewer entries than this is an error page, or cut short
    parse: Callable[[str], dict | list]
    called: str  # in the log
    normally: bool = False  # downloaded when the setting is missing
    _loaded: tuple | None = None
    _lock: threading.Lock = field(default_factory=threading.Lock)

    @property
    def path(self) -> Path:
        return folder() / self.file

    def changed_at(self) -> float | None:
        try:
            return self.path.stat().st_mtime
        except OSError:
            return None

    def read(self):
        """What's in it, or None without a list that can be read. Read again only when the file changes."""
        changed = self.changed_at()
        if changed is None:
            return None
        with self._lock:
            key = (str(self.path), changed)
            if self._loaded is None or self._loaded[0] != key:
                try:
                    found = self.parse(self.path.read_text(encoding="utf-8", errors="replace"))
                except (OSError, ValueError):
                    logger.warning("%s couldn't be read", self.called)
                    found = None
                self._loaded = (key, found)
            return self._loaded[1]

    def forget(self) -> None:
        self._loaded = None

    def downloading(self) -> bool:
        chosen = os.getenv(self.setting, "").strip().lower()
        return chosen == "on" if chosen else self.normally  # a misspelled setting is "off"

    def update(self, fetch=None, now: float | None = None) -> bool:
        """Download it if that's on and it's old enough. Never raises: an old list, or none, still works."""
        if not self.downloading():
            return False
        now = time.time() if now is None else now
        path = self.path
        tried = path.with_suffix(".tried")
        try:
            if path.exists() and now - path.stat().st_mtime < self.every:
                return False
            if tried.exists() and now - tried.stat().st_mtime < TRY_AGAIN_AFTER:
                return False
            path.parent.parent.mkdir(mode=0o700, parents=True, exist_ok=True)  # the data key's folder
            path.parent.mkdir(exist_ok=True)
            tried.touch()
            os.utime(tried, (now, now))
            body = (fetch or _fetch)(self.url)
            if len(self.parse(body.decode("utf-8", "replace"))) < self.fewest:
                raise ValueError("doesn't look like the list")
            handle, temporary = tempfile.mkstemp(dir=path.parent)
            with os.fdopen(handle, "wb") as file:
                file.write(body)
            os.replace(temporary, path)
            os.utime(path, (now, now))
            return True
        except Exception as error:  # noqa: BLE001 - nothing about this may stop the site
            logger.warning("%s couldn't be updated: %s", self.called, type(error).__name__)
            return False
