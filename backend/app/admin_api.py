"""Pages for the server's admin: whoever runs this Security Hub.

  Admin only  GET /admin/overview
              GET /admin/signup-links, POST /admin/signup-links,
              DELETE /admin/signup-links/{id} (cancel an unused one)

Admin is separate from workspace roles. It's granted only on the command
line (python -m app.manage make-admin you@example.com), never through the API.

Everything here is a count across workspaces. These routes never return a
workspace's records: no names, emails, devices, domains, risks or answers.
Being an admin also gives no access to another workspace's own pages, which
stay scoped to the admin's own workspace like anyone else's.
"""

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import models, schemas, signup_links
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
