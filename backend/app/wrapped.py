"""Security Wrapped: a friendly look back at one month.

Every figure is worked out from data that's already stored, so nothing new is
recorded for it:

    Score at the start and end   the score snapshot in force at each moment
    Devices joined the score     the first snapshot in the month with device
                                 points, after one without (the parts'
                                 maximums change then, see score.py)
    Network joined the score     the same, for the network score
    Accounts joined the score    the same, for the online accounts
    Actions completed            RemediationAction.completed_at in the month
    Risks mitigated              audit "risk.update" events whose status
                                 changed to mitigated
    Controls put in place        audit "assessment.create"/"assessment.update"
                                 events whose status became in place, counted
                                 once per control
    Biggest win                  the largest rise between two snapshots, and
                                 the part that rose most; otherwise the most
                                 serious risk mitigated
    Days with nothing overdue    days whose end-of-day snapshot has full
                                 follow-through points, out of the days the
                                 workspace had a score
    Devices that reported daily  each device with a report on every day it was
                                 paired that month (only 90 reports are kept,
                                 so older months may not have enough history)
    Top closers (business only)  who marked the most actions done, by name,
                                 at most 3, current members only

It belongs to the current workspace like everything else (tenancy.py) and any
member can see it. Only totals leave the server: never audit rows, emails or
addresses. Months follow the person's own calendar (utc_offset_minutes).
"""

import re
from collections import Counter
from datetime import date, datetime, time, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import devices, models, schemas, score
from .auth import current_user
from .database import get_db

TOP_CLOSERS_SHOWN = 3
_LEVEL_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}
_MONTH = re.compile(r"^(\d{4})-(0[1-9]|1[0-2])$")


def _counted(snapshot: models.ScoreSnapshot) -> tuple[bool, bool, bool]:
    """Which of the extra parts it has: devices, the network, accounts. They set the scale."""
    return snapshot.devices_points is not None, snapshot.network_points is not None, snapshot.accounts_points is not None


def _maxes(snapshot: models.ScoreSnapshot) -> dict[str, int]:
    return score.maxes(*_counted(snapshot))


def _parts(snapshot: models.ScoreSnapshot) -> dict[str, int | None]:
    return {
        "controls": snapshot.controls_points,
        "devices": snapshot.devices_points,
        "network": snapshot.network_points,
        "accounts": snapshot.accounts_points,
        "risks": snapshot.risks_points,
        "actions": snapshot.actions_points,
    }


class Month:
    """One calendar month in the person's own time zone, as UTC instants."""

    def __init__(self, year: int, month: int, offset: timedelta, now: datetime):
        self.year, self.month, self.offset = year, month, offset
        self.first = date(year, month, 1)
        self.next_first = date(year + month // 12, month % 12 + 1, 1)
        self.start = self.at(self.first)
        self.end = self.at(self.next_first)
        today = (now + offset).date()
        # The current month counts up to now; a past month to its last moment.
        self.complete = now >= self.end
        self.until = self.end if self.complete else now
        self.last_day = (self.next_first - timedelta(days=1)) if self.complete else today

    def at(self, day: date) -> datetime:
        """The UTC instant at which `day` begins locally."""
        return datetime.combine(day, time(), tzinfo=timezone.utc) - self.offset

    def local_date(self, moment: datetime) -> date:
        return (moment + self.offset).date()

    def days(self, first: date | None = None):
        day = max(first or self.first, self.first)
        while day <= self.last_day:
            yield day
            day += timedelta(days=1)

    @property
    def key(self) -> str:
        return f"{self.year:04d}-{self.month:02d}"


def first_month(db: Session, offset: timedelta) -> str | None:
    """The earliest month with any score or activity, in the person's calendar."""
    earliest = [
        db.scalar(select(func.min(models.ScoreSnapshot.recorded_at))),
        db.scalar(select(func.min(models.AuditEvent.occurred_at))),
    ]
    found = [moment for moment in earliest if moment is not None]
    if not found:
        return None
    moment = min(found)
    moment = moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)
    local = (moment + offset).date()
    return f"{local.year:04d}-{local.month:02d}"


def _snapshots(db: Session, month: Month) -> tuple[models.ScoreSnapshot | None, list[models.ScoreSnapshot]]:
    """The snapshot in force when the month began, and those recorded during it (so far)."""
    before = db.scalars(
        select(models.ScoreSnapshot)
        .where(models.ScoreSnapshot.recorded_at < month.start)
        .order_by(models.ScoreSnapshot.recorded_at.desc(), models.ScoreSnapshot.id.desc())
        .limit(1)
    ).first()
    during = db.scalars(
        select(models.ScoreSnapshot)
        .where(models.ScoreSnapshot.recorded_at >= month.start)
        .where(models.ScoreSnapshot.recorded_at < month.until)
        .order_by(models.ScoreSnapshot.recorded_at, models.ScoreSnapshot.id)
    ).all()
    return before, list(during)


def _events(db: Session, month: Month, *actions: str) -> list[models.AuditEvent]:
    return list(db.scalars(
        select(models.AuditEvent)
        .where(models.AuditEvent.action.in_(actions))
        .where(models.AuditEvent.occurred_at >= month.start)
        .where(models.AuditEvent.occurred_at < month.until)
        .order_by(models.AuditEvent.occurred_at, models.AuditEvent.id)
    ))


def _became(event: models.AuditEvent, status: str) -> bool:
    change = (event.changes or {}).get("status")
    return isinstance(change, list) and len(change) == 2 and change[1] == status and change[0] != status


def _joined(before, during, part: str) -> datetime | None:
    previous = before
    for snapshot in during:
        # Only a switch if there was a score without the part before it.
        if previous is not None and _parts(previous)[part] is None and _parts(snapshot)[part] is not None:
            return snapshot.recorded_at
        previous = snapshot
    return None


def _biggest_rise(before, during, month: Month) -> dict | None:
    best = None
    previous = before
    for snapshot in during:
        # A change of scale (devices, the network or accounts joining or leaving) isn't a win or a loss.
        same_scale = previous is not None and _counted(previous) == _counted(snapshot)
        if same_scale and snapshot.score > previous.score:
            rise = snapshot.score - previous.score
            if best is None or rise > best["rise"]:
                gains = {
                    part: (now or 0) - (_parts(previous)[part] or 0)
                    for part, now in _parts(snapshot).items()
                }
                part = max(gains, key=lambda name: gains[name])
                best = {"kind": "score_rise", "rise": rise, "part": part,
                        "on": month.local_date(snapshot.recorded_at)}
        previous = snapshot
    return best


def _clear_days(before, during, month: Month) -> tuple[int, int]:
    """(days ending with nothing overdue, days the workspace had a score)."""
    timeline = ([before] if before else []) + during
    clear = scored = 0
    index, current = 0, None
    for day in month.days():
        end_of_day = min(month.at(day + timedelta(days=1)), month.until)
        while index < len(timeline) and timeline[index].recorded_at < end_of_day:
            current = timeline[index]
            index += 1
        if current is None:
            continue
        scored += 1
        if current.actions_points >= _maxes(current)["actions"]:
            clear += 1
    return clear, scored


def _steady_devices(db: Session, month: Month) -> dict[str, int]:
    """Devices with a report on every day they were paired this month."""
    steady = tracked = unknown = 0
    for device in db.scalars(select(models.Device)):
        paired = device.paired_at if device.paired_at.tzinfo else device.paired_at.replace(tzinfo=timezone.utc)
        if paired >= month.until:
            continue
        days = list(month.days(month.local_date(paired)))
        if not days:
            continue
        reports = db.scalars(
            select(models.DeviceReport.received_at).where(models.DeviceReport.device_id == device.id)
        ).all()
        reports = [r if r.tzinfo else r.replace(tzinfo=timezone.utc) for r in reports]
        # Older reports are trimmed; if any were, the start of the month may be missing.
        if len(reports) >= devices.REPORTS_KEPT_PER_DEVICE and min(reports) > month.at(days[0]):
            unknown += 1
            continue
        tracked += 1
        reported = {month.local_date(r) for r in reports}
        if all(day in reported for day in days):
            steady += 1
    return {"steady": steady, "tracked": tracked, "not_enough_history": unknown}


def _top_closers(db: Session, events: list[models.AuditEvent]) -> list[dict]:
    counts = Counter(
        event.actor_user_id for event in events
        if event.actor_user_id is not None and _became(event, "done")
    )
    if not counts:
        return []
    names = dict(db.execute(
        select(models.User.id, models.User.name)
        .where(models.User.id.in_(counts))
        .where(models.User.is_active.is_(True))
    ).all())
    ranked = sorted(
        ((names[user_id], count, user_id) for user_id, count in counts.items() if user_id in names),
        key=lambda person: (-person[1], person[0].lower(), person[2]),
    )
    return [{"name": name, "closed": count} for name, count, _ in ranked[:TOP_CLOSERS_SHOWN]]


def build(db: Session, month: Month) -> dict:
    before, during = _snapshots(db, month)
    end = during[-1] if during else before

    completed = db.scalar(
        select(func.count()).select_from(models.RemediationAction)
        .where(models.RemediationAction.completed_at >= month.start)
        .where(models.RemediationAction.completed_at < month.until)
    ) or 0

    risk_events = [event for event in _events(db, month, "risk.update") if _became(event, "mitigated")]
    mitigated_ids = {event.entity_id for event in risk_events}

    controls = set()
    for event in _events(db, month, "assessment.create", "assessment.update"):
        if _became(event, "in_place"):
            key = (event.changes or {}).get("control_key", [None, None])[1]
            if key is None:
                item = db.get(models.ControlAssessment, int(event.entity_id)) if (event.entity_id or "").isdigit() else None
                key = item.control_key if item else f"#{event.entity_id}"
            controls.add(str(key).upper())

    joined = {part: _joined(before, during, part) for part in ("devices", "network", "accounts")}
    win = _biggest_rise(before, during, month)
    if win is None and mitigated_ids:
        risks = db.scalars(select(models.Risk).where(
            models.Risk.id.in_([int(i) for i in mitigated_ids if (i or "").isdigit()])
        )).all()
        if risks:
            top = min(risks, key=lambda r: (_LEVEL_ORDER[score.risk_level(r.likelihood, r.impact)], r.title.lower(), r.id))
            win = {"kind": "risk_mitigated", "title": top.title, "level": score.risk_level(top.likelihood, top.impact)}

    clear, scored = _clear_days(before, during, month)
    profile = score.current_profile(db)
    closers = _top_closers(db, _events(db, month, "remediation.create", "remediation.update")) if profile == "business" else []

    quiet = not (during or completed or mitigated_ids or controls)

    end_parts = None
    if end is not None:
        maxes = _maxes(end)
        end_parts = {
            "score": end.score,
            "controls_points": end.controls_points,
            "risks_points": end.risks_points,
            "actions_points": end.actions_points,
            "devices_points": end.devices_points,
            "network_points": end.network_points,
            "accounts_points": end.accounts_points,
            "controls_max": maxes["controls"],
            "risks_max": maxes["risks"],
            "actions_max": maxes["actions"],
            "devices_max": maxes["devices"],
            "network_max": maxes["network"],
            "accounts_max": maxes["accounts"],
        }

    return {
        "month": month.key,
        "complete": month.complete,
        "through": month.last_day,
        "profile": profile,
        "quiet": quiet,
        "score_start": before.score if before else None,
        "score_end": end.score if end else None,
        "end_parts": end_parts,
        **{f"{part}_joined_on": month.local_date(moment) if moment else None for part, moment in joined.items()},
        "actions_completed": completed,
        "risks_mitigated": len(mitigated_ids),
        "controls_in_place": len(controls),
        "biggest_win": win,
        "clear_days": clear,
        "scored_days": scored,
        "devices": _steady_devices(db, month),
        "top_closers": closers,
    }


# -----------------------------------------
# Route
# -----------------------------------------

router = APIRouter(prefix="/wrapped", tags=["wrapped"])


def parse_month(value: str, offset: timedelta, now: datetime) -> Month:
    match = _MONTH.match(value)
    if not match:
        raise HTTPException(422, "month must look like 2026-11")
    month = Month(int(match[1]), int(match[2]), offset, now)
    if month.start > now:
        raise HTTPException(422, "That month hasn't started yet")
    return month


@router.get("", response_model=schemas.WrappedRead)
def get_wrapped(
    month: str = Query(description="The month to look back on, YYYY-MM"),
    utc_offset_minutes: int = Query(default=0, ge=-14 * 60, le=14 * 60,
                                    description="How far the person's clock is ahead of UTC"),
    db: Session = Depends(get_db),
    _user: models.User = Depends(current_user),
):
    offset = timedelta(minutes=utc_offset_minutes)
    now = datetime.now(timezone.utc)
    result = build(db, parse_month(month, offset, now))
    result["first_month"] = first_month(db, offset)
    return result
