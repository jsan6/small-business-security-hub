"""Routes for the Network page, and for the Mac that scans.

  Owners   GET    /network                    everything the page shows
           POST   /network/agree              "This is my home network": agree, choose the Mac, first scan
           PATCH  /network                    answers about the network, or another Mac
           DELETE /network                    turn it off and forget everything
           POST   /network/scans              Scan now
           POST   /network/devices/answers    "Do you recognize this device?", for one or several
           POST   /network/devices/assets     add several to Asset Inventory
           PATCH  /network/devices/{id}       name, type, links, steps
           POST   /network/devices/{id}/join  "Same device as..."
           POST   /network/devices/{id}/doors  check which doors are open, on one device of yours
           PATCH  /network/devices/{id}/doors  which ones are open on purpose
           POST   /network/devices/people     "Whose is it?", for one or several
           POST   /network/people             a simple name ("Kids") to give devices to
           PATCH  /network/people/{id}        change it
           DELETE /network/people/{id}        take it away; its devices stay

  A Mac    POST   /network/check-in           with its own token, every 2 minutes
           POST   /network/scans/{id}         what it found, or why it couldn't scan
           POST   /network/doors/{id}         which doors were open, or why it couldn't check

Nothing is scanned until an owner agrees, and no door is checked until they
agree to it for that device. A Mac can only answer for a scan it
was given, and only into its own workspace (devices.device_from_token).
"""

import ipaddress
import re
from datetime import timedelta
from itertools import count
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from . import models, network, network_doors, network_score, network_steps, network_types, schemas, sealing, usage, weaknesses
from .audit import Audit
from .auth import get_audit, require_owner
from .database import get_db
from .devices import device_from_token

State = Literal["home", "no_home_yet", "not_home", "vpn", "offline", "router_unknown"]
Problem = Literal["not_home", "vpn", "offline", "router_unknown", "no_permission", "too_soon", "moved"]
DoorProblem = Literal[
    "not_home", "vpn", "offline", "router_unknown", "no_permission", "moved", "doors_too_soon", "gone", "not_by_itself",
    "failed"]
Door = Literal[tuple(network_doors.DOORS)]
DoorKind = Literal[tuple(dict.fromkeys(network_doors.DOORS.values()))]
Answer = Literal["mine", "not_mine", "not_sure"]
Kind = Literal[tuple(network_types.KINDS)]
YesNo = Literal["yes", "no", "unknown"]

# Brands with steps of their own come first on the page (frontend/src/data/routers.ts).
Router = Literal["netgear", "tplink", "asus", "linksys", "eero", "google", "xfinity", "other", "unknown"]

router = APIRouter(prefix="/network", tags=["network"])


# -----------------------------------------
# What a Mac may send
# -----------------------------------------

_LINE = r"^[^\x00-\x1f\x7f]*$"
Hardware = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{2}(:[0-9a-f]{2}){5}$")]
Name = Annotated[str, StringConstraints(min_length=1, max_length=80, pattern=_LINE)]
Service = Annotated[str, StringConstraints(pattern=r"^_[a-z0-9-]{1,40}\._(tcp|udp)$")]
Detail = Literal["model", "maker", "category", "software", "kind"]


def _home_address(value: str) -> str:
    try:
        address = ipaddress.IPv4Address(value)
    except ValueError:
        raise ValueError("not an address") from None
    if not address.is_private or address.is_loopback or address.is_link_local:
        raise ValueError("not a home network address")
    return str(address)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _Said(_Strict):
    names: list[Name] = Field(max_length=5)
    services: list[Service] = Field(max_length=60)
    details: dict[Detail, Name]


class NetworkBehind(_Said):
    address: str = Field(max_length=15)

    _address = field_validator("address")(_home_address)


class NetworkFound(_Said):
    hardware: Hardware
    addresses: list[Annotated[str, Field(max_length=15)]] = Field(min_length=1, max_length=254)
    ipv6: bool
    router: bool
    this_mac: bool
    behind: list[NetworkBehind] = Field(max_length=254)

    @field_validator("addresses")
    @classmethod
    def at_home(cls, value: list[str]) -> list[str]:
        return [_home_address(item) for item in value]


class NetworkCheckIn(_Strict):
    checker_version: str = Field(min_length=1, max_length=20, pattern=r"^[0-9A-Za-z.\-+]+$")  # as in the daily report
    state: State


class NetworkResults(_Strict):
    # asking: macOS is asking the person at the Mac for permission.
    stage: Literal["asking", "found", "done", "problem"]
    devices: list[NetworkFound] = Field(default=[], max_length=254)
    problem: Problem | None = None

    @model_validator(mode="after")
    def fits(self):
        if (self.problem is not None) != (self.stage == "problem"):
            raise ValueError("a problem comes with the stage problem, and only then")
        if self.devices and self.stage not in ("found", "done"):
            raise ValueError("no devices at this stage")
        if len({item.hardware for item in self.devices}) != len(self.devices):
            raise ValueError("each device may appear only once")
        # At most 254 addresses, each a device or behind one.
        if sum(1 + len(item.behind) for item in self.devices) > 2 * 254:
            raise ValueError("more than a home network can hold")
        if sum(item.router for item in self.devices) > 1 or sum(item.this_mac for item in self.devices) > 1:
            raise ValueError("one router and one Mac at most")
        return self


class NetworkDoorResults(_Strict):
    stage: Literal["done", "problem"]
    open: list[Door] = Field(default=[], max_length=len(network_doors.DOORS))
    answered: bool | None = None  # False: silence, not even a "closed"
    problem: DoorProblem | None = None

    @model_validator(mode="after")
    def fits(self):
        if (self.problem is not None) != (self.stage == "problem") or (self.answered is not None) != (self.stage == "done"):
            raise ValueError("results come with the stage done, and a problem with the stage problem")
        if self.open and not self.answered:
            raise ValueError("an open door is an answer")
        if len(set(self.open)) != len(self.open):
            raise ValueError("each door may appear only once")
        return self


@router.post("/check-in")
def check_in(payload: NetworkCheckIn, db: Session = Depends(get_db), device: models.Device = Depends(device_from_token)):
    now = models.utc_now()
    mac = db.scalar(select(models.NetworkMac).where(models.NetworkMac.device_id == device.id))
    if mac is not None and mac.stop:
        db.delete(mac)
        db.commit()
        return {"stop": True}
    if mac is None:
        mac = models.NetworkMac(device_id=device.id)
        db.add(mac)
    mac.checked_in_at, mac.state, mac.checker_version = now, payload.state, payload.checker_version
    scan = network.next_for(db, device, payload.state, now)
    answer = {"scan": {"id": scan.id, "this_is_home": scan.this_is_home} if scan else None}
    if scan is None and (doors := network_doors.next_for(db, device, now)):  # one thing at a time
        answer["doors"] = doors
    db.commit()
    return answer


@router.post("/scans/{scan_id}", status_code=204)
def scan_results(
    scan_id: int, payload: NetworkResults,
    db: Session = Depends(get_db), device: models.Device = Depends(device_from_token),
):
    now = models.utc_now()
    network.give_up_on_old_scans(db, now)
    scan = db.scalar(select(models.NetworkScan).where(models.NetworkScan.id == scan_id).with_for_update())
    place = network.agreed(db)
    if scan is None or scan.device_id != device.id or place is None or scan.state != "running":
        db.commit()
        raise HTTPException(409, "Nobody is waiting for this scan any more.")
    if payload.stage == "asking":
        scan.problem = "asking"
    elif payload.stage == "problem":
        scan.state, scan.problem, scan.finished_at = "problem", payload.problem, now
        if payload.problem in network.NOTHING_SENT:
            place.asked_at = None  # nothing was scanned, so trying again needn't wait
    else:
        scan.problem = None
        network.receive(db, scan, device, [item.model_dump() for item in payload.devices], now)
        if payload.stage == "done":
            network.finish(db, scan, now)
            _score(db, place, _devices(db, scan, now), now)  # something new counts before anyone opens the page
    db.commit()
    return Response(status_code=204)


@router.post("/doors/{check_id}", status_code=204)
def door_results(
    check_id: int, payload: NetworkDoorResults,
    db: Session = Depends(get_db), device: models.Device = Depends(device_from_token),
):
    now = models.utc_now()
    network_doors.give_up_on_old(db, now)
    check = db.scalar(select(models.NetworkDoorCheck).where(models.NetworkDoorCheck.id == check_id).with_for_update())
    place = network.agreed(db)
    if check is None or check.state != "running" or place is None or place.device_id != device.id:
        db.commit()
        raise HTTPException(409, "Nobody is waiting for this check any more.")
    if payload.stage == "problem":
        check.state, check.problem = "problem", payload.problem
        if payload.problem in network_doors.NOTHING_SENT:
            check.started_at = None  # the device wasn't touched, so trying again needn't wait
    else:
        network_doors.receive(check, payload.open, payload.answered, now)
        db.flush()
        _score(db, place, _devices(db, network.latest_scan(db, "done"), now), now)
    db.commit()
    return Response(status_code=204)


# -----------------------------------------
# What the page shows
# -----------------------------------------

def _macs(db: Session, now) -> list[dict]:
    """Every paired Mac, ready to scan or not."""
    checked_in = {mac.device_id: mac for mac in db.scalars(select(models.NetworkMac))}
    found = []
    for device in db.scalars(select(models.Device).where(models.Device.platform == "macos").order_by(models.Device.id)):
        mac = checked_in.get(device.id)
        on = mac is not None and not mac.stop
        found.append({
            "device_id": device.id, "name": device.name,
            "on": on,
            "listening": on and now - mac.checked_in_at < network.QUIET_AFTER,
            "checked_in_at": mac.checked_in_at if on else None,
            "state": mac.state if on else None,
        })
    return found


def _scan(scan: models.NetworkScan | None) -> dict | None:
    if scan is None:
        return None
    return {
        **{field: getattr(scan, field) for field in (
            "id", "state", "problem", "asked_at", "started_at", "finished_at", "found", "new", "this_is_home")},
        "by_itself": scan.asked_by_user_id is None,
    }


def _plain(name: str | None) -> str:
    return re.sub(r"[^a-z0-9]", "", (name or "").lower())


class _Elsewhere:
    """The same things on other pages, to show links and suggest them. Never joined without asking.

    `taken`: what's already linked to a device, so it isn't suggested for another.
    """

    def __init__(self, db: Session, taken: dict[str, set]):
        lists = {
            "asset": list(db.execute(select(models.Asset.id, models.Asset.name))),
            "computer": list(db.execute(select(models.Device.id, models.Device.name))),
            "phone": list(db.execute(select(models.MobileDevice.id, models.MobileDevice.name))),
        }
        self.names = {place: dict(map(tuple, rows)) for place, rows in lists.items()}
        # By name, the first in the list that's free. Made once: comparing each device with
        # each thing took a second with 2,000 devices and 1,000 computers.
        self.free: dict[str, dict[str, tuple]] = {place: {} for place in lists}
        for place, rows in lists.items():
            for position, (number, name) in enumerate(rows):
                if number not in taken[place]:
                    self.free[place].setdefault(_plain(name), (position, number, name))

    def link(self, place: str, number: int | None) -> dict | None:
        name = self.names[place].get(number)
        return None if name is None else {"id": number, "name": name}

    def like(self, names: list[str]) -> dict | None:
        wanted = {_plain(name) for name in names} - {""}
        for place, free in self.free.items():
            if found := [free[name] for name in wanted if name in free]:
                _, number, name = min(found)
                return {"place": place, "id": number, "name": name}
        return None


def _person_name(person: models.NetworkPerson) -> str | None:
    try:
        return person.name
    except sealing.Unreadable as error:
        sealing.log_unreadable(error)
        return None


def _people(db: Session) -> list[dict]:
    """Who a device can belong to: the people who sign in here, and simple names."""
    members = [
        {"kind": "member", "id": number, "name": name}
        for number, name in db.execute(select(models.User.id, models.User.name).order_by(models.User.id))
    ]
    names = [
        {"kind": "name", "id": person.id, "name": _person_name(person)}
        for person in db.scalars(select(models.NetworkPerson).order_by(models.NetworkPerson.id))
    ]
    return members + names


def _devices(db: Session, last_done: models.NetworkScan | None, now) -> list[dict]:
    rows = list(db.scalars(select(models.NetworkDevice).order_by(models.NetworkDevice.id)))
    place = network.home(db)
    mac = network_doors.mac_cannot(db, place)
    door_checks = {check.device_id: check for check in db.scalars(select(models.NetworkDoorCheck))}
    taken = {
        "asset": {row.asset_id for row in rows}, "computer": {row.computer_id for row in rows},
        "phone": {row.phone_id for row in rows},
    }
    elsewhere = _Elsewhere(db, taken)
    # During a scan too: a device counts as here once either scan has seen it.
    since = last_done.started_at if last_done else None
    shown = []
    for row in rows:
        item = network.describe(row)
        linked = {place: elsewhere.link(place, getattr(row, f"{place}_id")) for place in ("asset", "computer", "phone")}
        item.update(
            answer=row.answer, answered_at=row.answered_at, ask=network.to_ask(row, now),
            first_seen_at=row.first_seen_at, last_seen_at=row.last_seen_at,
            here=since is None or row.last_seen_at >= since,
            starting=row.starting, steps=sorted(row.steps or {}),
            checklist=network_steps.checklist(item["kind"], row.is_router),
            doors=network_doors.describe(row, item["kind"], door_checks.get(row.id), place, now, mac),
            whose={"kind": "member", "id": row.user_id} if row.user_id
            else {"kind": "name", "id": row.person_id} if row.person_id else None,
            **linked,
            maybe=None if any(linked.values()) else elsewhere.like(item["announced_names"]),
            maybe_same=None,
        )
        shown.append(item)

    # A new address with a name we know from a device that isn't here now: perhaps the same one.
    gone = {_plain(name): item for item in shown if not item["here"] for name in item["announced_names"]}
    for item in shown:
        if item["here"] and item["answer"] is None:
            twin = next((gone[_plain(name)] for name in item["announced_names"] if _plain(name) in gone), None)
            if twin:
                item["maybe_same"] = {"id": twin["id"], "name": twin["called"]}
    return shown


def _score(db: Session, place: models.NetworkHome, devices: list[dict], now) -> dict | None:
    """The network score, kept if it changed. Doesn't commit."""
    if place.first_scan_at is None:
        return None
    score = network_score.work_out(place.answers or {}, devices)
    score["weakness_list"] = weaknesses.list_date()
    score["trend"] = network_score.trend(db, score["score"], score["checked"], now)
    network_score.record(db, score["score"], score["checked"], now)
    return score


def _page(db: Session) -> dict:
    now = models.utc_now()
    network.give_up_on_old_scans(db, now)
    network_doors.give_up_on_old(db, now)
    db.commit()
    place = network.home(db)
    on = place is not None and place.agreed_at is not None
    last_done = network.latest_scan(db, "done")
    devices = _devices(db, last_done, now) if on else []
    score = _score(db, place, devices, now) if on else None
    db.commit()
    return {
        "agreed_at": place.agreed_at if on else None,
        "device_id": place.device_id if on else None,
        "macs": _macs(db, now),
        "windows_computers": sum(
            1 for _ in db.scalars(select(models.Device.id).where(models.Device.platform == "windows"))),
        "scan": _scan(network.latest_scan(db)),
        "last_done": _scan(last_done),
        "ask_again_in": network.seconds_to_wait(place, now) if on else 0,
        "answers": (place.answers or {}) if on else {},
        "answered_at": place.answered_at if on else None,
        "looking_again": on and network.looking_for_more(db, place, now),
        "devices": devices,
        "changes": network.changes(db, devices) if on else None,
        "score": score,
        "people": _people(db) if on else [],
    }


@router.get("")
def read_network(db: Session = Depends(get_db), _owner: models.User = Depends(require_owner)):
    return _page(db)


# -----------------------------------------
# Agreeing, asking, turning off
# -----------------------------------------

class NetworkAgree(_Strict):
    # The box has to be ticked: there's no other value.
    this_is_mine: Literal[True]
    device_id: int


class NetworkAsk(_Strict):
    # "My Mac is at home": also remember the network it's on now.
    this_is_home: bool = False


class NetworkAnswers(_Strict):
    router: Router | None = None
    extenders: YesNo | None = None
    guest: YesNo | None = None
    # About the router: is it done? (network_score.py)
    admin_password: YesNo | None = None
    updates: YesNo | None = None
    wifi_security: YesNo | None = None  # WPA2 or WPA3
    # Turned off? "yes" is always the good answer, also here.
    wps: YesNo | None = None
    upnp: YesNo | None = None
    file_sharing: YesNo | None = None
    count: int | None = Field(default=None, ge=1, le=500)
    types: list[Kind] | None = Field(default=None, max_length=30)
    asked: bool | None = None  # went through the questions, or skipped them


class NetworkUpdate(_Strict):
    answers: NetworkAnswers | None = None
    device_id: int | None = None


def _mac(db: Session, device_id: int) -> models.Device:
    device = db.get(models.Device, device_id)
    if device is None or device.platform != "macos":
        raise HTTPException(404, "That Mac isn't here any more.")
    return device


def _place(db: Session) -> models.NetworkHome:
    place = network.agreed(db)
    if place is None:
        raise HTTPException(409, "First say that this is your network.")
    return place


def _ask(db: Session, place: models.NetworkHome, owner: models.User, this_is_home: bool) -> None:
    now = models.utc_now()
    if network.ask(db, place, owner.id, now, this_is_home) is None:
        db.refresh(place)
        wait = max(1, network.seconds_to_wait(place, now))
        raise HTTPException(
            429, "You can scan every 5 minutes, so your devices aren't bothered too often.",
            headers={"Retry-After": str(wait)},
        )


@router.post("/agree")
def agree(
    payload: NetworkAgree, db: Session = Depends(get_db),
    owner: models.User = Depends(require_owner), audit: Audit = Depends(get_audit),
):
    device = _mac(db, payload.device_id)
    place = network.home(db)
    if place is None:
        place = models.NetworkHome()
        db.add(place)
    if place.agreed_at is None:
        place.agreed_at, place.agreed_by_user_id = models.utc_now(), owner.id
    place.device_id = device.id
    db.flush()
    # Any "stop" from before that a Mac hasn't picked up yet no longer counts.
    db.execute(update(models.NetworkMac).values(stop=False).execution_options(synchronize_session="fetch"))
    _ask(db, place, owner, this_is_home=True)
    audit.log(
        "network.agree",
        f'Said this is their own network, and agreed to scan it with "{device.name}"',
        entity_type="network",
    )
    db.commit()
    return _page(db)


@router.post("/scans")
def scan_now(
    payload: NetworkAsk, db: Session = Depends(get_db),
    owner: models.User = Depends(require_owner), audit: Audit = Depends(get_audit),
):
    place = _place(db)
    if place.device_id is None:
        raise HTTPException(409, "Choose the Mac that scans first.")
    _ask(db, place, owner, payload.this_is_home)
    audit.log(
        "network.scan",
        "Asked for a network scan" + (", and said the Mac is at home" if payload.this_is_home else ""),
        entity_type="network",
    )
    db.commit()
    return _page(db)


@router.patch("")
def update_network(
    payload: NetworkUpdate, db: Session = Depends(get_db),
    _owner: models.User = Depends(require_owner), audit: Audit = Depends(get_audit),
):
    place = _place(db)
    if payload.answers is not None:
        given = payload.answers.model_dump(exclude_unset=True)
        place.answers = {key: value for key, value in {**(place.answers or {}), **given}.items() if value is not None}
        place.answered_at = models.utc_now()
    if payload.device_id is not None and payload.device_id != place.device_id:
        device = _mac(db, payload.device_id)
        place.device_id = device.id
        audit.log("network.mac", f'Chose "{device.name}" to scan the network', entity_type="network")
    db.commit()
    return _page(db)


@router.delete("", status_code=204)
def turn_off(
    db: Session = Depends(get_db), _owner: models.User = Depends(require_owner), audit: Audit = Depends(get_audit),
):
    if network.home(db) is not None:
        network.turn_off(db)
        audit.log("network.off", "Turned off network scanning and deleted what it found", entity_type="network")
        db.commit()
    return Response(status_code=204)


# -----------------------------------------
# Devices
# -----------------------------------------

class NetworkDeviceAnswers(_Strict):
    ids: list[int] = Field(min_length=1, max_length=500)
    answer: Answer | None  # None: undo


class NetworkDeviceIds(_Strict):
    ids: list[int] = Field(min_length=1, max_length=500)


class NetworkDeviceUpdate(_Strict):
    name: str | None = Field(default=None, max_length=80, pattern=_LINE)
    kind: Kind | None = None
    asset_id: int | None = None
    computer_id: int | None = None
    phone_id: int | None = None
    steps: dict[str, bool] | None = Field(default=None, max_length=20)


class NetworkWhose(_Strict):
    kind: Literal["member", "name"]
    id: int


class NetworkDevicePeople(NetworkDeviceIds):
    whose: NetworkWhose | None  # None: nobody in particular


class NetworkPersonName(_Strict):
    name: Name

    @field_validator("name")
    @classmethod
    def tidy(cls, name: str) -> str:
        name = " ".join(name.split())
        if not name:
            raise ValueError("Type a name.")
        return name


class NetworkPersonAdd(NetworkPersonName):
    # Give these to the new name straight away.
    ids: list[int] = Field(default=[], max_length=500)


class NetworkJoin(_Strict):
    into: int


def _device(db: Session, number: int) -> models.NetworkDevice:
    device = db.get(models.NetworkDevice, number)
    if device is None:
        raise HTTPException(404, "That device isn't on the list any more.")
    return device


@router.post("/devices/answers")
def answer_devices(
    payload: NetworkDeviceAnswers, db: Session = Depends(get_db),
    _owner: models.User = Depends(require_owner), audit: Audit = Depends(get_audit),
):
    _place(db)
    devices = [_device(db, number) for number in dict.fromkeys(payload.ids)]
    now = models.utc_now()
    for device in devices:
        device.answer = payload.answer
        device.answered_at = now if payload.answer else None
    many = len(devices) != 1
    words = {"mine": "recognized", "not_mine": "not theirs", "not_sure": "not sure about", None: "not answered"}
    # No names here: they're encrypted, and the audit log isn't.
    audit.log(
        "network.answer", f"Marked {len(devices)} network device{'s' if many else ''} as {words[payload.answer]}",
        entity_type="network_device", entity_id=None if many else devices[0].id,
    )
    db.commit()
    return _page(db)


def _numbered(name: str):
    """ "Camera", "Camera 2", "Camera 3"..."""
    yield name
    yield from (f"{name[:150]} {number}" for number in count(2))


@router.post("/devices/assets")
def add_to_assets(
    payload: NetworkDeviceIds, db: Session = Depends(get_db),
    _owner: models.User = Depends(require_owner), audit: Audit = Depends(get_audit),
):
    """Mark several as yours and add them to Asset Inventory.

    Leaves out any that are on another page already, or that share a name with
    something there: only a person can say whether that's the same one. And any
    we know nothing about: a list of "Unknown device" helps nobody.
    """
    _place(db)
    chosen = {device.id: device for number in dict.fromkeys(payload.ids) for device in [_device(db, number)]}
    now = models.utc_now()
    names = set(db.scalars(select(models.Asset.name)))
    added = 0
    for item in _devices(db, None, now):
        device = chosen.get(item["id"])
        if device is None:
            continue
        if device.answer != "mine":
            device.answer, device.answered_at = "mine", now
        if item["unreadable"] or item["asset"] or item["computer"] or item["phone"] or item["maybe"]:
            continue
        if item["name"] is None and item["kind"] == "unknown":
            continue
        entry = schemas.AssetCreate(**item["add_as"])
        entry.name = next(name for name in _numbered(entry.name) if name not in names)
        names.add(entry.name)
        asset = models.Asset(**entry.model_dump())
        db.add(asset)
        audit.created("asset", asset)
        usage.record(db, "asset_added")
        db.flush()
        device.asset_id = asset.id
        added += 1
    audit.log(
        "network.add", f"Marked {len(chosen)} network device{'' if len(chosen) == 1 else 's'} as recognized, and added {added} to Asset Inventory",
        entity_type="network_device",
    )
    db.commit()
    return _page(db)


@router.patch("/devices/{number}")
def update_device(
    number: int, payload: NetworkDeviceUpdate, db: Session = Depends(get_db),
    _owner: models.User = Depends(require_owner),
):
    _place(db)
    device = _device(db, number)
    given = payload.model_dump(exclude_unset=True)
    if "name" in given:
        seen = network.read(device)
        if seen is None:
            raise HTTPException(409, "This device's details can't be read, so it can't be renamed.")
        name = " ".join((given["name"] or "").split())
        device.seen = {**{key: value for key, value in seen.items() if key != "name"}, **({"name": name} if name else {})}
    if "kind" in given:
        device.kind = given["kind"]
    for field, model in (("asset_id", models.Asset), ("computer_id", models.Device), ("phone_id", models.MobileDevice)):
        if field in given:
            # db.get only finds this workspace's (tenancy.py)
            if given[field] is not None and db.get(model, given[field]) is None:
                raise HTTPException(404, "That isn't here any more.")
            setattr(device, field, given[field])
            if given[field] is not None and device.answer is None:
                device.answer, device.answered_at = "mine", models.utc_now()
    if given.get("steps"):
        if unknown := set(given["steps"]) - network_steps.KEYS:
            raise HTTPException(422, f"Unknown step: {sorted(unknown)[0][:40]}")
        steps = dict(device.steps or {})
        for key, done in given["steps"].items():
            if done:
                today = models.utc_now().date().isoformat()
                # Updated again, for something listed since: the new date is the one that counts.
                steps[key] = today if key == network_steps.UPDATED else steps.get(key, today)
            else:
                steps.pop(key, None)
        device.steps = steps or None
    db.commit()
    return _page(db)


@router.post("/devices/{number}/join")
def join_devices(
    number: int, payload: NetworkJoin, db: Session = Depends(get_db),
    _owner: models.User = Depends(require_owner), audit: Audit = Depends(get_audit),
):
    _place(db)
    device, into = _device(db, number), _device(db, payload.into)
    if device.id == into.id:
        raise HTTPException(422, "Choose another device.")
    if network.read(device) is None or network.read(into) is None:
        raise HTTPException(409, "One of these devices can't be read, so they can't be joined.")
    network.join(db, device, into)
    audit.log("network.join", "Joined two network devices that are the same one", entity_type="network_device", entity_id=into.id)
    db.commit()
    return _page(db)


# -----------------------------------------
# Open doors
# -----------------------------------------

class NetworkDoorsAgree(_Strict):
    # "Some cheap devices can freeze or restart when checked. Check this device?" There's no other value.
    check_this_device: Literal[True]


class NetworkDoorsAllowed(_Strict):
    on_purpose: list[DoorKind] = Field(max_length=20)


CANNOT_CHECK = {
    "not_mine": "You can only check a device you said is yours.",
    "unreadable": "This device's details can't be read, so it can't be checked.",
    "this_mac": "This is the Mac that does the checking. It can't look at itself from the outside.",
    "extender": "Several devices share this one's address, so a check couldn't say which one answered.",
    "no_mac": "Choose the Mac that scans first, and turn scanning on there.",
    "old_checker": "The checker on your Mac needs an update before it can do this.",
    "behind": "This device is behind an extender that hides it, so it can't be checked.",
}


@router.post("/devices/{number}/doors")
def check_doors(
    number: int, payload: NetworkDoorsAgree, db: Session = Depends(get_db),
    owner: models.User = Depends(require_owner), audit: Audit = Depends(get_audit),
):
    place = _place(db)
    device = _device(db, number)
    now = models.utc_now()
    if why := network_doors.cannot(device, network.read(device), place) or network_doors.mac_cannot(db, place):
        raise HTTPException(409, CANNOT_CHECK[why])
    network_doors.give_up_on_old(db, now)
    if network_doors.busy(db) is not None:
        raise HTTPException(409, "Your Mac checks one device at a time. Wait until this one is done.")
    if not network_doors.ask(db, device, owner.id, now):
        wait = network_doors.describe(device, "unknown", network_doors.of(db, device), place, now)["again_in"]
        raise HTTPException(
            429, "You can check a device once an hour, so it isn't bothered too often.", headers={"Retry-After": str(max(1, wait))})
    # Which device by its number only: its name is encrypted, and the audit log isn't.
    audit.log(
        "network.doors", "Agreed to check which doors are open on one of their network devices",
        entity_type="network_device", entity_id=device.id,
    )
    db.commit()
    return _page(db)


@router.patch("/devices/{number}/doors")
def allow_doors(
    number: int, payload: NetworkDoorsAllowed, db: Session = Depends(get_db),
    _owner: models.User = Depends(require_owner),
):
    _place(db)
    check = network_doors.of(db, _device(db, number))
    if check is None or check.results_at is None:
        raise HTTPException(409, "Check this device first.")
    if network_doors.read(check) is None:
        raise HTTPException(409, "These results can't be read, so they can't be changed.")
    network_doors.allow(check, payload.on_purpose)
    db.commit()
    return _page(db)


# -----------------------------------------
# Whose is it?
# -----------------------------------------

def _name_is_free(db: Session, name: str, but: int | None = None) -> None:
    for person in _people(db):
        if person["kind"] == "name" and person["id"] == but:
            continue
        if (person["name"] or "").casefold() == name.casefold():
            raise HTTPException(409, f"{person['name']} is on the list already.")


def _person(db: Session, number: int) -> models.NetworkPerson:
    person = db.get(models.NetworkPerson, number)
    if person is None:
        raise HTTPException(404, "That name isn't on the list any more.")
    return person


def _give(devices: list[models.NetworkDevice], user_id: int | None, person_id: int | None) -> None:
    for device in devices:
        device.user_id, device.person_id = user_id, person_id


@router.post("/devices/people")
def give_devices(
    payload: NetworkDevicePeople, db: Session = Depends(get_db), _owner: models.User = Depends(require_owner),
):
    _place(db)
    devices = [_device(db, number) for number in dict.fromkeys(payload.ids)]
    whose = payload.whose
    if whose is None:
        _give(devices, None, None)
    elif whose.kind == "name":
        _give(devices, None, _person(db, whose.id).id)
    else:
        # db.get only finds this workspace's (tenancy.py)
        if db.get(models.User, whose.id) is None:
            raise HTTPException(404, "That person isn't here any more.")
        _give(devices, whose.id, None)
    db.commit()
    return _page(db)


@router.post("/people")
def add_person(
    payload: NetworkPersonAdd, db: Session = Depends(get_db), _owner: models.User = Depends(require_owner),
):
    _place(db)
    devices = [_device(db, number) for number in dict.fromkeys(payload.ids)]
    if (db.scalar(select(func.count()).select_from(models.NetworkPerson)) or 0) >= network.MOST_NAMES:
        raise HTTPException(409, f"That's {network.MOST_NAMES} names, the most there can be. Take one away first.")
    _name_is_free(db, payload.name)
    person = models.NetworkPerson(name=payload.name)
    db.add(person)
    db.flush()
    _give(devices, None, person.id)
    db.commit()
    return _page(db)


@router.patch("/people/{number}")
def rename_person(
    number: int, payload: NetworkPersonName, db: Session = Depends(get_db), _owner: models.User = Depends(require_owner),
):
    _place(db)
    person = _person(db, number)
    _name_is_free(db, payload.name, but=person.id)
    person.name = payload.name
    db.commit()
    return _page(db)


@router.delete("/people/{number}")
def remove_person(number: int, db: Session = Depends(get_db), _owner: models.User = Depends(require_owner)):
    _place(db)
    person = _person(db, number)
    _give(list(db.scalars(select(models.NetworkDevice).where(models.NetworkDevice.person_id == person.id))), None, None)
    db.flush()
    db.delete(person)
    db.commit()
    return _page(db)


assert timedelta(minutes=2) < network.QUIET_AFTER  # longer than the time between check-ins
