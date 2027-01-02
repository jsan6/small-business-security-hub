"""Guides: longer things to do once, like freezing your credit, and how far someone got.

  GET    /guides          this person's progress, and only theirs
  PUT    /guides/{guide}  save it: {done: [step], remind_on?}
  DELETE /guides/{guide}  forget it

The words and links are in the frontend (frontend/src/data/). Security Hub never
contacts a credit bureau or anyone else here: a step is "done" when the person says so.

Progress is private: owners don't see it, not even in the workspace's download. Which
steps someone did is encrypted, because "no credit freeze" would help an identity thief.
"""

from datetime import date, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import models, sealing
from .auth import current_user
from .database import get_db

Guide = Literal["credit_freeze", "footprint", "new_phone", "we_moved"]
# The same steps are in the frontend; tests/guides.test.ts compares them.
STEPS: dict[str, tuple[str, ...]] = {
    "credit_freeze": ("equifax", "experian", "transunion"),
    "footprint": (
        "google", "california", "donotcall",
        "spokeo", "whitepages", "beenverified", "intelius", "truepeoplesearch", "fastpeoplesearch", "radaris", "mylife", "nuwber",
    ),
    "new_phone": ("backup", "copy", "codes", "lock", "update", "find", "number", "accounts", "erase", "list"),
    "we_moved": ("locks", "router", "left_here", "left_there", "bank", "mail", "missing", "scams", "scan", "kit"),
}
# What the bell says on the day they picked. A guide without a line here has no reminder.
REMINDERS = {
    "credit_freeze": ("Lift your credit freeze, if you still need to",
                      "You asked for this reminder. Pick an end date when you lift it, so that you’re protected again afterwards."),
    "footprint": ("Look again whether people-search sites list you",
                  "You asked for this reminder. Sites can list you again after a while."),
}
FURTHEST = timedelta(days=366 * 2)
# How long a reminder shows when nothing is done about it.
REMINDED_FOR = timedelta(days=30)

router = APIRouter(prefix="/guides", tags=["guides"])


class GuideSave(BaseModel):
    model_config = ConfigDict(extra="forbid")
    done: list[Annotated[str, Field(max_length=40)]] = Field(max_length=40)
    remind_on: date | None = None


def _read(row: models.GuideProgress) -> dict | None:
    try:
        return row.details
    except sealing.Unreadable as error:
        sealing.log_unreadable(error)
        return None


def mine(db: Session, user: models.User) -> list[models.GuideProgress]:
    return list(db.scalars(select(models.GuideProgress).where(models.GuideProgress.user_id == user.id).order_by(models.GuideProgress.id)))


def _describe(row: models.GuideProgress) -> dict:
    details = _read(row)
    return {"guide": row.guide, "done": (details or {}).get("done", {}), "unreadable": details is None, "remind_on": row.remind_on}


@router.get("")
def read_guides(db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    return [_describe(row) for row in mine(db, user)]


@router.put("/{guide}")
def save_guide(guide: Guide, payload: GuideSave, db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    if unknown := set(payload.done) - set(STEPS[guide]):
        raise HTTPException(422, f"That guide has no step {sorted(unknown)[0]!r}.")
    if payload.remind_on is not None and guide not in REMINDERS:
        raise HTTPException(422, "That guide has no reminder.")
    today = models.utc_now().date()
    row = next((one for one in mine(db, user) if one.guide == guide), None)
    if payload.remind_on is not None and (row is None or row.remind_on != payload.remind_on):
        # A day's room: it can still be yesterday where they are.
        if not today - timedelta(days=1) <= payload.remind_on <= today + FURTHEST:
            raise HTTPException(422, "Pick a date from today, at most two years ahead.")
    before = (_read(row) or {}).get("done", {}) if row else {}
    details = {"done": {step: before.get(step, today.isoformat()) for step in STEPS[guide] if step in payload.done}}
    if row is None:
        row = models.GuideProgress(user_id=user.id, guide=guide, details=details, remind_on=payload.remind_on)
        db.add(row)
    else:
        row.details, row.remind_on, row.changed_at = details, payload.remind_on, models.utc_now()
    try:
        db.commit()
    except IntegrityError:  # two tabs at once: the other one was first
        db.rollback()
        raise HTTPException(409, "This was just saved somewhere else. Load the page again.") from None
    return _describe(row)


@router.delete("/{guide}", status_code=204)
def forget_guide(guide: Guide, db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    for row in mine(db, user):
        if row.guide == guide:
            db.delete(row)
    db.commit()
    return Response(status_code=204)


def due(db: Session, user: models.User, today: date) -> list[models.GuideProgress]:
    """Reminders this person asked for, whose day has come."""
    return [row for row in mine(db, user) if row.remind_on and row.remind_on <= today <= row.remind_on + REMINDED_FOR]
