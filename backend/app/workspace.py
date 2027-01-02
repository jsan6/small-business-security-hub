"""Workspace settings: who a workspace is for (see models.WorkspaceSettings).

Queries here only see the current workspace's row (see tenancy.py).
"""

from typing import Literal

from fastapi import APIRouter, Depends
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from . import models, schemas
from .audit import Audit, snapshot
from .auth import current_user, get_audit, require_owner
from .database import get_db

Profile = Literal["personal", "business"]
DEFAULT_PROFILE: Profile = "business"


def current(db: Session) -> models.WorkspaceSettings:
    """The saved settings, or unsaved defaults if there are none yet."""
    return db.scalar(select(models.WorkspaceSettings)) or models.WorkspaceSettings(
        profile=DEFAULT_PROFILE, name=None, count_pages=True
    )


def current_profile(db: Session) -> str:
    return current(db).profile


def for_update(db: Session) -> models.WorkspaceSettings:
    """The settings row, created (with defaults) if it doesn't exist yet."""
    settings = db.scalar(select(models.WorkspaceSettings))
    if settings is None:
        settings = models.WorkspaceSettings(profile=DEFAULT_PROFILE)
        db.add(settings)
        db.flush()
    return settings


router = APIRouter(prefix="/workspace", tags=["workspace"])


@router.get("", response_model=schemas.WorkspaceRead, dependencies=[Depends(current_user)])
def get_workspace(db: Session = Depends(get_db)):
    return current(db)


@router.patch("", response_model=schemas.WorkspaceRead, dependencies=[Depends(require_owner)])
def update_workspace(
    payload: schemas.WorkspaceUpdate,
    db: Session = Depends(get_db),
    audit: Audit = Depends(get_audit),
):
    settings = for_update(db)
    before = snapshot("workspace", settings)

    values = payload.model_dump(exclude_unset=True)
    if "profile" in values and values["profile"] is not None:
        settings.profile = values["profile"]
    if "name" in values:
        settings.name = (values["name"] or "").strip() or None
    if "country" in values:
        settings.country = values["country"]
    if values.get("count_pages") is not None:
        settings.count_pages = values["count_pages"]
        if not settings.count_pages:
            db.execute(delete(models.PageCount))

    audit.updated("workspace", settings, before)
    db.commit()
    db.refresh(settings)
    return settings
