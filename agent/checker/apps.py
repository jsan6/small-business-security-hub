"""The versions of a few well-known apps, so Security Hub can say when one may have a known weakness.

Only the apps in this list are looked for, and only in the two Applications folders. For
each one that's there: which one it is, and its version. Nothing else about it, and nothing
about any other app: not its name, and not that it exists. The app isn't opened.
"""

from __future__ import annotations

import os
import plistlib
import re
from typing import Callable, Dict, List, Optional

# The keys are the server's too: backend/app/app_watch.py. tests/test_app_watch.py there compares them.
APPS = (
    ("chrome", "Google Chrome.app"),
    ("edge", "Microsoft Edge.app"),
    ("brave", "Brave Browser.app"),
    ("opera", "Opera.app"),
    ("vivaldi", "Vivaldi.app"),
    ("firefox", "Firefox.app"),
    ("thunderbird", "Thunderbird.app"),
    ("word", "Microsoft Word.app"),
    ("excel", "Microsoft Excel.app"),
    ("powerpoint", "Microsoft PowerPoint.app"),
    ("outlook", "Microsoft Outlook.app"),
    ("acrobat", "Adobe Acrobat DC/Adobe Acrobat.app"),
    ("acrobat_reader", "Adobe Acrobat Reader.app"),
    ("whatsapp", "WhatsApp.app"),
    ("teamviewer", "TeamViewer.app"),
    ("virtualbox", "VirtualBox.app"),
)
FOLDERS = ("/Applications", "~/Applications")
LARGEST = 1024 * 1024  # an Info.plist is a few KB
_VERSION = re.compile(r"[0-9][0-9A-Za-z.\-]{0,39}")


def _read_info(app: str) -> Optional[Dict]:
    """The app's own description of itself, or None if the app isn't there."""
    try:
        with open(os.path.join(os.path.expanduser(app), "Contents", "Info.plist"), "rb") as file:
            data = file.read(LARGEST + 1)
    except OSError:
        return None
    if len(data) > LARGEST:
        return {}
    try:
        found = plistlib.loads(data)
    except Exception:  # noqa: BLE001 - a broken file is "no version", whatever is wrong with it
        return {}
    return found if isinstance(found, dict) else {}


def installed(read: Callable[[str], Optional[Dict]] = _read_info) -> List[Dict[str, str]]:
    """[{key, version}] for the apps above that are here. One without a readable version is left out."""
    found = []
    for key, name in APPS:
        for folder in FOLDERS:
            info = read(f"{folder}/{name}")
            if info is None:
                continue
            version = info.get("CFBundleShortVersionString")
            if isinstance(version, str) and _VERSION.fullmatch(version.strip()):
                found.append({"key": key, "version": version.strip()})
                break
    return found
