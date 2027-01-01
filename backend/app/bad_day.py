""""I think I got hacked": the parts that need the server (docs/plans/bad-day-mode.md).

  POST /auth/sign-out-others   End this person's other sessions. This browser stays signed in.
  GET  /bad-day/noticed        What Security Hub already knows that may matter, about this person only.
  GET  /bad-day                Where this person was in the steps, or null.
  PUT  /bad-day                Save where they are.
  DELETE /bad-day              Forget it.
  GET  /bad-day/who-knows      Which owners would be told, and whether the person chooses.

Progress is private: every route here is about the signed-in person, and
owners can't see it anywhere, not even in the workspace's download. The most
they're told is in told_to(): who started, when, and whether it's finished. At
work that's always so. At home the person decides, because an owner could be
the one they're afraid of.

The steps themselves are in frontend/src/data/badDay.ts, and also work
without signing in.
"""

from datetime import timedelta

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import email_codes, models, schemas, sealing, workspace
from .audit import Audit
from .auth import _client_id, current_user, get_audit
from .database import get_db
from .security import SESSION_COOKIE, LoginLimiter, _token_id, delete_user_sessions, network_of
from .tenancy import unscoped

router = APIRouter(tags=["bad day"])

# It needs no password, so that it's fast. The most a thief could do with it is annoy.
sign_out_limiter = LoginLimiter(window_seconds=60 * 60, max_per_email=5, max_per_client=20)

# How long progress is kept after the last change.
KEPT = timedelta(days=30)
LOOK_BACK = timedelta(days=30)
MOST = 10

# Changes to how someone signs in, by them or by someone else for them.
SIGN_IN_CHANGES = (
    "auth.password_change", "auth.password_reset", "user.password_reset",
    "auth.email_changed", "user.email_changed",
    "auth.two_step_on", "auth.two_step_off", "auth.two_step_codes", "user.two_step_off",
)


@router.post("/auth/sign-out-others", response_model=schemas.SignedOutOthers)
def sign_out_others(
    request: Request,
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
    token: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    audit: Audit = Depends(get_audit),
):
    key, client = f"user:{user.id}", network_of(_client_id(request))
    if wait := sign_out_limiter.retry_after(key, client):
        raise HTTPException(429, "You’ve done this a few times already. Try again later.", headers={"Retry-After": str(wait)})
    sign_out_limiter.record_failure(key, client)

    ended = db.scalar(select(func.count()).select_from(models.UserSession).where(
        models.UserSession.user_id == user.id, models.UserSession.id != _token_id(token),
        models.UserSession.expires_at > models.utc_now(),
    ))
    delete_user_sessions(db, user.id, keep_token=token)
    audit.log("auth.sign_out_others", "Signed out everywhere else", entity_type="user", entity_id=user.id)
    db.commit()
    email_codes.tell_signed_out_others(user)
    return {"signed_out": ended}


@router.get("/bad-day/noticed", response_model=schemas.Noticed)
def noticed(db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    """Facts only, and only this person's own: owners don't get anyone else's here."""
    since = models.utc_now() - LOOK_BACK
    mine = (models.LoginEvent.user_id == user.id, models.LoginEvent.occurred_at >= since)

    def tries(*outcomes: str) -> int:
        return db.scalar(select(func.count()).select_from(models.LoginEvent).where(
            *mine, models.LoginEvent.outcome.in_(outcomes))) or 0

    changes = db.scalars(
        select(models.AuditEvent)
        .where(
            models.AuditEvent.entity_type == "user", models.AuditEvent.entity_id == str(user.id),
            models.AuditEvent.action.in_(SIGN_IN_CHANGES), models.AuditEvent.occurred_at >= since,
        )
        .order_by(models.AuditEvent.id.desc()).limit(MOST)
    ).all()

    return {
        "days": LOOK_BACK.days,
        "new_devices": db.scalars(
            select(models.LoginEvent).where(*mine, models.LoginEvent.new_device)
            .order_by(models.LoginEvent.id.desc()).limit(MOST)
        ).all(),
        "wrong_passwords": tries("wrong_password", "rate_limited"),
        "wrong_codes": tries("wrong_code", "code_locked"),
        "changes": [
            {"action": event.action, "occurred_at": event.occurred_at, "by_you": event.actor_user_id == user.id}
            for event in changes
        ],
        "devices": _computers(db, user) + _phones(db, user),
    }


def _computers(db: Session, user: models.User) -> list[dict]:
    """The ones this person paired, with their newest report."""
    found = []
    for device in db.scalars(select(models.Device).where(models.Device.paired_by_user_id == user.id).order_by(models.Device.name)):
        failed = db.scalar(
            select(models.DeviceReport.failed).where(models.DeviceReport.device_id == device.id)
            .order_by(models.DeviceReport.id.desc()).limit(1)
        )
        found.append({"name": device.name, "kind": "computer", "to_fix": failed, "checked_at": device.last_report_at})
    return found


def _phones(db: Session, user: models.User) -> list[dict]:
    found = []
    for phone in db.scalars(select(models.MobileDevice).where(models.MobileDevice.owner_user_id == user.id).order_by(models.MobileDevice.name)):
        check = db.scalar(
            select(models.MobileCheck).where(models.MobileCheck.mobile_device_id == phone.id)
            .order_by(models.MobileCheck.id.desc()).limit(1)
        )
        found.append({"name": phone.name, "kind": "phone", "to_fix": check.not_done if check else None,
                      "checked_at": check.checked_at if check else None})
    return found


# -----------------------------------------
# Saved progress
# -----------------------------------------

def _mine(db: Session, user: models.User) -> models.BadDay | None:
    """None too once it's too old, even if the hourly job hasn't deleted it yet."""
    return db.scalar(select(models.BadDay).where(
        models.BadDay.user_id == user.id, models.BadDay.changed_at > models.utc_now() - KEPT))


def _opened(row: models.BadDay) -> dict | None:
    try:
        return row.answers
    except sealing.Unreadable as error:
        sealing.log_unreadable(error)
        return None


def _read(row: models.BadDay) -> dict:
    answers = _opened(row)
    return {
        "started_at": row.started_at, "changed_at": row.changed_at, "finished_at": row.finished_at,
        "owner_told": row.owner_told,
        "answers": answers, "unreadable": answers is None,
    }


# -----------------------------------------
# What an owner is told
# -----------------------------------------

def who_knows(db: Session, user: models.User) -> dict:
    names = list(db.scalars(
        select(models.User.name)
        .where(models.User.role == "owner", models.User.is_active, models.User.id != user.id)
        .order_by(models.User.name)
    ))
    if not names:
        return {"names": [], "choice": "nobody"}
    return {"names": names, "choice": "ask" if workspace.current_profile(db) == "personal" else "always"}


def _tell(db: Session, user: models.User, wanted: bool | None) -> bool:
    choice = who_knows(db, user)["choice"]
    if choice == "ask" and wanted is None:
        raise HTTPException(422, "Choose first whether an owner may know that you started this.")
    return choice == "always" or (choice == "ask" and bool(wanted))


def told_to(db: Session, owner: models.User) -> list[tuple[models.BadDay, str]]:
    """The other people's this owner may know about, with their names. Never read .answers here."""
    if owner.role != "owner":
        return []
    return [(row, name) for row, name in db.execute(
        select(models.BadDay, models.User.name)
        .join(models.User, models.User.id == models.BadDay.user_id)
        .where(models.BadDay.owner_told, models.BadDay.user_id != owner.id,
               models.BadDay.changed_at > models.utc_now() - KEPT)
        .order_by(models.BadDay.id)
    )]


@router.get("/bad-day/who-knows", response_model=schemas.BadDayWhoKnows)
def read_who_knows(db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    return who_knows(db, user)


@router.get("/bad-day", response_model=schemas.BadDayRead | None)
def read_progress(db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    row = _mine(db, user)
    return _read(row) if row else None


@router.put("/bad-day", response_model=schemas.BadDayRead)
def save_progress(
    payload: schemas.BadDaySave,
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
):
    # Not in the audit log: at home, an owner could be the person someone is afraid of.
    now = models.utc_now()
    row = _mine(db, user)
    if row is None:
        told = _tell(db, user, payload.tell_owner)
        # One that's too old makes room for the new one.
        db.execute(delete(models.BadDay).where(models.BadDay.user_id == user.id))
        row = models.BadDay(user_id=user.id, started_at=now, owner_told=told)
        db.add(row)
        before = {}
    else:
        before = (_opened(row) or {}).get("marks", {})

    # The time is when it was first marked that way, by the server's clock.
    marks = {
        step: before[step] if before.get(step, {}).get("as") == how else {"as": how, "at": now.isoformat()}
        for step, how in payload.marks.items()
    }
    row.answers = {**payload.model_dump(exclude={"marks", "finished", "tell_owner"}), "marks": marks}
    row.changed_at = now
    row.finished_at = (row.finished_at or now) if payload.finished else None
    try:
        db.commit()
    except IntegrityError:
        db.rollback()  # saved from another tab at the same moment
        raise HTTPException(409, "This was just saved somewhere else. Try again.") from None
    db.refresh(row)
    return _read(row)


@router.delete("/bad-day", status_code=204)
def forget_progress(db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    db.execute(delete(models.BadDay).where(models.BadDay.user_id == user.id))
    db.commit()


def clean_up() -> int:
    """For the app server's hourly job."""
    from .database import SessionLocal

    with SessionLocal() as db, unscoped(db):
        removed = db.execute(
            delete(models.BadDay).where(models.BadDay.changed_at <= models.utc_now() - KEPT)
            .execution_options(synchronize_session=False)
        ).rowcount
        db.commit()
        return removed
