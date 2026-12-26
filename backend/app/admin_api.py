"""Pages for the server's admin: whoever runs this Security Hub.

  Admin only  GET /admin/overview
              GET /admin/signup-links, POST /admin/signup-links,
              DELETE /admin/signup-links/{id} (cancel an unused one)
              GET /admin/feedback, PATCH /admin/feedback/{id} (mark it new,
              read or resolved), DELETE /admin/feedback/{id}
              GET /admin/usage (usage counts and weekly trends)

Admin is separate from workspace roles. It's granted only on the command
line (python -m app.manage make-admin you@example.com), never through the API.

Everything here is a count across workspaces, except feedback that people
chose to send the admin, which comes with the sender's name and email (the
form says so). These routes never return a workspace's records: no devices,
domains, risks or answers.
Being an admin also gives no access to another workspace's own pages, which
stay scoped to the admin's own workspace like anyone else's.
"""

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import models, schemas, signup_links, usage
from .audit import Audit
from .auth import get_audit, require_admin
from .database import get_db
from .tenancy import unscoped

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_admin)])


def _count(db: Session, statement) -> int:
    return db.scalar(statement) or 0


@router.get("/overview", response_model=schemas.AdminOverview)
def overview(db: Session = Depends(get_db)):
    """Totals across the whole server. Counts only."""
    now = models.utc_now()
    users = select(func.count()).select_from(models.User)
    with unscoped(db):
        workspaces = _count(db, select(func.count()).select_from(models.Workspace))
        personal = _count(
            db,
            select(func.count()).select_from(models.WorkspaceSettings)
            .where(models.WorkspaceSettings.profile == "personal"),
        )
        totals = {
            "accounts": _count(db, users),
            "active_accounts": _count(db, users.where(models.User.is_active.is_(True))),
            "new_accounts_7_days": _count(db, users.where(models.User.created_at >= now - timedelta(days=7))),
            "new_accounts_30_days": _count(db, users.where(models.User.created_at >= now - timedelta(days=30))),
        }
    return schemas.AdminOverview(
        workspaces=workspaces,
        personal_workspaces=personal,
        # Workspaces with no saved settings are business, the default.
        business_workspaces=workspaces - personal,
        **totals,
    )


# -----------------------------------------
# Sign-up links (SIGNUP_MODE=invite)
# -----------------------------------------

def _link_read(link: models.SignupLink) -> dict:
    return {
        "id": link.id,
        "label": link.label,
        "status": signup_links.status(link),
        "created_at": link.created_at,
        "expires_at": link.expires_at,
        "used_at": link.used_at,
        "cancelled_at": link.cancelled_at,
    }


@router.get("/signup-links", response_model=schemas.SignupLinksPage)
def list_signup_links(db: Session = Depends(get_db)):
    """Every sign-up link, newest first, without tokens. Also notes newly expired ones in the audit log."""
    signup_links.log_expired(db)
    links = db.scalars(select(models.SignupLink).order_by(models.SignupLink.id.desc())).all()
    return {
        "mode": signup_links.mode(),
        "warning": signup_links.startup_warning(),
        "links": [_link_read(link) for link in links],
    }


@router.post("/signup-links", response_model=schemas.SignupLinkCreated, status_code=201)
def create_signup_link(
    payload: schemas.SignupLinkCreate,
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_admin),
    audit: Audit = Depends(get_audit),
):
    """A new one-time link. Its token is in this response only."""
    now = models.utc_now()
    pending = db.scalar(
        select(func.count()).select_from(models.SignupLink).where(
            models.SignupLink.used_at.is_(None),
            models.SignupLink.cancelled_at.is_(None),
            models.SignupLink.expires_at > now,
        )
    ) or 0
    if pending >= signup_links.MAX_PENDING:
        raise HTTPException(409, f"There are already {pending} unused links. Cancel some first.")

    token = signup_links.new_token()
    label = (payload.label or "").strip() or None
    link = models.SignupLink(
        token_hash=signup_links.hash_token(token), label=label, created_by_user_id=admin.id,
        created_at=now, expires_at=now + signup_links.LIFETIME,
    )
    db.add(link)
    db.flush()
    audit.log(
        "admin.signup_link_created",
        f"Created sign-up link {signup_links.describe(link)}, valid for 14 days",
        entity_type="signup_link", entity_id=link.id,
    )
    db.commit()
    return {**_link_read(link), "token": token}


@router.delete("/signup-links/{link_id}", status_code=204)
def cancel_signup_link(link_id: int, db: Session = Depends(get_db), audit: Audit = Depends(get_audit)):
    """Cancel an unused link. Used, expired and already cancelled links can't be."""
    link = db.get(models.SignupLink, link_id)
    if link is None:
        raise HTTPException(404, "Sign-up link not found")
    current = signup_links.status(link)
    if current != "unused":
        raise HTTPException(409, f"This link is {current}, so there's nothing to cancel.")
    link.cancelled_at = models.utc_now()
    audit.log(
        "admin.signup_link_cancelled",
        f"Cancelled sign-up link {signup_links.describe(link)}",
        entity_type="signup_link", entity_id=link.id,
    )
    db.commit()
    return Response(status_code=204)


# -----------------------------------------
# Feedback (sent with "Send feedback"; see feedback.py)
# -----------------------------------------

FEEDBACK_SHOWN = 500


@router.get("/feedback", response_model=schemas.FeedbackPage)
def list_feedback(status: schemas.FeedbackStatus | None = None, db: Session = Depends(get_db)):
    """Feedback, newest first, with who sent it. Messages are plain text."""
    query = select(models.Feedback).order_by(models.Feedback.id.desc()).limit(FEEDBACK_SHOWN)
    if status:
        query = query.where(models.Feedback.status == status)
    items = db.scalars(query).all()
    counts = dict(db.execute(
        select(models.Feedback.status, func.count()).group_by(models.Feedback.status)
    ).all())

    user_ids = {item.user_id for item in items}
    workspace_ids = {item.workspace_id for item in items}
    with unscoped(db):
        people = {
            person.id: person
            for person in db.scalars(select(models.User).where(models.User.id.in_(user_ids)))
        }
        names = dict(db.execute(
            select(models.WorkspaceSettings.workspace_id, models.WorkspaceSettings.name)
            .where(models.WorkspaceSettings.workspace_id.in_(workspace_ids))
        ).all())

    def read(item: models.Feedback) -> dict:
        sender = people.get(item.user_id)
        return {
            "id": item.id,
            "created_at": item.created_at,
            "account_type": item.account_type,
            "page": item.page,
            "message": item.message,
            "status": item.status,
            "status_changed_at": item.status_changed_at,
            "sender_name": sender.name if sender else None,
            "sender_email": sender.email if sender else None,
            "workspace_name": names.get(item.workspace_id),
        }

    return {
        "counts": {name: counts.get(name, 0) for name in ("new", "read", "resolved")},
        "items": [read(item) for item in items],
    }


def _feedback(db: Session, feedback_id: int) -> models.Feedback:
    item = db.get(models.Feedback, feedback_id)
    if item is None:
        raise HTTPException(404, "Feedback not found")
    return item


@router.patch("/feedback/{feedback_id}", status_code=204)
def mark_feedback(feedback_id: int, payload: schemas.FeedbackUpdate, db: Session = Depends(get_db)):
    """Mark it new, read or resolved."""
    item = _feedback(db, feedback_id)
    if item.status != payload.status:
        item.status = payload.status
        item.status_changed_at = models.utc_now()
        db.commit()
    return Response(status_code=204)


@router.delete("/feedback/{feedback_id}", status_code=204)
def delete_feedback(feedback_id: int, db: Session = Depends(get_db), audit: Audit = Depends(get_audit)):
    """Delete it for good. The audit log notes that, without the message."""
    item = _feedback(db, feedback_id)
    db.delete(item)
    audit.log("admin.feedback_deleted", f"Deleted feedback #{feedback_id}", entity_type="feedback", entity_id=feedback_id)
    db.commit()
    return Response(status_code=204)


# -----------------------------------------
# Usage counts (see usage.py)
# -----------------------------------------

@router.get("/usage", response_model=schemas.UsageSummary)
def usage_counts(db: Session = Depends(get_db)):
    """Totals and weekly trends across every workspace. Counts only, never a workspace's events."""
    return usage.summary(db)
