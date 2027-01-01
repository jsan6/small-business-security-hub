"""App update watch: may an app on someone's Mac have a weakness attackers have used?

The Mac checker sends which of a few well-known apps are there, and their versions
(agent/checker/apps.py). Nothing about any other app.

CISA's list (weaknesses.py) names the app but not the version that fixes it, so this
can't say "out of date". It says "may be affected" when a weakness was listed AFTER the
app's version last changed here. Once the version changes, it's settled. So it can't say
anything about what was listed before the first report with that version: the page says so,
and nothing here is ever called safe or up to date. Weaknesses that were already years
old when they were listed are left out: a false alarm for everyone who updates.

It's all compared on this server. No app or version is sent on to anyone.
"""

import re
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models, schemas, sealing, weaknesses
from .tenancy import unscoped

# key: (name, [(maker, words of which one must start the product)]). The keys are the checker's.
_CHROMIUM = ("google", ("chromium", "chrome", "skia"))
_OFFICE = "microsoft"
APPS: dict[str, tuple[str, list[tuple[str, tuple[str, ...]]]]] = {
    "chrome": ("Google Chrome", [_CHROMIUM]),
    "edge": ("Microsoft Edge", [_CHROMIUM, (_OFFICE, ("edge",))]),
    "brave": ("Brave", [_CHROMIUM]),
    "opera": ("Opera", [_CHROMIUM]),
    "vivaldi": ("Vivaldi", [_CHROMIUM]),
    "firefox": ("Firefox", [("mozilla", ("firefox", "multiple products"))]),
    "thunderbird": ("Thunderbird", [("mozilla", ("thunderbird", "firefox and thunderbird", "multiple products"))]),
    "word": ("Microsoft Word", [(_OFFICE, ("office", "word"))]),
    "excel": ("Microsoft Excel", [(_OFFICE, ("office", "excel"))]),
    "powerpoint": ("Microsoft PowerPoint", [(_OFFICE, ("office", "powerpoint"))]),
    "outlook": ("Microsoft Outlook", [(_OFFICE, ("office", "outlook"))]),
    "acrobat": ("Adobe Acrobat", [("adobe", ("acrobat", "reader"))]),
    "acrobat_reader": ("Adobe Acrobat Reader", [("adobe", ("acrobat", "reader"))]),
    "whatsapp": ("WhatsApp", [("meta", ("whatsapp",))]),
    "teamviewer": ("TeamViewer", [("teamviewer", ("desktop", "teamviewer"))]),
    "virtualbox": ("VirtualBox", [("oracle", ("virtualbox",))]),
}
# Most of these apps update themselves within days. The page says it at once, the bell after this.
BELL_AFTER = timedelta(days=3)


def _today() -> date:
    return models.utc_now().date()


def save(db: Session, device: models.Device, apps: list[schemas.DeviceApp] | None) -> None:
    """Keep the newest versions, and since when each one is there. None: this checker doesn't look."""
    if apps is None:
        return
    row = of(db, device)
    before = (_read(row) or {}) if row else {}
    now = {}
    for app in apps:
        if app.key in APPS:  # a newer checker may know more apps than this server
            old = before.get(app.key)
            now[app.key] = old if old and old["version"] == app.version else {"version": app.version, "since": _today().isoformat()}
    if row is None:
        db.add(models.DeviceApps(device_id=device.id, apps=now))
    elif now != before:
        row.apps = now


def _read(row: models.DeviceApps) -> dict | None:
    try:
        return row.apps
    except sealing.Unreadable as error:
        sealing.log_unreadable(error)
        return None


def _is_recent(entry: dict) -> bool:
    """CISA also adds weaknesses that were fixed many years ago. "CVE-2010-…" says nothing about today's Firefox."""
    return entry["added"].year - int(entry["id"].split("-")[1]) <= 1


_OFFICE_APPS = {"word", "excel", "powerpoint", "outlook", "access", "publisher", "onenote", "visio"}


def _is_about(entry: dict, key: str) -> bool:
    product = entry["product"]
    if "android" in product or not any(
            entry["maker"] == maker and any(re.match(rf"{word}\b", product) for word in words) for maker, words in APPS[key][1]):
        return False
    # "Office" is the product of nearly all of them, and its title often says which app: an Outlook one isn't about Word.
    named = _OFFICE_APPS & set(re.findall(r"[a-z]+", entry["name"].lower())) if product.startswith("office") else set()
    return not named or key in named


def _newest_since(key: str, since: date, entries) -> dict | None:
    found = [entry for entry in entries if entry["added"] > since and _is_recent(entry) and _is_about(entry, key)]
    return max(found, key=lambda entry: (entry["added"], entry["id"])) if found else None


def of_all(db: Session) -> dict[int, models.DeviceApps]:
    """{device id: what's known about its apps}"""
    return {row.device_id: row for row in db.scalars(select(models.DeviceApps))}


def of(db: Session, device: models.Device) -> models.DeviceApps | None:
    return db.scalar(select(models.DeviceApps).where(models.DeviceApps.device_id == device.id))


def describe(row: models.DeviceApps | None) -> dict | None:
    """For the page. None: no report with apps yet."""
    apps = _read(row) if row else None
    if apps is None:
        return None
    entries = weaknesses.LIST.read() or []
    shown = []
    for key, about in apps.items():
        since = date.fromisoformat(about["since"])
        worst = _newest_since(key, since, entries)
        shown.append({
            "key": key, "name": APPS[key][0], "version": about["version"], "since": since,
            "may": {name: worst[name] for name in ("id", "name", "added")} if worst else None,
        })
    shown.sort(key=lambda app: (app["may"] is None, app["name"]))
    return {"list_date": weaknesses.list_date(), "apps": shown}


def to_remind(row: models.DeviceApps | None, today: date) -> list[dict]:
    return [app for app in (describe(row) or {"apps": []})["apps"]
            if app["may"] and app["may"]["added"] + BELL_AFTER <= today]


def anyone_uses() -> bool:
    """Whether this server needs the public list for apps."""
    from .database import SessionLocal

    with SessionLocal() as db, unscoped(db):
        return db.scalar(select(models.DeviceApps.id).limit(1)) is not None
