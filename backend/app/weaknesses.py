"""Known weaknesses: is a device's model on the public list of ones attackers have used?

The list is CISA's "Known Exploited Vulnerabilities". It names a maker and says
in words which models, but never which versions, so a match is always "this model
MAY be affected": yours may have been fixed by an update. Nothing here, and
nothing on the page, may say more than that.

A match needs the same maker AND the model's own code ("X100" in "Example X100
Router") as a whole word. A device without a maker, or without a code in its
model, can't be compared: that's "not checked", never "fine". Nor can what the
list names by its system ("iOS", "Windows") and not by its model: computers,
phones and tablets, and anything by the makers in BY_SYSTEM.

The whole list is downloaded and searched here (public_lists.py), so no maker or
model is ever sent out. It's downloaded at most once a day, and only once someone
here uses the Network page, or has a Mac that sends app versions (app_watch.py, web.py). SECURITY_HUB_WEAKNESS_LIST=off turns that off.

CISA gives the list away for any use (CC0 1.0), without its logo and without
saying or hinting that it endorses anything:
https://www.cisa.gov/sites/default/files/licenses/kev/license.txt
"""

import json
import re
from datetime import date

from .public_lists import PublicList

LIST_URL = "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"
SHOWN = 5
BY_SYSTEM = {"apple", "google", "microsoft"}
KINDS_BY_SYSTEM = {"computer", "phone", "tablet"}

_ID = re.compile(r"CVE-\d{4}-\d{4,7}")
_WORD = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
# Letters and digits together that aren't a model: speeds, sizes, versions, standards.
_NOT_A_MODEL = re.compile(r"\d+(\.\d+)?(ghz|mhz|mbps|gbps|gb|tb|mb|k|g|p|w|v|nd|rd|th|st|inch|in|port)|ipv[46]|wi?fi\d+|v\d+|gen\d+|\d{3,}(ac|ax|be|n|g)|x(86|64)|usb\d|h26[45]|mp[34]")


def _words(text: str) -> list[str]:
    """ "D-100 router" and "D100 Router" give the same words."""
    return [word.replace("-", "") for word in _WORD.findall(text.lower())]


def _line(value, most: int) -> str:
    text = value if isinstance(value, str) else ""
    return " ".join("".join(char if char.isprintable() else " " for char in text).split())[:most]


def parse(text: str) -> list[dict]:
    """The entries that can be used. Raises ValueError if it isn't the list at all."""
    data = json.loads(text)
    if not isinstance(data, dict) or not isinstance(data.get("vulnerabilities"), list):
        raise ValueError("not the list")
    found = []
    for item in data["vulnerabilities"]:
        if not isinstance(item, dict) or not _ID.fullmatch(str(item.get("cveID"))):
            continue
        maker = _words(_line(item.get("vendorProject"), 120))
        try:
            added = date.fromisoformat(str(item.get("dateAdded")))
        except ValueError:
            continue
        if maker:
            words = _words(" ".join(_line(item.get(key), 2000) for key in ("product", "vulnerabilityName", "shortDescription")))
            found.append({
                "id": item["cveID"], "name": _line(item.get("vulnerabilityName"), 200) or item["cveID"], "added": added,
                "maker": maker[0], "product": _line(item.get("product"), 120).lower(), "words": frozenset(words), "pairs": frozenset(zip(words, words[1:])),
            })
    return found


LIST = PublicList(
    file="weaknesses.json", url=LIST_URL, setting="SECURITY_HUB_WEAKNESS_LIST", every=24 * 3600, fewest=500, parse=parse,
    called="The list of known weaknesses", normally=True,
)
forget, update = LIST.forget, LIST.update


def list_date() -> date | None:
    """When this server got its list, or None without one."""
    return date.fromtimestamp(LIST.changed_at()) if LIST.read() is not None else None


def _codes(model: str) -> tuple[set[str], set[tuple[str, str]]]:
    """The model's own codes: by themselves, and short ones ("C7") only with the word before."""
    words = _words(model)
    alone, pairs = set(), set()
    for before, word in zip([None, *words], words):
        if re.search(r"[a-z]", word) and re.search(r"\d", word) and not _NOT_A_MODEL.fullmatch(word):
            if len(word) >= 4:
                alone.add(word)
            elif before:
                pairs.add((before, word))
    return alone, pairs


def check(maker: str | None, model: str | None) -> list[dict] | None:
    """What this model may be affected by, newest first. None: it couldn't be compared."""
    entries = LIST.read()
    if entries is None or not maker or not model or not _words(maker):
        return None
    alone, pairs = _codes(model)
    if not alone and not pairs:
        return None
    first = _words(maker)[0]
    if first in BY_SYSTEM:
        return None
    found = [
        {key: entry[key] for key in ("id", "name", "added")} for entry in entries
        if entry["maker"] == first and (alone & entry["words"] or pairs & entry["pairs"])
    ]
    return sorted(found, key=lambda item: (item["added"], item["id"]), reverse=True)


def for_device(kind: str, maker: str | None, model: str | None, steps: dict | None) -> dict | None:
    """For the page. `settled`: they said they updated it, after the newest of these was listed."""
    found = None if kind in KINDS_BY_SYSTEM else check(maker, model)
    if found is None:
        return None
    updated = max((steps or {}).get(key) or "" for key in ("known", "update"))  # dates: "2026-12-31"
    return {
        "found": found[:SHOWN], "count": len(found),
        "settled": bool(found) and updated >= found[0]["added"].isoformat(),
    }
