"""Read-only audit log routes, for owners."""

import csv
import io
import json
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from . import models, schemas
from .audit import Audit
from .auth import get_audit, require_owner
from .database import contains, get_db
from .deletion import PasswordAgain, _confirm_password

router = APIRouter(
    prefix="/audit",
    tags=["audit"],
    dependencies=[Depends(require_owner)],
)

Category = Literal["auth", "user", "asset", "assessment", "risk", "remediation", "device", "domain", "backup", "audit", "email", "admin", "network", "online_account", "leaving", "workspace"]

EXPORT_LIMIT = 50_000


def _db_time(db: Session, value: datetime) -> datetime:
    """Match how the database stores times (SQLite: naive UTC)."""
    value = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    value = value.astimezone(timezone.utc)
    return value.replace(tzinfo=None) if db.get_bind().dialect.name == "sqlite" else value


def _filtered(
    db: Session,
    category: Category | None,
    actor_user_id: int | None,
    entity_type: str | None,
    entity_id: str | None,
    q: str | None,
    since: datetime | None,
    until: datetime | None,
):
    statement = select(models.AuditEvent)

    if category:
        statement = statement.where(models.AuditEvent.action.like(f"{category}.%"))
    if actor_user_id is not None:
        statement = statement.where(models.AuditEvent.actor_user_id == actor_user_id)
    if entity_type:
        statement = statement.where(models.AuditEvent.entity_type == entity_type)
    if entity_id:
        statement = statement.where(models.AuditEvent.entity_id == entity_id)
    if q and q.strip():
        term = q.strip()
        statement = statement.where(
            or_(
                contains(models.AuditEvent.summary, term),
                contains(models.AuditEvent.actor_email, term),
            )
        )
    if since:
        statement = statement.where(models.AuditEvent.occurred_at >= _db_time(db, since))
    if until:
        statement = statement.where(models.AuditEvent.occurred_at < _db_time(db, until))

    return statement


@router.get("", response_model=schemas.AuditPage)
def list_audit_events(
    category: Category | None = None,
    actor_user_id: int | None = None,
    entity_type: str | None = None,
    entity_id: str | None = None,
    q: str | None = Query(default=None, max_length=200),
    since: datetime | None = None,
    until: datetime | None = None,
    before_id: int | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    """Newest first. Page with before_id = the previous page's next_before_id."""
    statement = _filtered(db, category, actor_user_id, entity_type, entity_id, q, since, until)

    if before_id is not None:
        statement = statement.where(models.AuditEvent.id < before_id)

    rows = db.scalars(
        statement.order_by(models.AuditEvent.id.desc()).limit(limit + 1)
    ).all()

    items = rows[:limit]
    more = len(rows) > limit

    return {"items": items, "next_before_id": items[-1].id if more else None}


def _csv_safe(value) -> str:
    """Stop spreadsheets from running cell text as a formula (CSV injection)."""
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


@router.post("/export.csv")
def export_audit_events(
    payload: PasswordAgain,
    request: Request,
    category: Category | None = None,
    actor_user_id: int | None = None,
    entity_type: str | None = None,
    entity_id: str | None = None,
    q: str | None = Query(default=None, max_length=200),
    since: datetime | None = None,
    until: datetime | None = None,
    db: Session = Depends(get_db),
    user: models.User = Depends(require_owner),
    audit: Audit = Depends(get_audit),
):
    """The password again first: the log holds everyone's emails and addresses."""
    _confirm_password(db, user, payload.password, payload.code, request)
    statement = _filtered(db, category, actor_user_id, entity_type, entity_id, q, since, until)
    events = db.scalars(
        statement.order_by(models.AuditEvent.id.desc()).limit(EXPORT_LIMIT)
    ).all()

    # Exporting the log is itself worth recording.
    filters = {
        key: value
        for key, value in {
            "category": category,
            "actor_user_id": actor_user_id,
            "entity_type": entity_type,
            "entity_id": entity_id,
            "q": q,
            "since": since.isoformat() if since else None,
            "until": until.isoformat() if until else None,
        }.items()
        if value not in (None, "")
    }
    audit.log(
        "audit.export",
        f"Exported {len(events)} audit event{'s' if len(events) != 1 else ''} as CSV",
        changes={"filters": [None, filters]} if filters else None,
    )
    db.commit()

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow([
        "occurred_at_utc", "actor_email", "action", "entity_type", "entity_id",
        "summary", "changes", "ip_address", "user_agent",
    ])
    for event in events:
        occurred = event.occurred_at
        occurred = occurred if occurred.tzinfo else occurred.replace(tzinfo=timezone.utc)
        writer.writerow([_csv_safe(value) for value in (
            occurred.isoformat(),
            event.actor_email,
            event.action,
            event.entity_type,
            event.entity_id,
            event.summary,
            json.dumps(event.changes, ensure_ascii=False) if event.changes else "",
            event.ip_address,
            event.user_agent,
        )])

    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    return StreamingResponse(
        iter([buffer.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="audit-log-{stamp}.csv"'},
    )
