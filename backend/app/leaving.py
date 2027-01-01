"""Someone is leaving the business: what to take back, one list per person.

  GET    /leaving        the lists, and who one can be started for
  POST   /leaving        {user_id}, or {name} for someone who doesn't sign in here
  PATCH  /leaving/{id}   {step, state: "done" | "not_needed" | "open"}, or {finished: bool}
  DELETE /leaving/{id}   remove the list

For owners, and only in a business workspace. Security Hub changes nothing outside itself: a
step is done when an owner says so. The one thing it knows by itself is whether their own
sign-in here is off, and a list can't be finished before that.

Who is leaving is encrypted, and the audit log only says "leaving checklist 3". Only owners read
the log, but it's kept for good, can't be edited, and is exported to files that others may see.
"""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import models, score, sealing
from .audit import Audit
from .auth import get_audit, require_owner
from .database import get_db

# The words are in the frontend (frontend/src/data/leaving.ts); tests/leaving.test.ts compares the keys.
STEPS = ("email", "files", "passwords", "codes", "accounts", "money", "public", "remote", "things", "doors", "tell")
# What the audit log calls them.
TITLES = {
    "email": "Work email", "files": "Shared files", "passwords": "Passwords they knew", "codes": "Sign-in codes",
    "accounts": "Work accounts", "money": "Bank and payments", "public": "Website and social media",
    "remote": "Remote access", "things": "Computers and phones", "doors": "Keys and alarm codes", "tell": "Tell the others",
}
MOST = 200

Step = Literal["email", "files", "passwords", "codes", "accounts", "money", "public", "remote", "things", "doors", "tell"]


def _business_only(db: Session = Depends(get_db), user: models.User = Depends(require_owner)) -> models.User:
    if score.current_profile(db) != "business":
        raise HTTPException(404, "This is for businesses.")
    return user


router = APIRouter(prefix="/leaving", tags=["leaving checklist"])


class LeavingStart(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_id: int | None = None
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)] | None = None

    @model_validator(mode="after")
    def one_of_them(self):
        if (self.user_id is None) == (self.name is None):
            raise ValueError("Choose a person, or type a name.")
        return self


class LeavingChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    step: Step | None = None
    state: Literal["done", "not_needed", "open"] | None = None
    finished: bool | None = Field(default=None)

    @model_validator(mode="after")
    def one_change(self):
        if (self.step is None) != (self.state is None) or (self.step is None) == (self.finished is None):
            raise ValueError("Send a step and its state, or finished.")
        return self


def _read(row: models.Leaving) -> dict | None:
    try:
        return row.details
    except sealing.Unreadable as error:
        sealing.log_unreadable(error)
        return None


def _theirs(db: Session, user: models.User | None) -> dict:
    """What Security Hub knows this person has."""
    if user is None:
        return {"accounts": [], "phones": []}
    accounts = []
    for row in db.scalars(select(models.OnlineAccount).where(models.OnlineAccount.user_id == user.id).order_by(models.OnlineAccount.id)):
        try:
            accounts.append(row.details["name"])
        except sealing.Unreadable as error:
            sealing.log_unreadable(error)
    phones = db.scalars(select(models.MobileDevice.name).where(models.MobileDevice.owner_user_id == user.id).order_by(models.MobileDevice.id))
    return {"accounts": accounts, "phones": list(phones)}


def _user(db: Session, row: models.Leaving) -> models.User | None:
    return db.scalar(select(models.User).where(models.User.id == row.user_id)) if row.user_id else None


def _describe(db: Session, row: models.Leaving) -> dict:
    details, user = _read(row), _user(db, row)
    return {
        "id": row.id, "started_at": row.started_at, "finished_at": row.finished_at, "unreadable": details is None,
        "name": user.name if user else (details or {}).get("name"), "steps": (details or {}).get("steps", {}),
        "user_id": user.id if user else None,
        # Null: they never had a sign-in here, as far as this list knows.
        "can_sign_in": bool(user and user.is_active) if (user or (details or {}).get("had_sign_in")) else None,
        **_theirs(db, user),
    }


def _get(db: Session, number: int) -> models.Leaving:
    row = db.scalar(select(models.Leaving).where(models.Leaving.id == number).with_for_update())
    if row is None:
        raise HTTPException(404, "Leaving checklist not found")
    return row


@router.get("")
def read_leaving(db: Session = Depends(get_db), owner: models.User = Depends(_business_only)):
    rows = db.scalars(select(models.Leaving).order_by(models.Leaving.finished_at.is_not(None), models.Leaving.id.desc())).all()
    busy = {row.user_id for row in rows if row.finished_at is None}
    people = db.scalars(select(models.User).where(models.User.id != owner.id).order_by(models.User.name, models.User.id))
    return {
        "items": [_describe(db, row) for row in rows],
        "people": [{"id": one.id, "name": one.name} for one in people if one.id not in busy],
    }


@router.post("", status_code=201)
def start(payload: LeavingStart, db: Session = Depends(get_db), owner: models.User = Depends(_business_only), audit: Audit = Depends(get_audit)):
    if (db.scalar(select(func.count()).select_from(models.Leaving)) or 0) >= MOST:
        raise HTTPException(422, f"That's {MOST} lists. Remove an old one first.")
    name = payload.name
    if payload.user_id is not None:
        # Held, so that two owners can't start two lists for the same person at once.
        user = db.scalar(select(models.User).where(models.User.id == payload.user_id).with_for_update())
        if user is None:
            raise HTTPException(404, "User not found")
        if user.id == owner.id:
            raise HTTPException(422, "Another owner has to do this one for you.")
        if db.scalar(select(models.Leaving.id).where(models.Leaving.user_id == user.id, models.Leaving.finished_at.is_(None))):
            raise HTTPException(409, "There's already a list for this person.")
        name = user.name
    row = models.Leaving(user_id=payload.user_id, details={"name": name, "had_sign_in": payload.user_id is not None, "steps": {}})
    db.add(row)
    db.flush()
    audit.log("leaving.start", f"Started leaving checklist {row.id}", entity_type="leaving", entity_id=row.id)
    db.commit()
    return _describe(db, row)


@router.patch("/{number}")
def change(number: int, payload: LeavingChange, db: Session = Depends(get_db), _: models.User = Depends(_business_only),
           audit: Audit = Depends(get_audit)):
    row = _get(db, number)
    details = _read(row)
    if details is None:
        raise HTTPException(409, "This list can't be read, because its data key isn't here.")
    if payload.step is not None:
        if row.finished_at is not None:
            raise HTTPException(409, "This list is finished. Open it again first.")
        steps = {key: about for key, about in details["steps"].items() if key != payload.step}
        if payload.state != "open":
            steps[payload.step] = {"state": payload.state, "on": models.utc_now().date().isoformat()}
        if steps != details["steps"]:
            row.details = {**details, "steps": steps}
            said = {"done": "done", "not_needed": "not needed", "open": "open again"}[payload.state]
            audit.log("leaving.step", f"Leaving checklist {row.id}, {said}: {TITLES[payload.step]}", entity_type="leaving", entity_id=row.id)
    elif payload.finished != (row.finished_at is not None):
        if payload.finished:
            user = _user(db, row)
            if user is not None and user.is_active:
                raise HTTPException(409, "Turn off their sign-in here first.")
            if left := [TITLES[step] for step in STEPS if step not in details["steps"]]:
                raise HTTPException(409, f"Still open: {', '.join(left)}.")
        elif row.user_id and db.scalar(select(models.Leaving.id).where(
                models.Leaving.user_id == row.user_id, models.Leaving.id != row.id, models.Leaving.finished_at.is_(None))):
            raise HTTPException(409, "There's already an open list for this person.")
        row.finished_at = models.utc_now() if payload.finished else None
        audit.log("leaving.finish" if payload.finished else "leaving.reopen",
                  f"{'Finished' if payload.finished else 'Opened again:'} leaving checklist {row.id}", entity_type="leaving", entity_id=row.id)
    db.commit()
    return _describe(db, row)


@router.delete("/{number}", status_code=204)
def remove(number: int, db: Session = Depends(get_db), _: models.User = Depends(_business_only), audit: Audit = Depends(get_audit)):
    row = _get(db, number)
    audit.log("leaving.delete", f"Removed leaving checklist {row.id}", entity_type="leaving", entity_id=row.id)
    db.delete(row)
    db.commit()
    return Response(status_code=204)
