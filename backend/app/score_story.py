"""Why the score changed, for each step in its history.

Nothing extra is stored. A snapshot is saved in the same moment as the change
that caused it (see score.py), so the reason is in the audit log right next to
it. Without such an entry it was the calendar: a task became late, or a phone
check got too old. What can't be known isn't guessed: then only the part of the
score is named.

Everyone in the workspace sees the score, so only things everyone can see are
named: checklist items, risks and tasks. Devices, the network and online
accounts are only mentioned as a whole.
"""

import re
from datetime import timedelta
from itertools import pairwise

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models

# A save and its snapshot are in one commit, so they're moments apart.
SAME_MOMENT = timedelta(seconds=5)

# The part of the score, the column with its points, and the kind of audit entry that moves it.
NAMED = (("controls", "controls_points", "assessment"), ("risks", "risks_points", "risk"), ("actions", "actions_points", "remediation"))
WHOLE = (("devices", "devices_points"), ("network", "network_points"), ("accounts", "accounts_points"))

_LABEL = re.compile(r'"(.*)"', re.S)


def _entries(db: Session, points: list[models.ScoreSnapshot]) -> dict[int, dict[str, models.AuditEvent]]:
    """For each snapshot, the last entry of each kind that was saved with it."""
    if not points:
        return {}
    kinds = [*(kind for _, _, kind in NAMED), "workspace"]
    rows = db.execute(
        select(models.AuditEvent.id, models.AuditEvent.occurred_at, models.AuditEvent.entity_type)
        .where(models.AuditEvent.occurred_at >= points[0].recorded_at - SAME_MOMENT)
        .where(models.AuditEvent.entity_type.in_(kinds))
        .order_by(models.AuditEvent.occurred_at, models.AuditEvent.id)
    ).all()
    matched: dict[int, dict[str, int]] = {}
    at = 0
    for point in points:
        while at < len(rows) and rows[at].occurred_at < point.recorded_at - SAME_MOMENT:
            at += 1
        for row in rows[at:]:
            if row.occurred_at > point.recorded_at + timedelta(seconds=1):
                break
            matched.setdefault(point.id, {})[row.entity_type] = row.id
    wanted = [id for found in matched.values() for id in found.values()]
    events = {}
    for start in range(0, len(wanted), 500):
        for event in db.scalars(select(models.AuditEvent).where(models.AuditEvent.id.in_(wanted[start:start + 500]))):
            events[event.id] = event
    return {point: {kind: events[id] for kind, id in found.items()} for point, found in matched.items()}


def _named(part: str, gain: int, event: models.AuditEvent | None) -> dict:
    reason = {"part": part, "gain": gain, "did": None, "name": None, "control": None, "status": None}
    if event is None:
        # Nobody saved anything, so a day went by: that only makes a task late.
        if part == "actions" and gain < 0:
            reason["did"] = "late"
        return reason
    did = event.action.rsplit(".", 1)[-1]
    reason["did"] = did if did in ("create", "update", "delete") else None
    if did == "delete":
        return reason  # it's gone, so its name isn't shown again
    label = _LABEL.search(event.summary or "")
    name = label[1] if label else None
    if part == "controls" and name and ": " in name:
        reason["control"], name = name.split(": ", 1)
    reason["name"] = name
    status = (event.changes or {}).get("status")
    reason["status"] = status[1] if isinstance(status, list) and len(status) == 2 else None
    return reason


def reasons(db: Session, points: list[models.ScoreSnapshot]) -> dict[int, list[dict]]:
    """Snapshot id -> what moved the score since the one before, biggest first."""
    entries = _entries(db, points[1:])
    found = {}
    for before, now in pairwise(points):
        joined = [
            {"part": part, "gain": 0, "did": "joined" if getattr(before, column) is None else "left", "name": None, "control": None, "status": None}
            for part, column in WHOLE if (getattr(before, column) is None) != (getattr(now, column) is None)
        ]
        if joined:
            # Every part is worth a different number of points from here on, so comparing them says nothing.
            found[now.id] = joined
            continue
        switched = entries.get(now.id, {}).get("workspace")
        if switched and "profile" in (switched.changes or {}):
            # The other checklist, so these are other questions.
            found[now.id] = [{"part": "controls", "gain": now.controls_points - before.controls_points, "did": "switched", "name": None, "control": None, "status": None}]
            continue
        moved = []
        for part, column, kind in NAMED:
            if gain := getattr(now, column) - getattr(before, column):
                moved.append(_named(part, gain, entries.get(now.id, {}).get(kind)))
        for part, column in WHOLE:
            if gain := (getattr(now, column) or 0) - (getattr(before, column) or 0):
                moved.append({"part": part, "gain": gain, "did": None, "name": None, "control": None, "status": None})
        found[now.id] = sorted(moved, key=lambda one: -abs(one["gain"]))
    return found
