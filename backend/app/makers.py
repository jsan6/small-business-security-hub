"""Who made a device, from the first half of its hardware address.

`maker(...)` is the only way in. In this order:
  1. a private (made-up) address: no maker, and it's never looked up;
  2. the public IEEE list, kept on this server;
  3. what the device says about itself;
  4. None: the page says "Maker unknown".

The whole list is downloaded and searched here (public_lists.py), so no address
is ever sent out. Downloading is OFF unless SECURITY_HUB_MAKER_LIST=on, until its
terms have been checked, and then happens at most once a month.
"""

import csv
import io
import re

from .public_lists import PublicList

LIST_URL = "https://standards-oui.ieee.org/oui/oui.csv"
MOST_LENGTH = 120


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


LIST = PublicList(
    file="makers.csv", url=LIST_URL, setting="SECURITY_HUB_MAKER_LIST", every=30 * 24 * 3600, fewest=1000, parse=parse,
    called="The list of device makers",
)
forget, update = LIST.forget, LIST.update


def maker(hardware: str | None, announced: str | None = None) -> str | None:
    if hardware and not is_private(hardware):
        if found := (LIST.read() or {}).get(hardware.replace(":", "").upper()[:6]):
            return found
    return tidy(announced)
