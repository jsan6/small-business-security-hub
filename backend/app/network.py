"""The home network: receiving what a Mac's scan found, and keeping it.

The Mac does the looking (agent/checker/network_scan.py). This side matches
each thing found with what's already known, without ever keeping a readable
hardware address: the encrypted ones are opened in memory and compared.

A device is recognized by its hardware address. One behind an extender that
hides that address is recognized by the name it announces, or else by its
address on the network, which can change. "Same device as..." joins two.
"""

from datetime import datetime, timedelta

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from . import makers, models, network_types, score, sealing, weaknesses

SCAN_EVERY = timedelta(hours=6)
SCAN_EVERY_FIRST_DAY = timedelta(hours=2)   # while fewer were found than you said
ASK_AGAIN_AFTER = timedelta(minutes=5)      # between scans a person asks for
WAITING_LASTS = timedelta(minutes=10)       # then the request, and "this is my home network", no longer counts
RUNNING_LASTS = timedelta(minutes=5)
QUIET_AFTER = timedelta(minutes=5)          # no check-in for this long: the Mac is asleep, off or not set up
FIRST_DAY = timedelta(days=1)
FORGET_AFTER = timedelta(days=90)
NOT_SURE_AGAIN_AFTER = timedelta(days=7)
MOST_DEVICES = 500
# Answers that are about one router, not about you or your home.
ABOUT_ROUTER = {"router", "admin_password", "updates", "wifi_security", "guest", "wps", "upnp", "file_sharing"}
MOST_NAMES = 30  # simple names to give devices to
SCANS_KEPT = 50

# The Mac never sent anything on the network, so asking again needn't wait.
NOTHING_SENT = {"not_home", "vpn", "offline", "router_unknown", "too_soon", "no_answer"}


def home(db: Session) -> models.NetworkHome | None:
    return db.scalar(select(models.NetworkHome))


def agreed(db: Session) -> models.NetworkHome | None:
    found = home(db)
    return found if found and found.agreed_at else None


def latest_scan(db: Session, *states: str) -> models.NetworkScan | None:
    query = select(models.NetworkScan).order_by(models.NetworkScan.id.desc()).limit(1)
    return db.scalar(query.where(models.NetworkScan.state.in_(states)) if states else query)


# -----------------------------------------
# Asking for a scan
# -----------------------------------------

def give_up_on_old_scans(db: Session, now: datetime) -> None:
    """A request the Mac never picked up, or a scan it never finished."""
    S = models.NetworkScan
    for state, since, lasts in (("waiting", S.asked_at, WAITING_LASTS), ("running", S.started_at, RUNNING_LASTS)):
        db.execute(
            update(S).where(S.state == state, since < now - lasts)
            .values(state="problem", problem="no_answer", finished_at=now)
            .execution_options(synchronize_session="fetch")
        )


def seconds_to_wait(place: models.NetworkHome, now: datetime) -> int:
    if place.asked_at is None:
        return 0
    return max(0, int((place.asked_at + ASK_AGAIN_AFTER - now).total_seconds() + 0.999))


def ask(db: Session, place: models.NetworkHome, user_id: int, now: datetime, this_is_home: bool) -> models.NetworkScan | None:
    """Note that a person wants a scan. None if one was asked for less than five minutes ago."""
    claimed = db.execute(  # one statement, so two clicks at the same moment can't both count
        update(models.NetworkHome)
        .where(models.NetworkHome.id == place.id)
        .where(models.NetworkHome.asked_at.is_(None) | (models.NetworkHome.asked_at <= now - ASK_AGAIN_AFTER))
        .values(asked_at=now)
        .execution_options(synchronize_session=False)
    ).rowcount
    if claimed != 1:
        return None
    db.refresh(place)
    # The newest request counts: an older one still waiting is replaced.
    db.execute(delete(models.NetworkScan).where(models.NetworkScan.state == "waiting"))
    scan = models.NetworkScan(
        device_id=place.device_id, asked_at=now, asked_by_user_id=user_id, this_is_home=this_is_home, state="waiting",
    )
    db.add(scan)
    return scan


def looking_for_more(db: Session, place: models.NetworkHome, now: datetime) -> bool:
    """On the first day, while fewer were found than you said there are: look more often."""
    expected = (place.answers or {}).get("count")
    first = place.first_scan_at
    return bool(expected and first and now - first < FIRST_DAY and count_devices(db) < expected)


def due_by_itself(db: Session, place: models.NetworkHome, now: datetime) -> bool:
    """Is it time for a scan nobody asked for? Only after a first one worked."""
    first = place.first_scan_at
    if first is None:
        return False
    newest = latest_scan(db)
    if newest is None:
        return True
    every = SCAN_EVERY_FIRST_DAY if looking_for_more(db, place, now) else SCAN_EVERY
    return newest.state not in ("waiting", "running") and now - newest.asked_at >= every


def next_for(db: Session, device: models.Device, state: str, now: datetime) -> models.NetworkScan | None:
    """The scan this Mac should do now, marked as running. None: nothing to do."""
    place = agreed(db)
    if place is None or place.device_id != device.id:
        return None
    give_up_on_old_scans(db, now)
    waiting = latest_scan(db, "waiting")
    if waiting is None and state == "home" and due_by_itself(db, place, now):
        waiting = models.NetworkScan(device_id=device.id, asked_at=now, state="waiting", this_is_home=False)
        db.add(waiting)
        db.flush()
    if waiting is None or waiting.device_id != device.id:
        return None
    taken = db.execute(
        update(models.NetworkScan)
        .where(models.NetworkScan.id == waiting.id, models.NetworkScan.state == "waiting")
        .values(state="running", started_at=now)
        .execution_options(synchronize_session=False)
    ).rowcount
    if taken != 1:
        return None
    db.refresh(waiting)
    return waiting


def count_devices(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(models.NetworkDevice)) or 0


# -----------------------------------------
# What a scan found
# -----------------------------------------

def read(device: models.NetworkDevice) -> dict | None:
    """What's known about a device, or None if it can't be opened (the data key is missing)."""
    try:
        return device.seen
    except sealing.Unreadable as error:
        sealing.log_unreadable(error)
        return None


def _entries(found: list[dict]):
    """Every device, one by one: those behind an extender after the extender itself."""
    for item in found:
        # An extender answers for every address behind it. Its own isn't among them, or can't be told apart.
        others = {hidden["address"] for hidden in item["behind"]}
        own = [address for address in item["addresses"] if address not in others]
        yield {**item, "addresses": own, "through": None, "stands_for": len(others)}
        for hidden in item["behind"]:
            yield {
                **hidden, "addresses": [hidden["address"]], "hardware": None, "through": item["hardware"],
                "router": False, "this_mac": False, "ipv6": False, "stands_for": 0,
            }


def _identities(seen: dict) -> list[dict]:
    return [seen, *seen.get("also", ())]


class _Known:
    """The devices this workspace already has, opened once."""

    def __init__(self, db: Session):
        self.rows = [(row, seen) for row in db.scalars(select(models.NetworkDevice).order_by(models.NetworkDevice.id))
                     if (seen := read(row)) is not None]
        self.used: set[int] = set()

    def find(self, entry: dict) -> models.NetworkDevice | None:
        matches = self._same_hardware if entry["hardware"] else self._behind
        row = matches(entry)
        if row is not None:
            self.used.add(row.id)
        return row

    def _same_hardware(self, entry: dict):
        for row, seen in self.rows:
            if any(known.get("hardware") == entry["hardware"] for known in _identities(seen)):
                return row
        return None

    def _behind(self, entry: dict):
        names, address = set(entry["names"]), entry["addresses"][0]
        nearby = [
            (row, known) for row, seen in self.rows if row.id not in self.used
            for known in _identities(seen) if known.get("through") == entry["through"]
        ]
        for row, known in nearby:
            if names & set(known.get("names", ())):
                return row
        for row, known in nearby:  # by its address, unless the names say it's another device now
            if address in known.get("addresses", ()) and not (names and known.get("names")):
                return row
        return None


def _update_seen(seen: dict, entry: dict) -> dict:
    """What we knew, with what this scan adds. A device that stayed quiet this time keeps what it said before."""
    new = {
        "hardware": entry["hardware"], "through": entry["through"], "addresses": entry["addresses"],
        "ipv6": bool(entry["ipv6"] or seen.get("ipv6")),
        "names": entry["names"] or seen.get("names", []),
        "services": sorted(set(entry["services"]) | set(seen.get("services", ()))),
        "details": {**seen.get("details", {}), **entry["details"]},
        "stands_for": entry["stands_for"],
    }
    also = [known for known in seen.get("also", ()) if known.get("hardware") != entry["hardware"] or not entry["hardware"]]
    if seen and seen.get("hardware") != entry["hardware"]:  # joined with "Same device as...", and using its other address
        also = [{key: seen.get(key) for key in ("hardware", "through", "names", "addresses")}, *also]
    if also:
        new["also"] = also[:10]
    if seen.get("name"):
        new["name"] = seen["name"]
    return new


def receive(db: Session, scan: models.NetworkScan, scanner: models.Device, found: list[dict], now: datetime) -> None:
    """Keep what a scan found so far. Called twice for one scan: the first list, then the whole one."""
    first = home(db).first_scan_at
    starting = first is None or now - first < FIRST_DAY
    known = _Known(db)
    room = MOST_DEVICES - count_devices(db)
    seen_now = 0
    for entry in _entries(found):
        row = known.find(entry)
        if row is None:
            if room <= 0:
                continue
            room -= 1
            row = models.NetworkDevice(seen=_update_seen({}, entry), first_seen_at=now, starting=starting)
            db.add(row)
        else:
            row.seen = _update_seen(row.seen, entry)
        row.last_seen_at = now
        seen_now += 1
        if entry["router"]:
            _only_router(db, row)
            row.answer, row.answered_at = row.answer or "mine", row.answered_at or now
        if entry["this_mac"]:
            row.computer_id = scanner.id
            row.answer, row.answered_at = row.answer or "mine", row.answered_at or now
        db.flush()
    scan.found = seen_now
    scan.new = db.scalar(
        select(func.count()).select_from(models.NetworkDevice).where(models.NetworkDevice.first_seen_at >= scan.started_at)
    ) or 0


def _only_router(db: Session, row: models.NetworkDevice) -> None:
    db.flush()
    before = db.scalar(select(models.NetworkDevice.id).where(models.NetworkDevice.is_router, models.NetworkDevice.id != row.id))
    if before is not None and not row.is_router:
        # Another router: what you said about the old one says nothing about this one.
        place = home(db)
        place.answers = {key: value for key, value in (place.answers or {}).items() if key not in ABOUT_ROUTER} or None
    db.execute(
        update(models.NetworkDevice).where(models.NetworkDevice.is_router, models.NetworkDevice.id != row.id)
        .values(is_router=False).execution_options(synchronize_session="fetch")
    )
    row.is_router = True


def join(db: Session, device: models.NetworkDevice, into: models.NetworkDevice) -> None:
    """ "Same device as...": `into` stays, and from now on answers to both addresses."""
    kept, other = dict(into.seen), device.seen
    identity = {key: other.get(key) for key in ("hardware", "through", "names", "addresses")}
    kept["also"] = [identity, *other.get("also", ()), *kept.get("also", ())][:10]
    kept["names"] = kept["names"] or other["names"]
    kept["services"] = sorted({*kept["services"], *other["services"]})
    kept["details"] = {**other["details"], **kept["details"]}
    if not kept.get("name") and other.get("name"):
        kept["name"] = other["name"]
    into.seen = kept
    into.first_seen_at = min(into.first_seen_at, device.first_seen_at)
    into.last_seen_at = max(into.last_seen_at, device.last_seen_at)
    for link in ("asset_id", "computer_id", "phone_id", "answer", "answered_at", "kind"):
        if getattr(into, link) is None:
            setattr(into, link, getattr(device, link))
    if into.user_id is None and into.person_id is None:
        into.user_id, into.person_id = device.user_id, device.person_id
    into.is_router = into.is_router or device.is_router
    # The check of its doors comes along, unless the other one has its own.
    checks = {check.device_id: check for check in db.scalars(
        select(models.NetworkDoorCheck).where(models.NetworkDoorCheck.device_id.in_((device.id, into.id))))}
    if device.id in checks and into.id not in checks:
        checks[device.id].device_id = into.id
        db.flush()
    db.delete(device)


# -----------------------------------------
# Tidying up
# -----------------------------------------

def finish(db: Session, scan: models.NetworkScan, now: datetime) -> None:
    scan.state, scan.finished_at = "done", now
    place = home(db)
    place.first_scan_at = place.first_scan_at or now
    db.flush()
    forget_old(db, now)


def forget_old(db: Session, now: datetime) -> None:
    db.execute(delete(models.NetworkDevice).where(models.NetworkDevice.last_seen_at < now - FORGET_AFTER))
    newest = select(models.NetworkScan.id).order_by(models.NetworkScan.id.desc()).limit(SCANS_KEPT)
    db.execute(
        delete(models.NetworkScan).where(models.NetworkScan.id.not_in(newest.scalar_subquery()))
        .where(models.NetworkScan.state.not_in(("waiting", "running")))
    )


def turn_off(db: Session) -> None:
    """Forget everything, and tell each Mac to stop the next time it asks."""
    for model in (models.NetworkDoorCheck, models.NetworkDevice, models.NetworkPerson, models.NetworkScan, models.NetworkScore):
        db.execute(delete(model))
    score.changed(db)  # it was a part of the overall score
    # asked_at stays, so turning it off and on doesn't get around the five minutes.
    db.execute(update(models.NetworkHome).values(
        agreed_at=None, agreed_by_user_id=None, device_id=None, first_scan_at=None, answers=None, answered_at=None,
    ).execution_options(synchronize_session="fetch"))
    db.execute(update(models.NetworkMac).values(stop=True).execution_options(synchronize_session="fetch"))


def anyone_agreed() -> bool:
    """For the hourly job: does anyone on this server use the Network page?"""
    from .database import SessionLocal
    from .tenancy import unscoped

    with SessionLocal() as db, unscoped(db):
        return db.scalar(select(models.NetworkHome.id).where(models.NetworkHome.agreed_at.is_not(None)).limit(1)) is not None


def forget_old_everywhere() -> None:
    """For the hourly job: also when no Mac scans any more."""
    from .database import SessionLocal
    from .tenancy import unscoped, use_workspace

    with SessionLocal() as db, unscoped(db):
        workspaces = set(db.scalars(select(models.NetworkDevice.workspace_id).where(
            models.NetworkDevice.last_seen_at < models.utc_now() - FORGET_AFTER).distinct()))
    for workspace_id in workspaces:
        with SessionLocal() as db:
            use_workspace(db, workspace_id)
            forget_old(db, models.utc_now())
            db.commit()


# -----------------------------------------
# Reading
# -----------------------------------------

def describe(device: models.NetworkDevice) -> dict:
    """What the page shows about one device. Worked out each time, so better guesses reach old devices too."""
    seen = read(device)
    unreadable, seen = seen is None, seen or {}
    details = seen.get("details") or {}
    hardware = seen.get("hardware")
    private = makers.is_private(hardware)
    maker = makers.maker(hardware, details.get("maker"))
    guess = network_types.guess(
        seen, maker, router=device.is_router, private=private, behind=seen.get("stands_for") or 0,
        has_checker=device.computer_id is not None,
    )
    kind = device.kind or guess.kind
    names = seen.get("names") or []
    name = seen.get("name") or (names[0] if names else None)
    called = network_types.called(name, kind, maker)
    return {
        "id": device.id,
        "name": name,
        "called": called,
        "named_by_you": bool(seen.get("name")),
        "announced_names": names,
        "kind": kind,
        "guessed_kind": guess.kind,
        "reason": "You chose this" if device.kind else guess.reason,
        "sure": bool(device.kind) or guess.sure,
        "maker": maker,
        "model": details.get("model"),
        "hardware": hardware,
        "private_address": private,
        "addresses": seen.get("addresses") or [],
        # What its model may be affected by; None if it can't be compared. Only for what's yours.
        "weaknesses": weaknesses.for_device(kind, maker, details.get("model"), device.steps) if device.answer == "mine" else None,
        "through": seen.get("through"),
        "stands_for": seen.get("stands_for") or 0,
        "is_router": device.is_router,
        "unreadable": unreadable,
        # What its entry in Asset Inventory would say.
        "add_as": {
            "name": called[:160], "asset_type": network_types.asset_type(kind, f"{called} {details.get('model')}"),
            "manufacturer": maker[:120] if maker else None, "model": details.get("model"),
        },
    }


def changes(db: Session, devices: list[dict]) -> dict | None:
    """What's different between the last two finished scans. None: there's only been one.

    Worked out from what's kept anyway (when something was first and last seen, and
    your answers), so there's no history of who was here. What people carry is only
    counted: "the phone is gone" would say who just left the house.
    """
    done = list(db.scalars(
        select(models.NetworkScan).where(models.NetworkScan.state == "done").order_by(models.NetworkScan.id.desc()).limit(2)))
    if len(done) < 2:
        return None
    last, before = done
    new = [item["id"] for item in devices if item["first_seen_at"] >= last.started_at]
    quiet = [item for item in devices if before.started_at <= item["last_seen_at"] < last.started_at]
    return {
        "before": before.finished_at,
        "new": new,
        "quiet": [item["id"] for item in quiet if item["kind"] not in network_types.CARRIED],
        "quiet_carried": sum(item["kind"] in network_types.CARRIED for item in quiet),
        "recognized": [
            item["id"] for item in devices
            if item["answer"] == "mine" and item["answered_at"] and item["answered_at"] >= before.finished_at
            and item["id"] not in new
            # The router and the Mac that scans are known without an answer.
            and not item["is_router"] and not (item["computer"] and item["computer"]["id"] == last.device_id)
        ],
    }


def to_ask(device: models.NetworkDevice, now: datetime) -> bool:
    """Is it time to ask "Do you recognize this device?" "Not sure" is asked again after a week."""
    if device.answer is None:
        return True
    return device.answer == "not_sure" and (device.answered_at is None or now - device.answered_at >= NOT_SURE_AGAIN_AFTER)
