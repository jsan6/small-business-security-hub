"""The security calendar: a few things worth doing again every month, quarter or year.

  GET    /calendar        what's on it, and when each is next
  POST   /calendar        turn it on
  PATCH  /calendar/{key}  {done: true}: done today. Or {next_on}: another day
  DELETE /calendar        turn it off

For owners, and off until one of them turns it on. It reminds in the bell and the weekly
email, and "Snooze" there works as for any reminder. After a month without an answer the
bell goes quiet about it: the Guides page still shows it, and it never piles up.
"""

from datetime import date, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import models
from .audit import Audit
from .auth import get_audit, require_owner
from .database import get_db

Key = Literal["backup", "router", "devices", "access"]
# How many days between, when it starts after turning it on (not all at once), and what the bell says.
ITEMS: dict[str, dict] = {
    "backup": {"every": 30, "first": 7, "title": "Check that your backup works",
               "detail": "Once a month: open your backup, and look whether a recent file is in it."},
    "router": {"every": 91, "first": 14, "title": "Look for a router update",
               "detail": "Every three months: open your router’s app or page, and install what’s new."},
    "devices": {"every": 91, "first": 21, "title": "Update what doesn’t update itself",
                "detail": "Every three months: TVs, cameras, printers and older phones or tablets."},
    "access": {"every": 365, "first": 28, "title": "Go through who has access",
               "detail": "Once a year: who can sign in here, to shared accounts and to the Wi-Fi? Take out whoever doesn’t need it."},
}
REMINDED_FOR = timedelta(days=30)
FURTHEST = timedelta(days=366)

router = APIRouter(prefix="/calendar", tags=["security calendar"], dependencies=[Depends(require_owner)])


class CalendarChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    done: Literal[True] | None = None
    next_on: date | None = None


def _today() -> date:
    return models.utc_now().date()


def _all(db: Session) -> dict[str, models.CalendarItem]:
    rows = {row.key: row for row in db.scalars(select(models.CalendarItem))}
    return {key: rows[key] for key in ITEMS if key in rows}


def _describe(db: Session) -> dict:
    rows = _all(db)
    return {"on": bool(rows), "items": [
        {"key": key, "every_days": ITEMS[key]["every"], "next_on": row.next_on, "done_on": row.done_on} for key, row in rows.items()]}


@router.get("")
def read_calendar(db: Session = Depends(get_db)):
    return _describe(db)


@router.post("", status_code=201)
def turn_on(db: Session = Depends(get_db), audit: Audit = Depends(get_audit)):
    there = _all(db)
    missing = [key for key in ITEMS if key not in there]
    for key in missing:
        db.add(models.CalendarItem(key=key, next_on=_today() + timedelta(days=ITEMS[key]["first"])))
    if missing:
        audit.log("workspace.calendar_on", "Turned the security calendar on", entity_type="workspace")
    try:
        db.commit()
    except IntegrityError:  # two owners at once: it's on either way
        db.rollback()
    return _describe(db)


@router.patch("/{key}")
def change(key: Key, payload: CalendarChange, db: Session = Depends(get_db), audit: Audit = Depends(get_audit)):
    row = _all(db).get(key)
    if row is None:
        raise HTTPException(404, "The calendar is off.")
    if bool(payload.done) == (payload.next_on is not None):
        raise HTTPException(422, "Say that it's done, or give another day.")
    if payload.done:
        row.done_on, row.next_on = _today(), _today() + timedelta(days=ITEMS[key]["every"])
        audit.log("workspace.calendar_done", f"Security calendar, done: {ITEMS[key]['title']}", entity_type="workspace")
    else:
        # A day's room: it can still be yesterday where they are.
        if not _today() - timedelta(days=1) <= payload.next_on <= _today() + FURTHEST:
            raise HTTPException(422, "Pick a day from today, at most a year ahead.")
        row.next_on = payload.next_on
    db.commit()
    return _describe(db)


@router.delete("", status_code=204)
def turn_off(db: Session = Depends(get_db), audit: Audit = Depends(get_audit)):
    rows = _all(db)
    for row in rows.values():
        db.delete(row)
    if rows:
        audit.log("workspace.calendar_off", "Turned the security calendar off", entity_type="workspace")
    db.commit()
    return Response(status_code=204)


def due(db: Session, user: models.User, today: date) -> list[tuple[models.CalendarItem, dict]]:
    if user.role != "owner":
        return []
    return [(row, ITEMS[key]) for key, row in _all(db).items() if row.next_on <= today <= row.next_on + REMINDED_FOR]
