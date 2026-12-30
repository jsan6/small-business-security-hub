"""Your own email address on the Account page: is it confirmed, and confirming it.

Only for the person who's signed in, and only their own. Not confirming blocks
nothing: people can sign up and use everything first.
"""

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from . import data_key, email_codes, email_sender, models
from .audit import Audit
from .auth import _client_id, current_user, get_audit
from .database import get_db
from .security import plain_email

router = APIRouter(prefix="/auth/email", tags=["auth"])


class WaitingCode(BaseModel):
    reference: str  # such as K7, also in the email
    expires_at: datetime
    tries_left: int
    not_sent: bool  # the mail server didn't take it


class EmailAddress(BaseModel):
    email: str
    confirmed: bool
    # "caught": kept on the computer that runs Security Hub, because email isn't set up.
    delivery: Literal["sent", "caught", "unavailable"]
    waiting: WaitingCode | None = None


class TypedCode(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, max_length=40)


def _delivery(user: models.User) -> str:
    if not plain_email(user.email):
        return "unavailable"
    if email_sender.catching():
        return "caught"
    return "sent" if email_sender.status()["available"] else "unavailable"


def _read(db: Session, user: models.User) -> EmailAddress:
    sure = email_codes.confirmed(user)
    row = None if sure else email_codes.waiting(db, user, email_codes.CONFIRM)
    return EmailAddress(
        email=user.email, confirmed=sure, delivery=_delivery(user),
        waiting=None if row is None else WaitingCode(
            reference=email_codes.reference(row), expires_at=row.expires_at, tries_left=row.tries_left,
            not_sent=email_codes.was_not_sent(row)),
    )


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
    client = _client_id(request)
    if wait := email_codes.retry_after(user, client):
        raise HTTPException(429, "Too many emails for now. Try again later.", headers={"Retry-After": str(wait)})
    email_codes.count(user, client)
    row = email_codes.start(db, user, email_codes.CONFIRM)
    db.commit()
    email_codes.send(row.id)
    return _read(db, user)


@router.post("/confirm", response_model=EmailAddress)
def confirm(payload: TypedCode, db: Session = Depends(get_db), user: models.User = Depends(current_user),
            audit: Audit = Depends(get_audit)):
    if email_codes.confirmed(user):
        return _read(db, user)
    try:
        email_codes.spend(db, email_codes.waiting(db, user, email_codes.CONFIRM), user.email, payload.code)
    except email_codes.Wrong as error:
        raise HTTPException(400, str(error)) from None
    except data_key.DataKeyError:
        raise HTTPException(503, "Codes can't be checked right now. Whoever runs this Security Hub can see why.") from None
    user.email_confirmed_at = models.utc_now()
    user.email_confirmed_locally = email_sender.catching()
    audit.log("auth.email_confirmed", "Confirmed their email address", entity_type="user", entity_id=user.id)
    db.commit()
    return _read(db, user)
