"""Pages for the server's admin: whoever runs this Security Hub.

  Admin only  GET /admin/overview

Admin is separate from workspace roles. It's granted only on the command
line (python -m app.manage make-admin you@example.com), never through the API.

Everything here is a count across workspaces. These routes never return a
workspace's records: no names, emails, devices, domains, risks or answers.
Being an admin also gives no access to another workspace's own pages, which
stay scoped to the admin's own workspace like anyone else's.
"""

from datetime import timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import models, schemas
from .auth import require_admin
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
