"""Which networks you said are yours, kept on this Mac.

The checker only ever scans a network whose router (its hardware address) and
address range are both in this list. A network gets onto it one way: you clicked
"This is my home network" in Security Hub while this Mac was connected to it.

The list lives here, so Security Hub can't name another network to scan. All it
can do is pass on your click, which counts for 10 minutes. It also remembers when it last scanned, so
the limit on how often holds even if Security Hub asks too much.

    ~/Library/Application Support/SecurityHub/network.json   (only you can read it)
"""

from __future__ import annotations

import json
import os
import tempfile
import time
from pathlib import Path
from typing import List, Optional

from .network_here import Network

LEAST_SECONDS_BETWEEN_SCANS = 5 * 60
# An extender can show the same home with a different router address, and routers get replaced.
MOST_HOMES = 3


def path(home: Optional[Path] = None) -> Path:
    return (home or Path.home()) / "Library" / "Application Support" / "SecurityHub" / "network.json"


def _entry(network: Network) -> dict:
    return {"router": network.router_hardware, "range": str(network.range)}


class Memory:
    def __init__(self, file: Optional[Path] = None):
        self.file = file or path()
        self.homes: List[dict] = []
        self.last_scan_at: float = 0
        try:
            saved = json.loads(self.file.read_text())
            self.homes = [
                {"router": item["router"], "range": item["range"]} for item in saved["homes"]
                if isinstance(item["router"], str) and isinstance(item["range"], str)
            ][:MOST_HOMES]
            self.last_scan_at = float(saved.get("last_scan_at") or 0)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            # Missing or damaged: no home is known, so nothing is scanned until you say so again.
            self.homes = []

    def is_home(self, network: Network) -> bool:
        return _entry(network) in self.homes

    def remember(self, network: Network) -> None:
        entry = _entry(network)
        self.homes = ([entry] + [item for item in self.homes if item != entry])[:MOST_HOMES]
        self._save()

    def wait(self, now: Optional[float] = None) -> int:
        """Seconds until another scan is allowed. 0: now."""
        now = time.time() if now is None else now
        since = now - self.last_scan_at
        if since < 0:  # the clock was put back: don't get stuck
            return 0
        return max(0, int(LEAST_SECONDS_BETWEEN_SCANS - since + 0.999))

    def scanned(self, now: Optional[float] = None) -> None:
        self.last_scan_at = time.time() if now is None else now
        self._save()

    def forget(self) -> bool:
        """Forget every network. True if there was something to forget."""
        if self.homes and self.wait():
            # Turning it off and on again mustn't get around the five minutes.
            self.homes = []
            self._save()
            return True
        self.homes, self.last_scan_at = [], 0
        try:
            self.file.unlink()
            return True
        except FileNotFoundError:
            return False

    def _save(self) -> None:
        self.file.parent.mkdir(parents=True, exist_ok=True)
        handle, temporary = tempfile.mkstemp(dir=self.file.parent, prefix=".network.")  # made readable by you only
        try:
            with os.fdopen(handle, "w") as file:
                json.dump({"homes": self.homes, "last_scan_at": self.last_scan_at}, file)
            os.replace(temporary, self.file)
        except BaseException:
            if os.path.exists(temporary):
                os.unlink(temporary)
            raise
