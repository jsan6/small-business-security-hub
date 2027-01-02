"""Audit logging: who changed what, when, and from where.

Handlers call these helpers before committing, so the event is saved in the
same transaction as the change it describes: both are written, or neither.
"""

from datetime import date, datetime

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from . import models
from .database import get_db

MAX_VALUE_LENGTH = 500

# Fields recorded for each kind of record. Passwords and hashes are never listed.
ENTITY_FIELDS: dict[str, tuple[str, ...]] = {
    "asset": (
        "name", "asset_type", "manufacturer", "model", "operating_system",
        "os_version", "owner", "criticality", "status", "notes",
    ),
    "assessment": ("control_key", "title", "status", "evidence_status", "notes"),
    "risk": ("title", "description", "likelihood", "impact", "status", "action"),
    "remediation": (
        "title", "description", "owner", "due_date", "priority", "status",
        "risk_id", "control_key",
    ),
    "user": ("email", "name", "role", "is_active"),
    "workspace": ("profile", "name", "country", "count_pages"),
    "device": ("name", "platform", "model", "os_name", "os_version"),
}

ENTITY_NAMES = {
    "asset": "item",
    "assessment": "checklist answer",
    "risk": "risk",
    "remediation": "task",
    "user": "user",
    "workspace": "workspace settings",
    "device": "device",
}


def _label(kind: str, item) -> str:
    if kind == "assessment":
        return f"{item.control_key}: {item.title}"
    if kind == "user":
        return item.email
    if kind == "workspace":
        return item.name or ("Personal" if item.profile == "personal" else "Business")
    return getattr(item, "name", None) or getattr(item, "title", None) or f"#{item.id}"


def _plain(value):
    """Make a value JSON-safe and keep long text from bloating the log."""
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, str) and len(value) > MAX_VALUE_LENGTH:
        return value[:MAX_VALUE_LENGTH] + "…"
    return value


def snapshot(kind: str, item) -> dict:
    return {field: _plain(getattr(item, field)) for field in ENTITY_FIELDS[kind]}


def _short(text: str, limit: int = 300) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


class Audit:
    """Records audit events for one request."""

    def __init__(
        self,
        db: Session,
        actor: models.User | None,
        ip_address: str | None,
        user_agent: str | None,
    ):
        self.db = db
        self.actor = actor
        self.ip_address = ip_address
        self.user_agent = user_agent

    def log(
        self,
        action: str,
        summary: str,
        *,
        entity_type: str | None = None,
        entity_id: int | str | None = None,
        changes: dict | None = None,
        actor_email: str | None = None,
    ) -> models.AuditEvent:
        event = models.AuditEvent(
            occurred_at=models.utc_now(),
            actor_user_id=self.actor.id if self.actor else None,
            actor_email=actor_email or (self.actor.email if self.actor else None),
            action=action,
            entity_type=entity_type,
            entity_id=None if entity_id is None else str(entity_id),
            summary=_short(summary),
            changes=changes or None,
            ip_address=self.ip_address,
            user_agent=_short(self.user_agent, 300) if self.user_agent else None,
        )
        self.db.add(event)
        return event

    def created(self, kind: str, item) -> None:
        self.db.flush()  # assigns item.id
        values = {k: [None, v] for k, v in snapshot(kind, item).items() if v not in (None, "")}
        self.log(
            f"{kind}.create",
            f'Created {ENTITY_NAMES[kind]} "{_label(kind, item)}"',
            entity_type=kind,
            entity_id=item.id,
            changes=values,
        )

    def updated(self, kind: str, item, before: dict) -> None:
        after = snapshot(kind, item)
        diff = {k: [before[k], after[k]] for k in after if before.get(k) != after[k]}

        if not diff:
            return

        self.log(
            f"{kind}.update",
            f'Updated {ENTITY_NAMES[kind]} "{_label(kind, item)}": {", ".join(diff)}',
            entity_type=kind,
            entity_id=item.id,
            changes=diff,
        )

    def deleted(self, kind: str, item, note: str = "") -> None:
        values = {k: [v, None] for k, v in snapshot(kind, item).items() if v not in (None, "")}
        self.log(
            f"{kind}.delete",
            f'Deleted {ENTITY_NAMES[kind]} "{_label(kind, item)}"{note}',
            entity_type=kind,
            entity_id=item.id,
            changes=values,
        )


def request_details(request: Request) -> tuple[str | None, str | None]:
    # An IPv6 address can carry an interface name of any length; the column holds 64.
    ip = request.client.host[:64] if request.client else None
    return ip, request.headers.get("user-agent")


def request_audit(request: Request, db: Session = Depends(get_db)) -> Audit:
    """For routes without a signed-in user yet (sign-in, setup)."""
    return Audit(db, None, *request_details(request))


def cli_audit(db: Session) -> Audit:
    """For changes made with python -m app.manage."""
    return Audit(db, None, None, "command line (app.manage)")
