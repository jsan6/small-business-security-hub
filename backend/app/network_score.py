"""The network score: how well the basics of your own network are covered, 0-100.

A guide to what to do next, not a promise that nothing can happen. Four parts:

    Network setup     30   The router's admin password changed (8), its updates
                           on (7), Wi-Fi with WPA2 or WPA3 (5), a guest network
                           (3). Turned off: UPnP (3), WPS or its PIN (2), sharing
                           files from the router (2).
                           From your own answers on the page.
    Check results     30   Devices you had checked that have no risky door open
                           (network_doors.py). One that stayed silent isn't counted.
    What you've done  20   Devices you looked at (8), steps for "Not mine"
                           finished (5), checklists of your devices done (7).
    Known weaknesses  20   Whether your models are on the public lists of known
                           weaknesses. Only devices of yours that say their model
                           can be compared; "I've updated it" settles one. A
                           model that MAY be affected costs half its share.

What isn't checked yet is left out and the rest is scaled up, so it never counts
for or against you; the page says "Based on 5 of 7 checks". There's no number
until three are checked: one answer says too little.

The page shows each part and check with its reason (frontend/src/data/networkScore.ts).
Homes and businesses use the same rules. A tenth of it counts in the overall score (score.py).
"""

from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from . import models, network_steps

PARTS = {"setup": 30, "checks": 30, "actions": 20, "weaknesses": 20}
# The names of the answers.
SETUP = {"admin_password": 8, "updates": 7, "wifi_security": 5, "guest": 3, "wps": 2, "upnp": 3, "file_sharing": 2}
ACTIONS = {"looked": 8, "not_mine": 5, "checklists": 7}
MAYBE = 0.5  # "may be affected" isn't "is": it costs half
NEEDED = 3
FIXES_SHOWN = 3
KEEP = timedelta(days=400)


@dataclass
class Check:
    key: str
    part: str
    worth: float
    share: float | None  # None: not checked yet
    done: int | None = None
    of: int | None = None


def _setup(answers: dict) -> list[Check]:
    share = {"yes": 1.0, "no": 0.0}  # "I don't know" isn't checked
    return [Check(key, "setup", worth, share.get(answers.get(key))) for key, worth in SETUP.items()]


def _steps_left(device: dict, steps) -> int:
    return sum(step not in device["steps"] for step in steps)


def _actions(devices: list[dict]) -> list[Check]:
    """Only what applies: with nothing marked "Not mine", there's nothing to finish."""
    checks = []

    def add(key: str, done: int, of: int) -> None:
        if of:
            checks.append(Check(key, "actions", ACTIONS[key], done / of, done, of))

    add("looked", sum(d["answer"] in ("mine", "not_mine") for d in devices), len(devices))
    unwanted = [d for d in devices if d["answer"] == "not_mine"]
    add("not_mine", sum(not _steps_left(d, network_steps.NOT_MINE) for d in unwanted), len(unwanted))
    listed = [d for d in devices if d["answer"] == "mine" and d["checklist"]]
    steps = sum(len(d["checklist"]) for d in listed)
    add("checklists", steps - sum(_steps_left(d, d["checklist"]) for d in listed), steps)
    return checks


def checks_for(answers: dict, devices: list[dict]) -> list[Check]:
    return [
        *_setup(answers), _ports(devices), *_actions(devices), _known(devices),
    ]


def _doors(device: dict) -> dict | None:
    """What the last check of its doors found, if it answered."""
    found = (device.get("doors") or {}).get("found")
    return found if found and found["answered"] else None


def _ports(devices: list[dict]) -> Check:
    checked = [found for device in devices if (found := _doors(device))]
    fine = sum(not found["to_close"] for found in checked)
    share = fine / len(checked) if checked else None
    return Check("ports", "checks", PARTS["checks"], share, *((fine, len(checked)) if checked else ()))


def _open_weakness(device: dict) -> bool:
    known = device.get("weaknesses")
    return bool(known and known["found"] and not known["settled"])


def _known(devices: list[dict]) -> Check:
    compared = [d for d in devices if d.get("weaknesses") is not None]
    if not compared:
        return Check("known", "weaknesses", PARTS["weaknesses"], None)
    fine = sum(not _open_weakness(d) for d in compared)
    share = (fine + MAYBE * (len(compared) - fine)) / len(compared)
    return Check("known", "weaknesses", PARTS["weaknesses"], share, fine, len(compared))


def number(checks: list[Check]) -> int | None:
    counted = [check for check in checks if check.share is not None]
    if len(counted) < NEEDED:
        return None
    return round(100 * sum(check.worth * check.share for check in counted) / sum(check.worth for check in counted))


def _fixes(answers: dict, devices: list[dict], now: int) -> tuple[list[dict], int]:
    """What helps most, with what each adds by itself, one of each kind. And the score once all of them are done."""
    def after(new_answers: dict, new_devices: list[dict]) -> int:
        return number(checks_for(new_answers, new_devices)) or 0

    def with_device(device: dict, **change):
        """That one device different, on top of what's different already."""
        return lambda known, all_of_them: (known, [{**one, **change} if one["id"] == device["id"] else one for one in all_of_them])

    def add(key: str, done, device: dict | None = None) -> None:
        found.append((after(*done(answers, devices)) - now, done, {
            "key": key, "device": device and {"id": device["id"], "name": device["called"]},
        }))

    found: list[tuple] = []
    for key in SETUP:
        if answers.get(key) == "no":
            add(key, lambda known, all_of_them, key=key: ({**known, key: "yes"}, all_of_them))
    if any(d["answer"] not in ("mine", "not_mine") for d in devices):
        # Looked at, with nothing to do afterwards: what it's worth by itself.
        add("looked", lambda known, all_of_them: (known, [
            {**d, "answer": "mine", "checklist": ()} if d["answer"] not in ("mine", "not_mine") else d for d in all_of_them]))
    for key, answer in (("not_mine", "not_mine"), ("checklists", "mine")):
        best = None
        for device in (d for d in devices if d["answer"] == answer):
            if key == "checklists" and not device.get("here", True):
                continue  # asleep or out of the house: nothing you can do to it now
            steps = network_steps.NOT_MINE if key == "not_mine" else device["checklist"]
            if left := _steps_left(device, steps):
                done = with_device(device, steps=sorted({*device["steps"], *steps}))
                worth = after(*done(answers, devices))
                # In a big home one device is worth a point at most: then the one with most left to do.
                if best is None or (worth, left) > best[0]:
                    best = (worth, left), done, device
        if best:
            add(key, best[1], best[2])
    if weak := next((d for d in devices if _open_weakness(d) and d.get("here", True)), None):
        add("known", with_device(weak, weaknesses={**weak["weaknesses"], "settled": True}), weak)
    if ajar := next((d for d in devices if (known := _doors(d)) and known["to_close"] and d.get("here", True)), None):
        add("ports", with_device(ajar, doors={"found": {**ajar["doors"]["found"], "to_close": []}}), ajar)
    shown = sorted((fix for fix in found if fix[0] > 0), key=lambda fix: -fix[0])[:FIXES_SHOWN]
    together = (answers, devices)
    for _, done, _ in shown:
        together = done(*together)
    return [{**fix, "gain": gain} for gain, _, fix in shown], after(*together)


def work_out(answers: dict, devices: list[dict]) -> dict:
    checks = checks_for(answers, devices)
    counted = [check for check in checks if check.share is not None]
    score = number(checks)
    parts = []
    for key, most in PARTS.items():
        mine = [check for check in checks if check.part == key]
        known = [check for check in mine if check.share is not None]
        parts.append({
            "key": key, "most": most,
            "points": round(sum(check.worth * check.share for check in known)) if known else None,
            "of": round(sum(check.worth for check in known)),
            "checks": [
                {"key": check.key, "worth": check.worth, "points": None if check.share is None else round(check.worth * check.share, 1),
                 "done": check.done, "of": check.of}
                for check in mine
            ],
        })
    fixes, after = ([], None) if score is None else _fixes(answers, devices, score)
    return {
        "score": score, "checked": len(counted), "of": len(checks), "needed": max(0, NEEDED - len(counted)),
        "parts": parts, "fixes": fixes, "after": after,
    }


# -----------------------------------------
# Over time
# -----------------------------------------

def latest(db: Session) -> models.NetworkScore | None:
    N = models.NetworkScore
    return db.scalar(select(N).order_by(N.recorded_at.desc(), N.id.desc()).limit(1))


def record(db: Session, score: int | None, checked: int, now: datetime) -> None:
    """Keep it if it changed. Doesn't commit."""
    N = models.NetworkScore
    last = latest(db)
    if (last.score, last.checked) == (score, checked) if last else score is None:
        return
    db.add(N(recorded_at=now, score=score, checked=checked))
    db.execute(delete(N).where(N.recorded_at < now - KEEP))


def week_ago(db: Session, now: datetime) -> models.NetworkScore | None:
    N = models.NetworkScore
    return db.scalar(
        select(N).where(N.recorded_at <= now - timedelta(days=7)).order_by(N.recorded_at.desc(), N.id.desc()).limit(1))


def trend(db: Session, score: int | None, checked: int, now: datetime) -> dict | None:
    """Since a week ago. `same_checks`: is it about the same number of checks?"""
    before = week_ago(db, now)
    if score is None or before is None or before.score is None:
        return None
    return {"change": score - before.score, "same_checks": before.checked == checked}
