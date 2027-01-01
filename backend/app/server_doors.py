"""Which doors are open on a server you proved is yours. Security Hub itself does this check, for owners.

A DNS record proves that you control a name, but a name can point at anyone's
server. So before every check, not once and for all:

1. The domain's TXT record is looked up again (domains_api.py).
2. Its address must be public, as for every domain check (domain_network.py).
3. A small file with this workspace's code is read from that exact address, the
   one that will be checked. No redirects: they could lead somewhere else.
4. An address that many websites share (such as Cloudflare's) is refused. Your
   file is there, but the machine isn't yours.

Then each door on a short fixed list gets one connection that's closed again.
Nothing is ever sent through it. At most once an hour for each domain.

Everything open that you didn't say should be is worth a look: a server on the
internet is often found within hours by people trying every door.
"""

import errno
import ipaddress
import socket
import time
from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import models, sealing
from .domain_network import DomainNetwork, FetchFailed, is_public_address, public_address

DOORS = {
    21: "ftp", 22: "ssh", 23: "telnet", 80: "website", 443: "website", 445: "files",
    1433: "database", 3306: "database", 3389: "screen", 5432: "database", 5900: "screen", 6379: "database",
    8080: "settings", 8443: "settings", 9200: "database", 27017: "database",
}
SHOULD_BE_OPEN = [80, 443]  # until you say otherwise

FILE = "/.well-known/security-hub.txt"
DOOR_SECONDS = 1.0
PAUSE_SECONDS = 0.1
AGAIN_AFTER = timedelta(hours=1)

# What services that put many websites behind the same addresses add to every answer.
_SHARED_HEADERS = {
    "cf-ray", "x-amz-cf-id", "x-vercel-id", "x-nf-request-id", "x-github-request-id", "x-shopid", "x-wix-request-id",
    "x-served-by", "x-akamai-transformed", "x-azure-ref", "fly-request-id", "x-render-origin-server",
}
_SHARED_SERVERS = ("cloudflare", "cloudfront", "akamai", "netlify", "vercel", "github.com", "squarespace", "fastly", "pepyaka")


class NotProved(Exception):
    """This address isn't shown to be yours. The message says why, and nothing was checked."""


class CouldntConnect(Exception):
    """Something went wrong here, not at the server."""


class ServerNetwork(DomainNetwork):
    """The network for domain checks, and one connection to one door."""

    def knock(self, address: str, door: int) -> str:
        """ "open", "closed" or "silent". The last checks before a server is touched are here."""
        if door not in DOORS or not _checkable(address):
            raise ValueError("Not a door, or an address, that may be checked.")
        return self._connect(address, door)

    def _connect(self, address: str, door: int) -> str:
        try:
            socket.create_connection((address, door), timeout=DOOR_SECONDS).close()
        except (ConnectionRefusedError, ConnectionResetError):
            return "closed"
        except OSError as error:
            if isinstance(error, TimeoutError) or error.errno in (errno.EHOSTUNREACH, errno.EHOSTDOWN):
                return "silent"
            raise CouldntConnect() from None  # our own connection: it says nothing about the server
        return "open"

    def pause(self) -> None:
        time.sleep(PAUSE_SECONDS)


def _checkable(address: str) -> bool:
    try:
        return ipaddress.ip_address(address).version == 4 and is_public_address(address)
    except ValueError:
        return False


def _shared(headers: dict[str, str]) -> bool:
    named = f"{headers.get('server', '')} {headers.get('via', '')}".lower()
    return bool(_SHARED_HEADERS & headers.keys()) or any(name in named for name in _SHARED_SERVERS)


def proved_address(network: ServerNetwork, host: str, record: str) -> str:
    """The one address that may be checked now. NotProved, DomainRefused or FetchFailed otherwise."""
    address = public_address(network, host)
    if not _checkable(address):
        raise NotProved("This server only has a newer kind of address (IPv6), which can't be checked yet.")
    found = False
    for scheme in ("https", "http"):
        try:
            answer = network.request(address, host, scheme, FILE, 4096)
        except FetchFailed:
            continue
        if _shared(answer.headers):
            raise NotProved(
                "This address belongs to a service that many websites share, so it isn't yours to check. "
                "That service looks after its own doors.")
        # Exactly the code: a page that only mentions it, such as "not found: ...", proves nothing.
        found = found or (answer.status == 200 and answer.body.strip() == record.encode())
    if not found:
        raise NotProved(f"The file wasn't found at {host}{FILE}, or it holds something else than the code.")
    return address


# -----------------------------------------
# Kept for each domain
# -----------------------------------------

def of(db: Session, domain_id: int) -> models.ServerDoorCheck | None:
    return db.scalar(select(models.ServerDoorCheck).where(models.ServerDoorCheck.domain_id == domain_id))


def claim(db: Session, domain_id: int, user_id: int, now: datetime) -> bool:
    """Take this hour's check. False if there was one already."""
    C = models.ServerDoorCheck
    if of(db, domain_id) is None:
        try:
            with db.begin_nested():
                db.add(C(domain_id=domain_id, results={}))
        except IntegrityError:
            pass  # two clicks at the same moment: the other one made it
    return db.execute(  # one statement, so only one of the two counts
        update(C).where(C.domain_id == domain_id).where(C.started_at.is_(None) | (C.started_at <= now - AGAIN_AFTER))
        .values(started_at=now, agreed_by_user_id=user_id).execution_options(synchronize_session="fetch")
    ).rowcount == 1


def look(network: ServerNetwork, address: str) -> dict:
    opened, answered = [], False
    for number, door in enumerate(DOORS):
        if number:
            network.pause()
        result = network.knock(address, door)
        answered = answered or result != "silent"
        if result == "open":
            opened.append(door)
    return {"address": address, "open": opened, "answered": answered}


def read(check: models.ServerDoorCheck | None) -> dict | None:
    if check is None:
        return None
    try:
        return check.results
    except sealing.Unreadable as error:
        sealing.log_unreadable(error)
        return None


def keep(check: models.ServerDoorCheck, results: dict, now: datetime) -> None:
    allowed = (read(check) or {}).get("should_be_open", SHOULD_BE_OPEN)
    check.results, check.results_at = {**results, "should_be_open": allowed}, now


def should_be_open(check: models.ServerDoorCheck, doors: list[int]) -> None:
    check.results = {**(read(check) or {}), "should_be_open": sorted(set(doors))}


def unexpected(check: models.ServerDoorCheck | None) -> list[int]:
    results = read(check)
    if not results or check.results_at is None:
        return []
    return [door for door in results["open"] if door in DOORS and door not in results["should_be_open"]]


def describe(check: models.ServerDoorCheck | None, now: datetime) -> dict:
    results = read(check) or {}
    done = check is not None and check.results_at is not None and "open" in results
    wait = 0
    if check is not None and check.started_at is not None:
        wait = max(0, int((check.started_at + AGAIN_AFTER - now).total_seconds() + 0.999))
    return {
        "file": FILE,
        "again_in": wait,
        "doors": [{"number": number, "door": door} for number, door in DOORS.items()],
        "should_be_open": results.get("should_be_open", SHOULD_BE_OPEN),
        "found": {
            "at": check.results_at, "address": results["address"], "answered": results["answered"],
            "open": results["open"], "unexpected": unexpected(check),
        } if done else None,
    }
