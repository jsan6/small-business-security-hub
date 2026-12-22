"""Keeps each workspace's data separate. This is the one place isolation is enforced.

Every database session can be given a workspace (use_workspace). From then on:

- Reads: every query on a WorkspaceScoped table, including db.get(), joins,
  subqueries and ORM UPDATE or DELETE statements, only sees rows whose
  workspace_id is that workspace. Another workspace's record simply isn't
  found, so routes answer 404 as for any missing record.
- Writes: new rows are stamped with the workspace, and saving a row that
  belongs to another workspace (or moving a row between workspaces) is refused.
- Fail closed: a query or save on a scoped table in a session with no
  workspace raises IsolationError instead of seeing every workspace's data.

A request's workspace comes from the signed-in user (auth.py) or, for a
device's checker, from its token (devices.py), never from the request itself.

The few places that must look across workspaces (finding a user by email to
sign in, a session or device token, a pairing code, background jobs and the
command line) say so explicitly with `with unscoped(db):`. Keep those blocks
small, and switch to the workspace they find as soon as possible.

Raw SQL (text(), sqlite3) isn't covered: only backup.py uses it, on whole
database files.
"""

import os
from contextlib import contextmanager

from sqlalchemy import event, func, inspect, select
from sqlalchemy.orm import ORMExecuteState, Session, with_loader_criteria

from . import models

_WORKSPACE = "workspace_id"
_UNSCOPED = "unscoped_depth"

# Rows that may belong to no workspace: audit events and sign-in attempts
# for an email with no account. No workspace's queries ever see them.
_MAY_HAVE_NO_WORKSPACE = (models.AuditEvent, models.LoginEvent)


class IsolationError(RuntimeError):
    """A programming mistake that could have mixed up workspaces' data."""


def hosted() -> bool:
    """True when this server is a shared service with open sign-up (SECURITY_HUB_HOSTED=1).

    Off by default: a copy someone installs for themselves behaves as before.
    """
    return os.getenv("SECURITY_HUB_HOSTED", "").strip().lower() in {"1", "true", "yes", "on"}


def use_workspace(db: Session, workspace_id: int) -> None:
    """Tie this session to one workspace. It can't be switched to another afterwards."""
    current = db.info.get(_WORKSPACE)
    if current is not None and current != workspace_id:
        raise IsolationError("This database session already belongs to another workspace")
    db.info[_WORKSPACE] = workspace_id


def workspace_id(db: Session) -> int | None:
    return db.info.get(_WORKSPACE)


def require_workspace(db: Session) -> int:
    current = workspace_id(db)
    if current is None:
        raise IsolationError("No workspace has been chosen for this database session")
    return current


@contextmanager
def unscoped(db: Session):
    """Look across every workspace, for the few lookups that must (see the module docstring)."""
    db.info[_UNSCOPED] = db.info.get(_UNSCOPED, 0) + 1
    try:
        yield db
    finally:
        db.info[_UNSCOPED] -= 1


def _is_unscoped(db: Session) -> bool:
    return db.info.get(_UNSCOPED, 0) > 0


def workspace_count(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(models.Workspace)) or 0


def only_workspace_id(db: Session) -> int | None:
    """The workspace's id when there is exactly one (a copy installed for one customer)."""
    ids = db.scalars(select(models.Workspace.id).limit(2)).all()
    return ids[0] if len(ids) == 1 else None


@contextmanager
def server_wide(db: Session):
    """For events about the whole server (backups, restores) in a fresh session.

    A copy with one workspace records them in that workspace, as before.
    With several, they belong to no customer and are shown to none.
    """
    only = only_workspace_id(db)
    if only is not None:
        use_workspace(db, only)
        yield db
    else:
        with unscoped(db):
            yield db


# -----------------------------------------
# Reads
# -----------------------------------------

SCOPED_MODELS = tuple(
    mapper.class_
    for mapper in models.Base.registry.mappers
    if issubclass(mapper.class_, models.WorkspaceScoped)
)
_SCOPED_TABLES = frozenset(model.__table__.name for model in SCOPED_MODELS)


def _touches_scoped_table(state: ORMExecuteState) -> bool:
    if any(issubclass(mapper.class_, models.WorkspaceScoped) for mapper in state.all_mappers):
        return True
    # all_mappers only lists the top level; count(*) FROM a table, subqueries
    # and joins are found by walking the statement's tables.
    from sqlalchemy.sql import visitors
    from sqlalchemy.sql.schema import Table

    return any(
        isinstance(element, Table) and element.name in _SCOPED_TABLES
        for element in visitors.iterate(state.statement)
    )


@event.listens_for(Session, "do_orm_execute")
def _only_this_workspace(state: ORMExecuteState) -> None:
    if not (state.is_select or state.is_update or state.is_delete):
        return
    session = state.session
    if _is_unscoped(session):
        return

    current = workspace_id(session)
    if current is None:
        if _touches_scoped_table(state):
            raise IsolationError(
                "Query on workspace data without a workspace. "
                "Call tenancy.use_workspace() first, or use tenancy.unscoped() on purpose."
            )
        return

    # Applies to every scoped table anywhere in the statement, and to the
    # loads it causes. It adds nothing to statements without scoped tables.
    state.statement = state.statement.options(*(
        with_loader_criteria(model, model.workspace_id == current, include_aliases=True)
        for model in SCOPED_MODELS
    ))


# -----------------------------------------
# Writes
# -----------------------------------------

@event.listens_for(Session, "before_flush")
def _stamp_and_check(session: Session, _flush_context, _instances) -> None:
    current = workspace_id(session)
    free = _is_unscoped(session)

    for item in session.new:
        if not isinstance(item, models.WorkspaceScoped):
            continue
        if item.workspace_id is None:
            if current is not None:
                item.workspace_id = current
            elif not (free and isinstance(item, _MAY_HAVE_NO_WORKSPACE)):
                raise IsolationError(f"New {type(item).__name__} has no workspace")
        elif current is not None and item.workspace_id != current:
            raise IsolationError(f"New {type(item).__name__} belongs to another workspace")
        elif current is None and not free:
            raise IsolationError(f"Saving {type(item).__name__} without a workspace")

    for item in (*session.dirty, *session.deleted):
        if not isinstance(item, models.WorkspaceScoped):
            continue
        if inspect(item).attrs.workspace_id.history.has_changes():
            raise IsolationError(f"{type(item).__name__} can't move between workspaces")
        if current is not None:
            if item.workspace_id != current:
                raise IsolationError(f"{type(item).__name__} belongs to another workspace")
        elif not free:
            raise IsolationError(f"Changing {type(item).__name__} without a workspace")
