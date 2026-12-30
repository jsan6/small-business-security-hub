"""Your own email address on the Account page: is it confirmed, confirming it, and changing it.

Only for the person who's signed in, and only their own. Not confirming blocks
nothing: people can sign up and use everything first.

Changing it takes the password, a two-step code if that's on, and a code sent
to the new address. Nothing changes until that code is typed in. Then every
other session ends, and the old address is told. Asking never says whether the
new address already has an account: only whoever reads that mailbox is told.
"""

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import data_key, email_codes, email_sender, models, two_step
from .audit import Audit
from .auth import _clean_email, _client_id, check_current_password, current_user, get_audit
from .database import get_db
from .security import SESSION_COOKIE, delete_user_sessions, plain_email
from .tenancy import unscoped

router = APIRouter(prefix="/auth/email", tags=["auth"])


class WaitingCode(BaseModel):
    reference: str  # such as K7, also in the email
    expires_at: datetime
    tries_left: int
    not_sent: bool  # the mail server didn't take it


class WaitingChange(WaitingCode):
    new_email: str


class EmailAddress(BaseModel):
    email: str
    confirmed: bool
    # "caught": kept on the computer that runs Security Hub, because email isn't set up.
    delivery: Literal["sent", "caught", "unavailable"]
    waiting: WaitingCode | None = None
    changing: WaitingChange | None = None


class TypedCode(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, max_length=40)


class ChangeEmail(BaseModel):
    model_config = ConfigDict(extra="forbid")

    new_email: str = Field(min_length=1, max_length=254)
    current_password: str = Field(min_length=1, max_length=256)
    code: str | None = Field(default=None, max_length=40)  # two-step, if it's on


def _delivery(user: models.User) -> str:
    return email_sender.delivery() if plain_email(user.email) else "unavailable"


def _read(db: Session, user: models.User) -> EmailAddress:
    sure = email_codes.confirmed(user)
    row = None if sure else email_codes.waiting(db, user, email_codes.CONFIRM)
    change = email_codes.waiting(db, user, email_codes.CHANGE)
    return EmailAddress(
        email=user.email, confirmed=sure, delivery=_delivery(user),
        waiting=None if row is None else WaitingCode(**_about(row)),
        changing=None if change is None else WaitingChange(new_email=change.new_address, **_about(change)),
    )


def _about(row: models.EmailCode) -> dict:
    return {"reference": email_codes.reference(row), "expires_at": row.expires_at, "tries_left": row.tries_left,
            "not_sent": email_codes.was_not_sent(row)}


def _has_account(db: Session, email: str) -> bool:
    with unscoped(db):
        return db.scalar(select(models.User.id).where(models.User.email == email)) is not None


def _count(user: models.User, request: Request) -> None:
    client = _client_id(request)
    if wait := email_codes.retry_after(user, client):
        raise HTTPException(429, "Too many emails for now. Try again later.", headers={"Retry-After": str(wait)})
    email_codes.count(user, client)


def _spend(db: Session, row: models.EmailCode | None, address: str, typed: str) -> None:
    try:
        email_codes.spend(db, row, address, typed)
    except email_codes.Wrong as error:
        raise HTTPException(400, str(error)) from None
    except data_key.DataKeyError:
        raise HTTPException(503, "Codes can't be checked right now. Whoever runs this Security Hub can see why.") from None


@router.get("", response_model=EmailAddress)
def read(db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    return _read(db, user)


@router.post("/send-code", response_model=EmailAddress)
def send_code(request: Request, db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    """Email a new code to this person's own address. The one before it stops working."""
    if email_codes.confirmed(user):
        raise HTTPException(409, "Your email is already confirmed.")
    if _delivery(user) == "unavailable":
        raise HTTPException(409, "This Security Hub can't send email to your address.")
    _count(user, request)
    row = email_codes.start(db, user, email_codes.CONFIRM)
    db.commit()
    email_codes.send(row.id)
    return _read(db, user)


@router.post("/confirm", response_model=EmailAddress)
def confirm(payload: TypedCode, db: Session = Depends(get_db), user: models.User = Depends(current_user),
            audit: Audit = Depends(get_audit)):
    if email_codes.confirmed(user):
        return _read(db, user)
    _spend(db, email_codes.waiting(db, user, email_codes.CONFIRM), user.email, payload.code)
    user.email_confirmed_at = models.utc_now()
    user.email_confirmed_locally = email_sender.catching()
    audit.log("auth.email_confirmed", "Confirmed their email address", entity_type="user", entity_id=user.id)
    db.commit()
    return _read(db, user)


# -----------------------------------------
# Changing it
# -----------------------------------------

@router.post("/change", response_model=EmailAddress)
def ask_to_change(payload: ChangeEmail, request: Request, db: Session = Depends(get_db),
                  user: models.User = Depends(current_user), audit: Audit = Depends(get_audit)):
    """Email a code to the new address. Nothing changes yet, and nothing here looks for that address."""
    new = _clean_email(payload.new_email)
    if new == user.email:
        raise HTTPException(422, "That's already your email address.")
    if email_sender.delivery() == "unavailable":
        raise HTTPException(409, "This Security Hub can't send email, so it can't check a new address. "
                                 "Whoever runs it can change your address for you.")
    check_current_password(user, payload.current_password, request)
    two_step.confirm(db, user, payload.code)
    _count(user, request)
    row = email_codes.start(db, user, email_codes.CHANGE, new)
    audit.log("auth.email_change_asked", "Asked to change their email address", entity_type="user", entity_id=user.id)
    db.commit()
    email_codes.send(row.id)
    return _read(db, user)


@router.delete("/change", response_model=EmailAddress)
def stop_changing(db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    email_codes.stop(db, user, email_codes.CHANGE)
    db.commit()
    return _read(db, user)


@router.post("/change/confirm", response_model=EmailAddress)
def finish_changing(payload: TypedCode, db: Session = Depends(get_db), user: models.User = Depends(current_user),
                    token: str | None = Cookie(default=None, alias=SESSION_COOKIE), audit: Audit = Depends(get_audit)):
    row = email_codes.waiting(db, user, email_codes.CHANGE)
    new, old = row.new_address if row else "", user.email
    _spend(db, row, new, payload.code)

    # They can read that mailbox, so they may be told. Only if it got an account in the last 15 minutes.
    taken = HTTPException(409, "That address has a Security Hub account of its own now, so it can't be used for this one.")
    if _has_account(db, new):
        db.commit()  # the code is used up
        raise taken
    user.email = new
    user.email_confirmed_at = models.utc_now()
    user.email_confirmed_locally = email_sender.catching()
    delete_user_sessions(db, user.id, keep_token=token)
    email_codes.forget(db, user.id, everything=True)
    audit.log("auth.email_changed", f"Changed their email address from {old} to {new}, which signed them out everywhere else",
              entity_type="user", entity_id=user.id)
    try:
        db.commit()
    except IntegrityError:  # at the same moment
        db.rollback()
        raise taken from None
    email_codes.tell_address_changed(old)
    return _read(db, user)
