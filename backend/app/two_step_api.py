"""Turning two-step sign-in on and off, and recovery codes (see two_step.py).

    GET  /auth/two-step                       on or off, and recovery codes left
    POST /auth/two-step/start                 password -> QR code and key (shown once)
    POST /auth/two-step/enable                a working code -> on, and recovery codes (shown once)
    POST /auth/two-step/disable               password and code -> off
    POST /auth/two-step/recovery-codes        password and code -> new recovery codes (shown once)
    POST /users/{id}/two-step/disable         an owner turns it off for a member of their workspace

The QR code, key and recovery codes are sent with Cache-Control: no-store
and are never logged or shown again.
"""

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy import update
from sqlalchemy.orm import Session

from . import models, schemas, two_step
from .audit import Audit
from .auth import _get_user, current_user, get_audit, require_owner
from .database import get_db
from .security import SESSION_COOKIE, LoginLimiter, delete_user_sessions, verify_password

router = APIRouter(tags=["two-step"])

# Wrong passwords when confirming here: 5 per person, 20 per address, per 15 minutes.
password_limiter = LoginLimiter(max_per_email=5, max_per_client=20)


def _confirm_password(user: models.User, password: str, request: Request) -> None:
    key = f"user:{user.id}"
    client = request.client.host if request.client else "unknown"
    with password_limiter.trying(key, client) as attempt:
        if attempt.wait:
            raise HTTPException(429, "Too many wrong passwords. Try again later.", headers={"Retry-After": str(attempt.wait)})
        if not verify_password(user.password_hash, password):
            attempt.wrong()
            raise HTTPException(400, "That password isn't right.")


def _private(model) -> JSONResponse:
    """A response that must not be kept by the browser or anything in between."""
    return JSONResponse(model.model_dump(mode="json"), headers=two_step.NO_STORE)


@router.get("/auth/two-step", response_model=schemas.TwoStepStatus)
def status(db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    return {
        "enabled": two_step.enabled(user),
        "enabled_at": user.two_step_enabled_at,
        "recovery_codes_left": two_step.recovery_codes_left(db, user) if two_step.enabled(user) else 0,
        "setup_pending": two_step.setup_pending(user),
    }


@router.post("/auth/two-step/start", response_model=schemas.TwoStepSetup)
def start(
    payload: schemas.TwoStepPassword,
    request: Request,
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
):
    """The key to add to the app; switched on only once a code from it works.

    Within 15 minutes of starting, it's the same key again (leaving Safari for
    the app can reload the page); after that, a new one. Always needs the password.
    """
    if two_step.enabled(user):
        raise HTTPException(409, "Two-step sign-in is already on.")
    _confirm_password(user, payload.password, request)

    secret = two_step.start_setup(user)
    db.commit()

    link = two_step.setup_uri(secret, user.email)
    return _private(schemas.TwoStepSetup(qr_image=two_step.qr_image(link), key=two_step.grouped(secret), setup_link=link))


@router.post("/auth/two-step/enable", response_model=schemas.RecoveryCodes)
def enable(
    payload: schemas.TwoStepCode,
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
    audit: Audit = Depends(get_audit),
    token: str | None = Cookie(default=None, alias=SESSION_COOKIE),
):
    """Switched on only once a code works, so a typo can't lock anyone out."""
    if two_step.enabled(user):
        raise HTTPException(409, "Two-step sign-in is already on.")
    secret = two_step.readable_secret(user)
    if not secret:
        raise HTTPException(409, "Start again: choose Turn on and enter your password.")

    with two_step.wrong_code_limiter.trying(f"user:{user.id}") as attempt:
        if attempt.wait:
            raise HTTPException(429, two_step.TOO_MANY)
        step = two_step.matching_step(secret, payload.code, None)
        if step is None:
            attempt.wrong()
            raise HTTPException(400, two_step.WRONG_CODE)

    # In one statement, so of two requests at the same moment only one gets
    # recovery codes (the other's would already have been replaced).
    turned_on = db.execute(
        update(models.User)
        .where(models.User.id == user.id, models.User.two_step_enabled_at.is_(None))
        .values(two_step_enabled_at=models.utc_now(), two_step_last_step=step, two_step_started_at=None)
        .execution_options(synchronize_session=False)
    ).rowcount
    if turned_on != 1:
        db.rollback()
        raise HTTPException(409, "Two-step sign-in is already on.")
    db.refresh(user)
    codes = two_step.new_recovery_codes(db, user)
    # Other devices signed in before it was on: sign them out.
    delete_user_sessions(db, user.id, keep_token=token)
    audit.log("auth.two_step_on", "Turned on two-step sign-in", entity_type="user", entity_id=user.id)
    db.commit()
    return _private(schemas.RecoveryCodes(codes=codes))


@router.post("/auth/two-step/disable", response_model=schemas.TwoStepStatus)
def disable(
    payload: schemas.TwoStepConfirm,
    request: Request,
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
    audit: Audit = Depends(get_audit),
):
    if not two_step.enabled(user):
        raise HTTPException(409, "Two-step sign-in is already off.")
    _confirm_password(user, payload.password, request)
    two_step.confirm(db, user, payload.code)

    two_step.turn_off(db, user)
    audit.log("auth.two_step_off", "Turned off two-step sign-in", entity_type="user", entity_id=user.id)
    db.commit()
    return {"enabled": False, "enabled_at": None, "recovery_codes_left": 0, "setup_pending": False}


@router.post("/auth/two-step/recovery-codes", response_model=schemas.RecoveryCodes)
def new_codes(
    payload: schemas.TwoStepConfirm,
    request: Request,
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
    audit: Audit = Depends(get_audit),
):
    """New codes; the old ones stop working."""
    if not two_step.enabled(user):
        raise HTTPException(409, "Turn on two-step sign-in first.")
    _confirm_password(user, payload.password, request)
    two_step.confirm(db, user, payload.code)

    codes = two_step.new_recovery_codes(db, user)
    audit.log("auth.two_step_codes", "Made new recovery codes (the old ones stopped working)",
              entity_type="user", entity_id=user.id)
    db.commit()
    return _private(schemas.RecoveryCodes(codes=codes))


@router.post("/users/{user_id}/two-step/disable", response_model=schemas.UserRead)
def disable_for_member(
    user_id: int,
    payload: schemas.OwnerCode,
    db: Session = Depends(get_db),
    owner: models.User = Depends(require_owner),
    audit: Audit = Depends(get_audit),
):
    """For someone who lost their phone and their recovery codes.

    Only within the owner's own workspace (_get_user can't see others), and
    with the owner's own code. An owner without two-step can't: otherwise
    getting into that owner's email would lead to other people's accounts. For
    the same reason it must have been on for a few days (two_step.OWNER_WAITS).
    """
    member = _get_user(db, user_id)
    if member.id == owner.id:
        raise HTTPException(422, "Turn off your own two-step sign-in on your Account page.")
    if not two_step.enabled(owner):
        raise HTTPException(403, "Turn on two-step sign-in for yourself first, on your Account page. "
                                 "After 3 days you can turn it off for someone else, with your own code.")
    if until := two_step.owner_waits_until(owner):
        raise HTTPException(403, "You turned on two-step sign-in less than 3 days ago. To protect everyone here, you can only "
                                 f"turn it off for someone else from {until:%B} {until.day}, {until:%H:%M} UTC. Until then they "
                                 "can sign in with one of their recovery codes.")
    two_step.confirm(db, owner, payload.code)
    if not two_step.enabled(member):
        raise HTTPException(409, "Two-step sign-in is already off for this person.")

    two_step.turn_off(db, member)
    delete_user_sessions(db, member.id)
    audit.log(
        "user.two_step_off",
        f'Turned off two-step sign-in for "{member.email}" and ended their sessions',
        entity_type="user", entity_id=member.id,
    )
    db.commit()
    db.refresh(member)
    return member
