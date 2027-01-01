"""Owner-only routes for making, downloading and restoring backups.

Downloading and restoring ask for the password again, and the two-step code when it's on:
a backup holds everyone's data, and restoring one replaces it.
"""

import os
import secrets
import tempfile
import threading
import time
from pathlib import Path

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from . import backup, models, schemas, sealing, tenancy
from .audit import Audit, request_details
from .auth import get_audit, require_owner
from .database import SessionLocal, get_db
from .deletion import _confirm_password
from .reminders import backup_api_allowed
from .security import _token_id as hash_token


def _only_for_a_single_workspace(db: Session = Depends(get_db)) -> None:
    """A backup is the whole database. With more than one workspace in it,
    downloading or restoring one would cross between customers."""
    if tenancy.hosted():
        raise HTTPException(404, "Not Found")
    if not backup_api_allowed(db):
        raise HTTPException(
            409,
            "Backups in the app are only for a copy with one workspace. "
            "Whoever runs this server can back it up with python -m app.manage backup.",
        )


router = APIRouter(
    prefix="/backups",
    tags=["backups"],
    dependencies=[Depends(require_owner), Depends(_only_for_a_single_workspace)],
)


class PasswordAgain(BaseModel):
    model_config = ConfigDict(extra="forbid")

    password: str = Field(max_length=1000)
    code: str | None = Field(default=None, max_length=40)  # when two-step sign-in is on


# -----------------------------------------
# Permission for one restore
# -----------------------------------------

# A restore's request body is the file itself, so the password can't be in it, and it must never
# be in an address. It's asked for just before, and answered with this: good for one restore.
# Kept in memory (the app runs as a single process): by hash, whose it is and when it ends.
PERMISSION_SECONDS = 10 * 60
_permissions: dict[str, tuple[int, str, float]] = {}
_lock = threading.Lock()


def _give_permission(user: models.User) -> str:
    token, now = secrets.token_urlsafe(32), time.monotonic()
    with _lock:
        for key in [key for key, (_, _, ends) in _permissions.items() if ends <= now]:
            del _permissions[key]
        _permissions[hash_token(token)] = (user.id, user.password_hash, now + PERMISSION_SECONDS)
    return token


def _take_permission(token: str | None, user: models.User) -> tuple[int, str, float]:
    """Taken before the restore starts, so two at the same moment can't both use it."""
    with _lock:
        found = _permissions.pop(hash_token(token or ""), None)
    # If the password has changed since, it no longer counts.
    if found is None or found[:2] != (user.id, user.password_hash) or found[2] <= time.monotonic():
        raise HTTPException(409, "Enter your password again to restore a backup.")
    return found


def _read(info: backup.BackupInfo) -> dict:
    return {
        "name": info.name,
        "kind": info.kind,
        "created_at": info.created_at,
        "size_bytes": info.size_bytes,
        "before_encryption": backup.before_encryption(info.path),
    }


def _bad_request(error: backup.BackupError) -> HTTPException:
    return HTTPException(status_code=400, detail=str(error))


@router.get("", response_model=schemas.BackupStatus)
def get_backups(db: Session = Depends(get_db)):
    in_use = sealing.in_use(db)
    fingerprint = in_use.fingerprint if in_use else None
    if not backup.supported():
        return {
            "encryption_fingerprint": fingerprint,
            "supported": False,
            "automatic": False,
            "keep_automatic": backup.auto_keep(),
            "directory": None,
            "last_backup_at": None,
            "backups": [],
        }

    backups = backup.list_backups()
    return {
        "encryption_fingerprint": fingerprint,
        "supported": True,
        "automatic": backup.automatic_backups_enabled,
        "keep_automatic": backup.auto_keep(),
        "directory": str(backup.backup_dir()),
        "last_backup_at": backups[0].created_at if backups else None,
        "backups": [_read(info) for info in backups],
    }


@router.post("", response_model=schemas.BackupRead, status_code=201)
def create_backup(db: Session = Depends(get_db), audit: Audit = Depends(get_audit)):
    try:
        info = backup.create_backup("manual")
    except backup.BackupError as error:
        raise _bad_request(error) from error

    audit.log("backup.create", f'Created backup "{info.name}"', entity_type="backup", entity_id=info.name)
    db.commit()
    return _read(info)


@router.post("/{name}/download")
def download_backup(
    name: str,
    payload: PasswordAgain,
    request: Request,
    user: models.User = Depends(require_owner),
    db: Session = Depends(get_db),
    audit: Audit = Depends(get_audit),
):
    try:
        info = backup.find_backup(name)
    except backup.BackupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    _confirm_password(db, user, payload.password, payload.code, request)

    audit.log("backup.download", f'Downloaded backup "{info.name}"', entity_type="backup", entity_id=info.name)
    db.commit()

    return FileResponse(
        info.path,
        media_type="application/vnd.sqlite3",
        filename=info.name,
        headers={"Cache-Control": "no-store"},
    )


@router.post("/restore/permission")
def allow_restore(
    payload: PasswordAgain, request: Request, user: models.User = Depends(require_owner), db: Session = Depends(get_db),
):
    """The password again (and the two-step code when it's on), for one restore within 10 minutes."""
    _confirm_password(db, user, payload.password, payload.code, request)
    db.commit()  # a code works once
    return JSONResponse({"permission": _give_permission(user)}, headers={"Cache-Control": "no-store"})


@router.post("/restore", response_model=schemas.RestoreResult)
async def restore_backup(
    request: Request,
    filename: str | None = Query(default=None, max_length=200),
    permission: str | None = Header(default=None, alias="X-Restore-Permission", max_length=100),
    user: models.User = Depends(require_owner),
    db: Session = Depends(get_db),
):
    """Replace all data with an uploaded backup (the request body is the file). Needs /restore/permission."""
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > backup.MAX_RESTORE_BYTES:
        raise HTTPException(status_code=413, detail="That file is too large to be a Security Hub backup.")

    taken = _take_permission(permission, user)
    actor_email = user.email
    ip_address, user_agent = request_details(request)
    # Let go of this request's database connection before the data is replaced.
    db.close()

    upload, replaced = None, False
    try:
        upload_dir = await run_in_threadpool(backup.backup_dir)
        handle, name = tempfile.mkstemp(prefix=".upload-", suffix=".db", dir=upload_dir)
        upload = Path(name)
        received = 0
        with os.fdopen(handle, "wb") as file:
            async for chunk in request.stream():
                received += len(chunk)
                if received > backup.MAX_RESTORE_BYTES:
                    raise HTTPException(
                        status_code=413, detail="That file is too large to be a Security Hub backup."
                    )
                file.write(chunk)

        if received == 0:
            raise HTTPException(status_code=400, detail="Choose a backup file to restore.")

        try:
            safety = await run_in_threadpool(backup.restore_backup, upload)
        except backup.BackupError as error:
            raise _bad_request(error) from error
        replaced = True
    finally:
        if not replaced:  # such as the wrong file: another can be chosen without the password again
            with _lock:
                _permissions[hash_token(permission or "")] = taken
        if upload is not None:
            upload.unlink(missing_ok=True)

    # Recorded in the restored data, so the log shows where it came from.
    source = f' "{filename}"' if filename else ""
    with SessionLocal() as restored:
        with tenancy.server_wide(restored):
            Audit(restored, None, ip_address, user_agent).log(
                "backup.restore",
                f"Restored all data from backup{source}. The data it replaced was saved as \"{safety.name}\". Everyone was signed out.",
                entity_type="backup",
                entity_id=safety.name,
                actor_email=actor_email,
            )
            restored.commit()

    return {"restored": True, "previous_data_backup": safety.name}
