"""Deleting a workspace, leaving one, and downloading your data first.

  Owners     GET  /workspace/deletion   what deleting would remove, and the name to type
             POST /workspace/export     {password}: everything in the workspace, as JSON
             POST /workspace/delete     {confirm_name, password}
  Members    POST /account/leave        {password}: deletes only their own account
  Everyone   POST /account/export       {password}: their own account's data, as JSON

An account belongs to exactly one workspace, so deleting a workspace deletes
every account in it, and leaving a workspace deletes your account.

Deleting removes every row of every workspace table for that workspace
(tenancy.SCOPED_MODELS, so a table added later is included automatically),
plus the rows outside workspaces that belong to its accounts: their sessions,
feedback, and the sign-up links they created. All in one transaction. The
only trace left is a DeletedWorkspace row: when, how, and the old number.

Confirming and downloading ask for the password, and the two-step code when it's on:
someone at a computer that was left signed in mustn't be able to take everything along.

The server's admin can't delete anyone else's workspace here: every route
acts on the signed-in person's own workspace. Whoever runs the server can
use python -m app.manage delete-workspace.
"""

import json
from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.orm import Session

from . import models, sealing, tenancy, two_step, workspace
from .audit import Audit
from .auth import current_user, get_audit, remove_account
from .database import get_db
from .security import LoginLimiter, cookie_settings, verify_password

# The names the app shows when a workspace hasn't been given one
# (frontend/src/workspace.ts, wording.defaultName).
DEFAULT_NAMES = {"personal": "Personal", "business": "My Organization"}

# Never included in a download: they'd let someone sign in or pose as a device.
SECRET_COLUMNS = {"password_hash", "token_hash", "code_hash", "unsubscribe_hashes", "two_step_secret", "browser_hash"}

EXPORT_FORMAT = "security-hub-export/1"

# 5 wrong passwords per person and 20 per address, per 15 minutes.
confirm_limiter = LoginLimiter(max_per_email=5, max_per_client=20)

# What the owner is shown before deleting: (key, label, model).
COUNTED = (
    ("assets", "Assets", models.Asset),
    ("computers", "Computers with the checker", models.Device),
    ("phones", "Phones and tablets", models.MobileDevice),
    ("domains", "Domains", models.Domain),
    ("online_accounts", "Accounts on the Accounts page", models.OnlineAccount),
    ("network_devices", "Devices on the Network page", models.NetworkDevice),
    ("assessments", "Checklist answers", models.ControlAssessment),
    ("risks", "Risks", models.Risk),
    ("tasks", "Remediation tasks", models.RemediationAction),
    ("audit_events", "Audit log entries", models.AuditEvent),
    ("sign_ins", "Sign-in records", models.LoginEvent),
)


def confirm_name(db: Session) -> str:
    """The name to type to confirm: the workspace's name, or the default the app shows."""
    settings = workspace.current(db)
    return settings.name or DEFAULT_NAMES.get(settings.profile, DEFAULT_NAMES["business"])


# -----------------------------------------
# Deleting
# -----------------------------------------

def delete_workspace(db: Session, workspace_id: int, method: str) -> None:
    """Remove the workspace and everything that belongs to it. The caller commits."""
    with tenancy.unscoped(db):
        user_ids = list(db.scalars(select(models.User.id).where(models.User.workspace_id == workspace_id)))

        # Outside any workspace, but belonging to its accounts.
        db.execute(delete(models.UserSession).where(models.UserSession.user_id.in_(user_ids)))
        db.execute(delete(models.RecoveryCode).where(models.RecoveryCode.user_id.in_(user_ids)))
        db.execute(delete(models.Feedback).where(
            or_(models.Feedback.workspace_id == workspace_id, models.Feedback.user_id.in_(user_ids))
        ))
        db.execute(delete(models.SignupLink).where(models.SignupLink.created_by_user_id.in_(user_ids)))
        db.execute(update(models.SignupLink).where(models.SignupLink.used_by_user_id.in_(user_ids))
                   .values(used_by_user_id=None))
        # Sign-ins with no workspace (none are expected) and anything elsewhere naming its accounts.
        db.execute(delete(models.LoginEvent).where(models.LoginEvent.user_id.in_(user_ids)))
        db.execute(update(models.AuditEvent).where(models.AuditEvent.actor_user_id.in_(user_ids))
                   .values(actor_user_id=None))

        # Every workspace table, children before the tables they point to.
        scoped = {model.__table__ for model in tenancy.SCOPED_MODELS}
        for table in reversed(models.Base.metadata.sorted_tables):
            if table in scoped:
                db.execute(table.delete().where(table.c.workspace_id == workspace_id))

        db.execute(delete(models.Workspace).where(models.Workspace.id == workspace_id))
    db.expunge_all()  # objects for deleted rows mustn't be written back
    db.add(models.DeletedWorkspace(workspace_id=workspace_id, method=method))


def summary(db: Session, workspace_id: int) -> dict:
    """What deleting would remove, for the owner to see first."""
    with tenancy.unscoped(db):
        members = db.scalars(
            select(models.User).where(models.User.workspace_id == workspace_id).order_by(models.User.id)
        ).all()
        counts = {
            key: db.scalar(select(func.count()).select_from(model).where(model.workspace_id == workspace_id)) or 0
            for key, _label, model in COUNTED
        }
    return {
        "members": [{"name": m.name, "email": m.email, "role": m.role} for m in members],
        "counts": [{"key": key, "label": label, "count": counts[key]} for key, label, _model in COUNTED],
    }


# -----------------------------------------
# Downloading
# -----------------------------------------

def _plain(value):
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value


def _rows(db: Session, table, *where) -> list[dict]:
    columns = [column for column in table.columns if column.name not in SECRET_COLUMNS]
    rows = db.execute(select(*columns).where(*where).order_by(table.c.id)).mappings().all()
    opened = (sealing.open_row(db, table.name, dict(row)) for row in rows)
    return [{key: _plain(value) for key, value in row.items()} for row in opened]


# Each person's own: not in the workspace's download, only in their account's. An owner mustn't
# learn from a download that someone started "I think I got hacked", or what they answered.
PRIVATE = {models.BadDay, models.BreachWatch, models.GuideProgress}


def export_workspace(db: Session, workspace_id: int) -> dict:
    """Everything in the workspace, table by table, without passwords, tokens or what's PRIVATE."""
    with tenancy.unscoped(db):
        tables = {
            model.__table__.name: _rows(db, model.__table__, model.__table__.c.workspace_id == workspace_id)
            for model in sorted(set(tenancy.SCOPED_MODELS) - PRIVATE, key=lambda m: m.__table__.name)
        }
        tables["feedback"] = _rows(db, models.Feedback.__table__, models.Feedback.workspace_id == workspace_id)
    return {"format": EXPORT_FORMAT, "exported_at": models.utc_now().isoformat(), "workspace_id": workspace_id,
            "tables": tables}


def export_account(db: Session, user: models.User) -> dict:
    """One person's own data: their account, sign-ins, feedback and settings."""
    with tenancy.unscoped(db):
        tables = {
            "users": _rows(db, models.User.__table__, models.User.id == user.id),
            "login_events": _rows(db, models.LoginEvent.__table__, models.LoginEvent.user_id == user.id),
            "feedback": _rows(db, models.Feedback.__table__, models.Feedback.user_id == user.id),
            "email_preferences": _rows(db, models.EmailPreference.__table__, models.EmailPreference.user_id == user.id),
            "reminder_states": _rows(db, models.ReminderState.__table__, models.ReminderState.user_id == user.id),
            "mobile_devices": _rows(db, models.MobileDevice.__table__, models.MobileDevice.owner_user_id == user.id),
            "online_accounts": _rows(db, models.OnlineAccount.__table__, models.OnlineAccount.user_id == user.id),
            "helper_links": _rows(db, models.HelperLink.__table__, models.HelperLink.helper_user_id == user.id),
            "guide_progress": _rows(db, models.GuideProgress.__table__, models.GuideProgress.user_id == user.id),
            "breach_watches": _rows(db, models.BreachWatch.__table__, models.BreachWatch.user_id == user.id),
            "bad_days": _rows(db, models.BadDay.__table__, models.BadDay.user_id == user.id),
        }
    return {"format": EXPORT_FORMAT, "exported_at": models.utc_now().isoformat(), "tables": tables}


def _signed_out() -> Response:
    response = Response(status_code=204)
    response.delete_cookie(**cookie_settings())
    return response


def _download(data: dict, filename: str) -> Response:
    # Indented, so it can be read in any text editor, not only by a program.
    body = json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    return Response(body, media_type="application/json", headers={
        "Content-Disposition": f'attachment; filename="{filename}"',
        "Cache-Control": "no-store",
    })


# -----------------------------------------
# Routes
# -----------------------------------------

router = APIRouter(tags=["deletion"])


class DeleteWorkspaceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirm_name: str = Field(max_length=200)
    password: str = Field(max_length=1000)
    code: str | None = Field(default=None, max_length=40)  # when two-step sign-in is on


class PasswordAgain(BaseModel):
    model_config = ConfigDict(extra="forbid")

    password: str = Field(max_length=1000)
    code: str | None = Field(default=None, max_length=40)  # when two-step sign-in is on


def _owner(user: models.User = Depends(current_user)) -> models.User:
    if user.role != "owner":
        raise HTTPException(403, "Only an owner can do this. You can leave the workspace instead.")
    return user


def _client_id(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _confirm_password(db: Session, user: models.User, password: str, code: str | None, request: Request) -> None:
    """The password again, with its own limit on wrong guesses, and the
    two-step code when it's on."""
    key, client = f"user:{user.id}", _client_id(request)
    with confirm_limiter.trying(key, client) as attempt:
        if attempt.wait:
            raise HTTPException(429, "Too many wrong passwords. Try again later.", headers={"Retry-After": str(attempt.wait)})
        if not verify_password(user.password_hash, password):
            attempt.wrong()
            raise HTTPException(400, "That password isn't right.")
    two_step.confirm(db, user, code)


@router.get("/workspace/deletion")
def deletion_summary(db: Session = Depends(get_db), user: models.User = Depends(_owner)) -> dict:
    return {
        "confirm_name": confirm_name(db),
        "you_are_admin": user.is_admin,
        **summary(db, user.workspace_id),
    }


@router.post("/workspace/export")
def download_workspace(
    payload: PasswordAgain,
    request: Request,
    db: Session = Depends(get_db),
    user: models.User = Depends(_owner),
    audit: Audit = Depends(get_audit),
):
    _confirm_password(db, user, payload.password, payload.code, request)
    data = export_workspace(db, user.workspace_id)
    audit.log("user.workspace_export", "Downloaded all of the workspace's data", entity_type="user", entity_id=user.id)
    db.commit()
    return _download(data, f"security-hub-workspace-{models.utc_now():%Y%m%d}.json")


@router.post("/workspace/delete", status_code=204)
def delete_my_workspace(
    payload: DeleteWorkspaceRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: models.User = Depends(_owner),
):
    expected = confirm_name(db)
    if payload.confirm_name.strip() != expected:
        raise HTTPException(422, f'Type the workspace name exactly as shown: "{expected}".')
    _confirm_password(db, user, payload.password, payload.code, request)

    delete_workspace(db, user.workspace_id, method="owner")
    db.commit()
    return _signed_out()


@router.post("/account/export")
def download_account(
    payload: PasswordAgain,
    request: Request,
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
    audit: Audit = Depends(get_audit),
):
    _confirm_password(db, user, payload.password, payload.code, request)
    data = export_account(db, user)
    audit.log("user.account_export", "Downloaded their own account's data", entity_type="user", entity_id=user.id)
    db.commit()
    return _download(data, f"security-hub-account-{models.utc_now():%Y%m%d}.json")


@router.post("/account/leave", status_code=204)
def leave_workspace(
    payload: PasswordAgain,
    request: Request,
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
    audit: Audit = Depends(get_audit),
):
    if user.role == "owner":
        raise HTTPException(
            403, "Owners can't leave: a workspace needs an owner. Delete the workspace, or ask another owner to remove you.",
        )
    _confirm_password(db, user, payload.password, payload.code, request)

    audit.log("user.left", f"{user.name} ({user.email}) left the workspace", entity_type="user", entity_id=user.id)
    db.flush()  # written now, so remove_account clears it from the account like the rest of their history
    remove_account(db, user)
    db.commit()
    return _signed_out()
