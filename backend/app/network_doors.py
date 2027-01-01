"""Which doors are open on one of your devices, and which of those are worth closing.

A "door" (a TCP port) is where a device listens for connections. The Mac does
the checking (agent/checker/network_doors.py), for one device at a time, and
only after an owner agreed to that check. It never sends anything through a
door, so an open one says that something listens there and nothing more.

What each kind of door is, and how to close it, is on the page
(frontend/src/data/networkDoors.ts). Whether it's a finding is decided here:

    risky     better closed, unless you use it. It counts in the score and the
              bell until it's closed or you say it's open on purpose.
    look      often fine, such as a settings page. Shown, never counted.
    expected  what this type of device is for, such as a camera's video.
"""

from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import checker_download, models, network, sealing

# The checker has the same list, and only ever checks its own (a test holds the two together).
DOORS = {
    21: "ftp", 22: "ssh", 23: "telnet", 2323: "telnet",
    80: "settings", 443: "settings", 8080: "settings", 8443: "settings",
    445: "files", 548: "files",
    554: "video", 8554: "video",
    1433: "database", 3306: "database", 5432: "database", 6379: "database", 9200: "database", 27017: "database",
    3389: "screen", 5900: "screen",
    49152: "upnp",
}
NOT_COUNTED = {"settings", "ssh", "upnp"}
EXPECTED = {"files": {"storage"}, "video": {"camera", "doorbell"}}

AGAIN_AFTER = timedelta(hours=1)
NEEDS_CHECKER = (0, 5, 0)

# The Mac refused before it touched the device, so asking again needn't wait. (It remembers the hour itself too.)
NOTHING_SENT = {"not_home", "vpn", "offline", "router_unknown", "gone", "not_by_itself", "doors_too_soon"}


# -----------------------------------------
# Asking
# -----------------------------------------

def give_up_on_old(db: Session, now: datetime) -> None:
    C = models.NetworkDoorCheck
    for state, since, lasts in (("waiting", C.asked_at, network.WAITING_LASTS), ("running", C.started_at, network.RUNNING_LASTS)):
        db.execute(
            update(C).where(C.state == state, since < now - lasts).values(state="problem", problem="no_answer")
            .execution_options(synchronize_session="fetch")
        )


def of(db: Session, device: models.NetworkDevice) -> models.NetworkDoorCheck | None:
    return db.scalar(select(models.NetworkDoorCheck).where(models.NetworkDoorCheck.device_id == device.id))


def busy(db: Session) -> models.NetworkDoorCheck | None:
    return db.scalar(select(models.NetworkDoorCheck).where(models.NetworkDoorCheck.state.in_(("waiting", "running"))).limit(1))


def mac_cannot(db: Session, place: models.NetworkHome) -> str | None:
    """Why the Mac that scans can't check any device. None if it can."""
    mac = db.scalar(select(models.NetworkMac).where(
        models.NetworkMac.device_id == place.device_id, models.NetworkMac.stop.is_(False)))
    if mac is None:
        return "no_mac"
    version = checker_download.parse_version(mac.checker_version)
    return None if version is not None and version >= NEEDS_CHECKER else "old_checker"


def cannot(device: models.NetworkDevice, seen: dict | None, place: models.NetworkHome) -> str | None:
    """Why this device can't be checked, in one word. None if it can."""
    if device.answer != "mine":
        return "not_mine"
    if seen is None:
        return "unreadable"
    if device.computer_id is not None and device.computer_id == place.device_id:
        return "this_mac"  # it can't look at itself from the outside
    if seen.get("stands_for"):
        return "extender"  # several devices answer for its address
    if not seen.get("hardware"):
        return "behind"
    return None


def ask(db: Session, device: models.NetworkDevice, user_id: int, now: datetime) -> bool:
    """Note that a person agreed to this one check. False if this device was checked less than an hour ago."""
    if of(db, device) is None:
        try:
            with db.begin_nested():
                db.add(models.NetworkDoorCheck(device_id=device.id, asked_at=now, state="problem", results={}))
        except IntegrityError:
            pass  # two clicks at the same moment: the other one made it
    C = models.NetworkDoorCheck
    return db.execute(  # one statement, so only one of the two counts
        update(C).where(C.device_id == device.id, C.state.not_in(("waiting", "running")))
        .where(C.started_at.is_(None) | (C.started_at <= now - AGAIN_AFTER))
        .values(state="waiting", problem=None, asked_at=now, agreed_by_user_id=user_id)
        .execution_options(synchronize_session="fetch")
    ).rowcount == 1


def next_for(db: Session, mac: models.Device, now: datetime) -> dict | None:
    """The device this Mac should check now, marked as running. None: nothing to do."""
    place = network.agreed(db)
    if place is None or place.device_id != mac.id:
        return None
    give_up_on_old(db, now)
    check = busy(db)
    if check is None or check.state != "waiting":
        return None
    device = db.get(models.NetworkDevice, check.device_id)
    seen = network.read(device)
    if cannot(device, seen, place):  # you changed your mind about whose it is
        check.state, check.problem = "problem", "gone"
        return None
    taken = db.execute(
        update(models.NetworkDoorCheck)
        .where(models.NetworkDoorCheck.id == check.id, models.NetworkDoorCheck.state == "waiting")
        .values(state="running", started_at=now).execution_options(synchronize_session=False)
    ).rowcount
    if taken != 1:
        return None
    db.refresh(check)
    return {"id": check.id, "hardware": seen["hardware"], "last_address": (seen.get("addresses") or [None])[0]}


# -----------------------------------------
# What it found
# -----------------------------------------

def read(check: models.NetworkDoorCheck | None) -> dict | None:
    if check is None:
        return None
    try:
        return check.results
    except sealing.Unreadable as error:
        sealing.log_unreadable(error)
        return None


def receive(check: models.NetworkDoorCheck, opened: list[int], answered: bool, now: datetime) -> None:
    check.results = {"open": sorted(opened), "answered": answered, "allowed": (read(check) or {}).get("allowed", [])}
    check.state, check.problem, check.results_at = "done", None, now


def allow(check: models.NetworkDoorCheck, kinds: list[str]) -> None:
    """These kinds of door are open on purpose; the others aren't."""
    check.results = {**(read(check) or {}), "allowed": sorted(set(kinds))}


def level(door: str, kind: str) -> str:
    if kind in EXPECTED.get(door, ()):
        return "expected"
    return "look" if door in NOT_COUNTED else "risky"


def found(check: models.NetworkDoorCheck | None, kind: str) -> dict | None:
    """The last results, for a device of this type. None: never checked. `answered` False: it stayed silent, which isn't "all closed"."""
    results = read(check)
    if not results or check.results_at is None:
        return None
    by_door: dict[str, list[int]] = {}
    for number in results["open"]:
        if number in DOORS:
            by_door.setdefault(DOORS[number], []).append(number)
    allowed = results.get("allowed", [])
    doors = [
        {"door": door, "numbers": numbers, "level": level(door, kind), "allowed": door in allowed}
        for door, numbers in by_door.items()
    ]
    order = {"risky": 0, "look": 1, "expected": 2}
    doors.sort(key=lambda item: (item["allowed"], order[item["level"]]))
    return {
        "at": check.results_at, "answered": results["answered"], "open": doors,
        "to_close": [item["door"] for item in doors if item["level"] == "risky" and not item["allowed"]],
    }


def describe(device: models.NetworkDevice, kind: str, check: models.NetworkDoorCheck | None, place: models.NetworkHome, now: datetime, mac: str | None = None) -> dict | None:
    """What the page shows about a device's doors. Only for what's yours."""
    if device.answer != "mine":
        return None
    wait = 0
    if check is not None and check.started_at is not None:
        wait = max(0, int((check.started_at + AGAIN_AFTER - now).total_seconds() + 0.999))
    return {
        "cannot": cannot(device, network.read(device), place) or mac,
        "state": check.state if check else None, "problem": check.problem if check else None,
        "again_in": wait, "found": found(check, kind),
    }
