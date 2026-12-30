""""Forgot your password?": an emailed code, and then a new password.

It changes the password and nothing else. It never signs anyone in, and never
touches two-step sign-in: whoever has that on still needs a code from their app
to sign in afterwards. So getting into someone's email isn't enough.

It also never tells anyone whether an account exists. The page doesn't look:
every email gets the same answer, and the same row with 5 tries. Only the
background job looks for the account (outbox.py), so how long the page takes
says nothing either. Nothing is sent unless the account is active and its
address was confirmed (email_codes.py).

A code only works in the browser that asked for it, which holds a random value
in a cookie. So someone who's tricked into reading a code out loud has given
away nothing, unless the other person asked for it.

  POST   /auth/reset           {email}         ask for a code
  GET    /auth/reset                           where this browser is up to
  POST   /auth/reset/code      {code}          the right one lets this browser choose a password, for 15 minutes
  POST   /auth/reset/password  {new_password}  choose it
"""

import hashlib
import secrets
from datetime import datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from . import data_key, email_codes, email_sender, known_browsers, models, outbox, two_step
from .audit import Audit, request_audit, request_details
from .auth import _check_password, _clean_email
from .database import get_db
from .email_codes import RESET
from .security import (COOKIE_SECURE, LoginLimiter, delete_user_sessions, hash_password, login_limiter, network_of,
                       plain_email)
from .tenancy import unscoped, use_workspace

router = APIRouter(prefix="/auth/reset", tags=["auth"])

COOKIE = "sh_reset"
COOKIE_SECONDS = 30 * 60  # 15 minutes for the code, and 15 to choose a password
CHOOSING = timedelta(minutes=15)

# For everyone at one network address together, whatever email they type.
_EVERYONE = "everyone"
_NO_LIMIT = 10 ** 9
asking_limiter = LoginLimiter(window_seconds=60 * 60, max_per_email=_NO_LIMIT, max_per_client=10)
typing_limiter = LoginLimiter(window_seconds=60 * 60, max_per_email=_NO_LIMIT, max_per_client=30)

# Emails for one account from browsers it has signed in on before, on top of the usual
# 4 an hour and 8 a day. So a stranger who uses those up can't shut the person out.
known_hourly_limiter = LoginLimiter(window_seconds=60 * 60, max_per_email=3, max_per_client=_NO_LIMIT)
known_daily_limiter = LoginLimiter(window_seconds=24 * 60 * 60, max_per_email=6, max_per_client=_NO_LIMIT)

CANT_SEND = "This Security Hub can't send email, so it can't send you a code."
OTHER_BROWSER = "Finish in the browser where you asked for the code, or ask for a new one here."
HINT = " If you asked in another browser, finish there."
START_AGAIN = "That took too long. Ask for a new code."


class Ask(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=1, max_length=254)


class ResetCode(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, max_length=40)


class NewPassword(BaseModel):
    model_config = ConfigDict(extra="forbid")

    new_password: str = Field(min_length=1, max_length=256)


class Progress(BaseModel):
    """Where this browser is up to. Nothing here depends on whether the account exists."""
    step: Literal["email", "code", "password"]
    reference: str | None = None
    expires_at: datetime | None = None


# -----------------------------------------
# Which browser
# -----------------------------------------

def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _cookie(response: Response, token: str) -> None:
    response.set_cookie(COOKIE, token, max_age=COOKIE_SECONDS, httponly=True, secure=COOKIE_SECURE, samesite="lax", path="/")


def _forget_cookie(response: Response) -> None:
    response.delete_cookie(COOKIE, path="/", httponly=True, secure=COOKIE_SECURE, samesite="lax")


def _row(db: Session, token: str | None) -> models.EmailCode | None:
    """This browser's request, unless it has run out."""
    if not token:
        return None
    return db.scalar(select(models.EmailCode).where(
        models.EmailCode.browser_hash == _digest(token), models.EmailCode.purpose == RESET,
        models.EmailCode.expires_at > models.utc_now()))


def _progress(row: models.EmailCode | None) -> Progress:
    if row is None:
        return Progress(step="email")
    return Progress(step="password" if row.used_at else "code", reference=email_codes.reference(row), expires_at=row.expires_at)


def _client(request: Request) -> str:
    return network_of(request.client.host if request.client else "unknown")


def _refuse_if_too_many(limiter: LoginLimiter, client: str) -> None:
    if wait := limiter.retry_after(_EVERYONE, client):
        raise HTTPException(429, "Too many tries from here. Try again later.", headers={"Retry-After": str(wait)})
    limiter.record_failure(_EVERYONE, client)


# -----------------------------------------
# Asking for a code
# -----------------------------------------

@router.get("", response_model=Progress)
def read(db: Session = Depends(get_db), token: str | None = Cookie(default=None, alias=COOKIE)):
    return _progress(_row(db, token))


@router.post("", response_model=Progress)
def ask(
    payload: Ask, request: Request, response: Response, db: Session = Depends(get_db),
    token: str | None = Cookie(default=None, alias=COOKIE),
):
    """The same answer for every email. Nothing here may look for the account."""
    if email_sender.delivery() == "unavailable":
        raise HTTPException(409, CANT_SEND)
    email = _clean_email(payload.email)
    _refuse_if_too_many(asking_limiter, _client(request))

    now = models.utc_now()
    if token:  # this browser's earlier code stops working
        db.execute(update(models.EmailCode).where(models.EmailCode.browser_hash == _digest(token))
                   .values(expires_at=now).execution_options(synchronize_session=False))
    token = secrets.token_urlsafe(32)
    row = models.EmailCode(purpose=RESET, browser_hash=_digest(token), created_at=now,
                           expires_at=now + email_codes.LIFETIME, tries_left=email_codes.TRIES)
    db.add(row)
    db.commit()
    number, browser, known, details = row.id, row.browser_hash, known_browsers.accounts(request), request_details(request)
    if not outbox.outbox.put(lambda: _make(number, browser, email, known, details), outbox.CODE):
        raise HTTPException(503, "Too many emails are waiting to be sent. Try again in a few minutes.")
    _cookie(response, token)
    return _progress(row)


def _may_send(user: models.User, known: list[int]) -> bool:
    """Counts it, if so."""
    key = f"user:{user.id}"
    pairs = [(email_codes.hourly_limiter, email_codes.daily_limiter)]
    if user.id in known:
        pairs.append((known_hourly_limiter, known_daily_limiter))
    for pair in pairs:
        if not any(limiter.email_retry_after(key) for limiter in pair):
            for limiter in pair:
                limiter.record_failure(key, "background")
            return True
    return False


def _make(number: int, browser: str, email: str, known: list[int], details: tuple):
    """In the background: the email, if there's an account that may have one. Otherwise nothing, and nobody's told."""
    from .database import SessionLocal

    with SessionLocal() as db:
        with unscoped(db):
            row = db.scalar(select(models.EmailCode).where(
                models.EmailCode.id == number, models.EmailCode.browser_hash == browser, *email_codes._usable()))
            user = db.scalar(select(models.User).where(models.User.email == email))
        if (row is None or user is None or not user.is_active or not plain_email(user.email)
                or not email_codes.confirmed(user) or not _may_send(user, known)):
            return None
        use_workspace(db, user.workspace_id)
        row.user_id = user.id
        code = email_codes.new_code()
        message = email_codes._message(user.email, "Your Security Hub password code", _text(row, code))
        row.code_hash = email_codes._hash(row, user.email, code)
        Audit(db, None, *details).log(
            "auth.reset_requested", "Someone asked to reset this account's password, and a code was emailed",
            entity_type="user", entity_id=user.id, actor_email=user.email)
        db.commit()
    return message


def _text(row: models.EmailCode, code: str) -> str:
    return (f"{email_codes._code_lines(row, code, ', only in the browser where you asked for it')}\n"
            "Didn't ask for this? Ignore this email. Your password hasn't changed.\n\n"
            f"{email_codes.DONT_SHARE}")


# -----------------------------------------
# The code, then the new password
# -----------------------------------------

def _account(db: Session, row: models.EmailCode) -> models.User | None:
    """Whose request it is, if they could still sign in. It looks even when it's nobody's, to take as long."""
    with unscoped(db):
        user = db.scalar(select(models.User).where(models.User.id == (row.user_id or 0)))
    return user if user is not None and user.is_active and email_codes.confirmed(user) else None


@router.post("/code", response_model=Progress)
def type_code(payload: ResetCode, request: Request, db: Session = Depends(get_db),
              token: str | None = Cookie(default=None, alias=COOKIE)):
    _refuse_if_too_many(typing_limiter, _client(request))
    if not token:
        raise HTTPException(400, OTHER_BROWSER)  # right or wrong, so it gives nothing away
    row = _row(db, token)
    if row is not None and row.used_at is not None:
        return _progress(row)  # already past this step
    user = _account(db, row) if row is not None else None
    try:
        email_codes.spend(db, row, user.email if user else "", payload.code, keep=CHOOSING, hint=HINT)
    except email_codes.Wrong as error:
        raise HTTPException(400, str(error)) from None
    except data_key.DataKeyError:
        raise HTTPException(503, "Codes can't be checked right now. Whoever runs this Security Hub can see why.") from None
    db.commit()
    return _progress(_row(db, token))


@router.post("/password", status_code=204)
def choose_password(payload: NewPassword, response: Response, db: Session = Depends(get_db),
                    token: str | None = Cookie(default=None, alias=COOKIE), audit: Audit = Depends(request_audit)):
    """Only after the right code, in the same browser. A refused password doesn't use it up."""
    row = _row(db, token)
    user = _account(db, row) if row is not None and row.used_at is not None else None
    if user is None:
        raise HTTPException(400, START_AGAIN)
    use_workspace(db, user.workspace_id)
    _check_password(payload.new_password, user.email)

    # Only one request gets past here, however many arrive together.
    taken = db.execute(update(models.EmailCode)
                       .where(models.EmailCode.id == row.id, models.EmailCode.expires_at > models.utc_now())
                       .values(expires_at=models.utc_now()).execution_options(synchronize_session=False)).rowcount
    if taken != 1:
        db.rollback()
        raise HTTPException(400, START_AGAIN)

    user.password_hash = hash_password(payload.new_password)
    user.must_change_password = False
    delete_user_sessions(db, user.id)
    email_codes.forget(db, user.id)
    audit.log("auth.password_reset", "Reset their password with an emailed code, which signed them out everywhere",
              entity_type="user", entity_id=user.id, actor_email=user.email)
    db.commit()
    two_step.end_tickets(user.id)  # sign-ins halfway through with the old password
    login_limiter.record_success(user.email)
    email_codes.tell_password_changed(user)
    _forget_cookie(response)


def reset() -> None:
    """For tests."""
    for limiter in (asking_limiter, typing_limiter, known_hourly_limiter, known_daily_limiter):
        limiter.reset()
