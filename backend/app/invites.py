"""Invite links: how an owner brings someone into their workspace.

  Owners (session cookie)  GET /invites, POST /invites, DELETE /invites/{id}
  Anyone with a link       POST /invites/check, POST /invites/accept

An invite is a random token, shown once to the owner who makes it. They share
the link however they like; nothing is emailed. Only the token's SHA-256 hash
is stored. A link works once, for INVITE_LIFETIME, and only while the owner
who made it is still an active owner, so demoting or removing someone also
stops the links they handed out.

The link carries the token after "#", which browsers never send to a server,
so it stays out of request logs. The app then sends it in a POST body.
"""

import hashlib
import secrets
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from . import email_codes, login_events, models, schemas
from .audit import Audit, request_audit
from .auth import (
    _check_password,
    _clean_email,
    _client_id,
    _start_session,
    add_account,
    get_audit,
    refuse_if_taken,
    require_owner,
)
from .database import get_db
from .security import LoginLimiter, hash_password
from .tenancy import unscoped, use_workspace

INVITE_LIFETIME = timedelta(days=7)

# Enough for a small team at once, without letting a pile of live links build up.
MAX_PENDING = 20

# Wrong, used or expired links: 10 per address and 50 in total per 15 minutes,
# so tokens can't be guessed. (A sign-in limiter; "email" is just a key.)
invite_limiter = LoginLimiter(max_per_email=50, max_per_client=10)
_INVITE_KEY = "invite"

_INVALID = "This invite link isn't valid. Links work once, for 7 days. Ask for a new one."

# For a sentence: "Joined as …".
AS_A = {"owner": "an owner", "member": "a member", "viewer": "a viewer"}

router = APIRouter(prefix="/invites", tags=["invites"])


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _pending():
    """Invites that can still be accepted, in the current workspace."""
    now = models.utc_now()
    return (
        select(models.Invite)
        .join(models.User, models.User.id == models.Invite.created_by_user_id)
        .where(
            models.Invite.used_at.is_(None),
            models.Invite.expires_at > now,
            models.User.role == "owner",
            models.User.is_active.is_(True),
        )
    )


def _read(db: Session, invite: models.Invite) -> dict:
    creator = db.get(models.User, invite.created_by_user_id) if invite.created_by_user_id else None
    return {
        "id": invite.id,
        "role": invite.role,
        "label": invite.label,
        "created_at": invite.created_at,
        "expires_at": invite.expires_at,
        "created_by": creator.name if creator else None,
    }


def _usable_invite(db: Session, request: Request, token: str) -> models.Invite:
    """The invite this token belongs to, now this session's workspace. Or 400."""
    client = _client_id(request)
    wait = invite_limiter.retry_after(_INVITE_KEY, client)
    if wait:
        raise HTTPException(429, "Too many invite attempts. Try again later.", headers={"Retry-After": str(wait)})

    with unscoped(db):  # the token is the only thing that says which workspace
        invite = db.scalar(select(models.Invite).where(models.Invite.token_hash == _hash(token)))
        creator = db.get(models.User, invite.created_by_user_id) if invite and invite.created_by_user_id else None

    usable = (
        invite is not None
        and invite.used_at is None
        and invite.expires_at > models.utc_now()
        and creator is not None
        and creator.role == "owner"
        and creator.is_active
        and creator.workspace_id == invite.workspace_id
    )
    if not usable:
        invite_limiter.record_failure(_INVITE_KEY, client)
        # One message for every reason, so it doesn't reveal which links exist.
        raise HTTPException(400, _INVALID)

    use_workspace(db, invite.workspace_id)
    return invite


# -----------------------------------------
# Owners
# -----------------------------------------

@router.get("", response_model=list[schemas.InviteRead])
def list_invites(db: Session = Depends(get_db), _owner: models.User = Depends(require_owner)):
    invites = db.scalars(_pending().order_by(models.Invite.created_at.desc(), models.Invite.id.desc()))
    return [_read(db, invite) for invite in invites]


@router.post("", response_model=schemas.InviteCreated, status_code=201)
def create_invite(
    payload: schemas.InviteCreate,
    db: Session = Depends(get_db),
    owner: models.User = Depends(require_owner),
    audit: Audit = Depends(get_audit),
):
    pending = db.scalar(select(func.count()).select_from(_pending().subquery())) or 0
    if pending >= MAX_PENDING:
        raise HTTPException(
            422, f"There are already {MAX_PENDING} open invites. Cancel some you no longer need first."
        )

    token = secrets.token_urlsafe(32)
    label = (payload.label or "").strip() or None
    invite = models.Invite(
        token_hash=_hash(token),
        role=payload.role,
        label=label,
        created_by_user_id=owner.id,
        expires_at=models.utc_now() + INVITE_LIFETIME,
    )
    db.add(invite)
    db.flush()
    audit.log(
        "user.invite",
        f"Created an invite link for {AS_A[payload.role]}"
        + (f' ("{label}")' if label else "")
        + ", valid for 7 days",
        entity_type="invite",
        entity_id=invite.id,
    )
    db.commit()
    return {**_read(db, invite), "token": token}


@router.delete("/{invite_id}", status_code=204)
def cancel_invite(
    invite_id: int,
    db: Session = Depends(get_db),
    _owner: models.User = Depends(require_owner),
    audit: Audit = Depends(get_audit),
):
    """The link stops working at once."""
    invite = db.get(models.Invite, invite_id)
    if invite is None or invite.used_at is not None:
        raise HTTPException(404, "Invite not found")

    audit.log(
        "user.invite_cancel",
        "Cancelled an invite link" + (f' ("{invite.label}")' if invite.label else ""),
        entity_type="invite",
        entity_id=invite.id,
    )
    db.delete(invite)
    db.commit()
    return Response(status_code=204)


# -----------------------------------------
# Anyone holding a link
# -----------------------------------------

@router.post("/check", response_model=schemas.InvitePreview)
def check_invite(payload: schemas.InviteToken, request: Request, db: Session = Depends(get_db)):
    """What the link is for, so the page can say "Join Acme Ltd". Changes nothing."""
    invite = _usable_invite(db, request, payload.token)
    settings = db.scalar(select(models.WorkspaceSettings))
    creator = db.get(models.User, invite.created_by_user_id)
    return {
        "workspace_name": settings.name if settings else None,
        "profile": settings.profile if settings else "business",
        "role": invite.role,
        "invited_by": creator.name if creator else None,
        "expires_at": invite.expires_at,
    }


@router.post("/accept", response_model=schemas.MeRead, status_code=201)
def accept_invite(
    payload: schemas.InviteAccept,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    audit: Audit = Depends(request_audit),
):
    """Create this person's account in the invite's workspace, and sign them in."""
    invite = _usable_invite(db, request, payload.token)

    email = _clean_email(payload.email)
    _check_password(payload.password, email)
    refuse_if_taken(db, email, f"invite:{invite.id}", _client_id(request))

    # Claim the invite in one statement, so two people opening the same link
    # at the same moment can't both get in.
    now = models.utc_now()
    claimed = db.execute(
        update(models.Invite)
        .where(models.Invite.id == invite.id, models.Invite.used_at.is_(None))
        .values(used_at=now)
        .execution_options(synchronize_session=False)
    ).rowcount
    if claimed != 1:
        db.rollback()
        raise HTTPException(400, _INVALID)

    user = models.User(
        email=email,
        name=payload.name.strip(),
        password_hash=hash_password(payload.password),
        role=invite.role,
    )
    add_account(db, user)  # if the email was just taken, the invite can still be used
    db.execute(
        update(models.Invite)
        .where(models.Invite.id == invite.id)
        .values(used_by_user_id=user.id)
        .execution_options(synchronize_session=False)
    )

    creator = db.get(models.User, invite.created_by_user_id)
    audit.actor = user
    audit.log(
        "user.invite_accept",
        f"Joined as {AS_A[invite.role]} with an invite link"
        + (f" from {creator.email}" if creator else ""),
        entity_type="user",
        entity_id=user.id,
    )
    login_events.record(db, request, "success", user)

    code = email_codes.start_confirming(db, user, _client_id(request))
    _start_session(db, request, response, user)  # commits the account, the claim and the audit entry together
    db.refresh(user)
    email_codes.send(code)
    return user
