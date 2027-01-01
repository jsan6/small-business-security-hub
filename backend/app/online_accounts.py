"""The Accounts page: which online accounts matter, and how well each is protected.

  GET    /online-accounts        yours; an owner sees everyone's
  POST   /online-accounts        add one. Members add their own, an owner also for someone else
  PATCH  /online-accounts/{id}   change it, or note that it was looked at today
  DELETE /online-accounts/{id}   take it off the list. The account itself isn't touched

Security Hub never signs in to any of these, and there's no place for a
password, PIN, recovery code or security answer: only whether codes are saved.

Everything that says something about an account is encrypted, also which ones
have no two-step sign-in, because that would be a thief's shopping list. The
audit log says that an account was added, never which.
"""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import models, sealing
from .audit import Audit
from .auth import current_user, get_audit
from .database import get_db

MOST = 300

Kind = Literal[
    "email", "apple", "google", "microsoft", "bank", "carrier", "social", "shopping", "passwords", "work", "other"]
Importance = Literal["high", "normal", "low"]
# How the second step works. "on": it's on, but they don't know which kind.
TwoStep = Literal["app", "key", "text", "email", "on", "no", "unknown"]
YesNo = Literal["yes", "no", "unknown"]
_Line = r"^[^\x00-\x1f\x7f]*$"
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80, pattern=_Line)]
Email = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=254, pattern=_Line)]

router = APIRouter(prefix="/online-accounts", tags=["accounts"])


class _Fields(BaseModel):
    model_config = ConfigDict(extra="forbid")  # a "password" is refused, not quietly dropped

    @field_validator("sign_in", check_fields=False)
    @classmethod
    def an_address(cls, value: str | None) -> str | None:
        # Also keeps a password typed in the wrong box out.
        if value is not None and ("@" not in value or " " in value):
            raise ValueError("Type an email address, or leave it empty.")
        return value


class OnlineAccountAdd(_Fields):
    kind: Kind
    name: Name
    sign_in: Email | None = None  # the email address it uses
    # Whose: someone who signs in here. None: for an owner nobody in particular, for a member themselves.
    user_id: int | None = None
    importance: Importance = "normal"
    two_step: TwoStep = "unknown"
    recovery: YesNo = "unknown"
    codes_saved: YesNo = "unknown"
    number_lock: YesNo = "unknown"  # a phone company: is the number locked against being moved?


class OnlineAccountChange(_Fields):
    kind: Kind | None = None
    name: Name | None = None
    sign_in: Email | None = None
    user_id: int | None = None
    importance: Importance | None = None
    two_step: TwoStep | None = None
    recovery: YesNo | None = None
    codes_saved: YesNo | None = None
    number_lock: YesNo | None = None
    reviewed: Literal[True] | None = None  # "I looked at it today"


# What may be emptied; anything else has always a value.
MAY_BE_EMPTY = {"sign_in", "user_id"}
DETAILS = ("kind", "name", "sign_in", "importance", "two_step", "recovery", "codes_saved", "number_lock")
ADDED_LATER = {"number_lock": "unknown"}  # not in accounts saved before it was asked


def read(account: models.OnlineAccount) -> dict | None:
    """What's known about it, or None if it can't be opened (the data key is missing)."""
    try:
        return {**ADDED_LATER, **account.details}
    except sealing.Unreadable as error:
        sealing.log_unreadable(error)
        return None


def describe(account: models.OnlineAccount) -> dict:
    details = read(account)
    return {
        "id": account.id, "user_id": account.user_id, "reviewed_at": account.reviewed_at, "created_at": account.created_at,
        "unreadable": details is None, **{field: (details or {}).get(field) for field in DETAILS},
    }


def _visible(user: models.User):
    """Owners see the whole list; anyone else what's theirs."""
    query = select(models.OnlineAccount)
    return query if user.role == "owner" else query.where(models.OnlineAccount.user_id == user.id)


def _get(db: Session, user: models.User, account_id: int) -> models.OnlineAccount:
    account = db.scalar(_visible(user).where(models.OnlineAccount.id == account_id))
    if account is None:  # also someone else's: a member doesn't learn that it's there
        raise HTTPException(404, "That account isn't on the list any more.")
    return account


def _whose(db: Session, user: models.User, user_id: int | None) -> int | None:
    if user.role != "owner":
        if user_id not in (None, user.id):
            raise HTTPException(403, "You can only add your own accounts.")
        return user.id
    if user_id is not None and db.get(models.User, user_id) is None:
        raise HTTPException(422, "That person isn't here any more.")
    return user_id


@router.get("")
def read_accounts(db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    accounts = db.scalars(_visible(user).order_by(models.OnlineAccount.id))
    people = select(models.User.id, models.User.name).order_by(models.User.id)
    if user.role != "owner":
        people = people.where(models.User.id == user.id)
    return {
        "accounts": [describe(account) for account in accounts],
        "people": [{"id": number, "name": name} for number, name in db.execute(people)],
    }


@router.post("", status_code=201)
def add_account(
    payload: OnlineAccountAdd, db: Session = Depends(get_db),
    user: models.User = Depends(current_user), audit: Audit = Depends(get_audit),
):
    if (db.scalar(select(func.count()).select_from(models.OnlineAccount)) or 0) >= MOST:
        raise HTTPException(409, f"The list is full, at {MOST} accounts. Remove some you no longer use.")
    account = models.OnlineAccount(
        user_id=_whose(db, user, payload.user_id),
        details={field: getattr(payload, field) for field in DETAILS}, reviewed_at=models.utc_now(),
    )
    db.add(account)
    db.flush()
    audit.log("online_account.create", "Added an account to the Accounts page", entity_type="online_account", entity_id=account.id)
    db.commit()
    return describe(account)


@router.patch("/{account_id}")
def change_account(
    account_id: int, payload: OnlineAccountChange, db: Session = Depends(get_db),
    user: models.User = Depends(current_user), audit: Audit = Depends(get_audit),
):
    account = _get(db, user, account_id)
    sent = payload.model_dump(exclude_unset=True)
    if empty := [field for field, value in sent.items() if value is None and field not in MAY_BE_EMPTY]:
        raise HTTPException(422, f"These can't be empty: {', '.join(empty)}.")
    if "user_id" in sent:
        account.user_id = _whose(db, user, sent["user_id"])
    changed = {field: value for field, value in sent.items() if field in DETAILS}
    if changed:
        details = read(account)
        if details is None:
            raise HTTPException(409, "Its details can't be read here, so they can't be changed.")
        account.details = {**details, **changed}
    if changed or sent.get("reviewed"):  # answering is looking
        account.reviewed_at = models.utc_now()
    if changed or "user_id" in sent:
        audit.log("online_account.update", "Changed an account on the Accounts page", entity_type="online_account", entity_id=account.id)
    db.commit()
    return describe(account)


@router.delete("/{account_id}", status_code=204)
def remove_account(
    account_id: int, db: Session = Depends(get_db),
    user: models.User = Depends(current_user), audit: Audit = Depends(get_audit),
):
    account = _get(db, user, account_id)
    audit.log("online_account.delete", "Took an account off the Accounts page", entity_type="online_account", entity_id=account.id)
    db.delete(account)
    db.commit()
    return Response(status_code=204)
