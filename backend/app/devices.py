"""Devices: pairing a device's checker, receiving its reports, and listing them.

Two kinds of caller:

  People (session cookie)   GET /devices, and owners create pairing codes,
                            rename and remove devices.
  A device's checker        POST /devices/pair with a one-time code, then
                            POST /devices/reports with its own token in an
                            "Authorization: Bearer ..." header.

Codes and tokens are only stored as SHA-256 hashes. A code works once and for
PAIRING_CODE_LIFETIME; a token works until the device is removed.
"""

import hashlib
import re
import secrets
from datetime import timedelta

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from . import app_watch, checker_download, models, newest, schemas, sealing, usage
from .audit import Audit, request_details, snapshot
from .auth import current_user, get_audit, require_owner
from .database import get_db
from .security import LoginLimiter, _utc
from .tenancy import unscoped, use_workspace

PAIRING_CODE_LIFETIME = timedelta(minutes=15)
REPORTS_KEPT_PER_DEVICE = 90
TOKEN_PREFIX = "shd_"

# No 0/O or 1/I, so codes are easy to read out and type: 32 letters, 8 of them.
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
CODE_LENGTH = 8

# Failed pairing attempts, to stop codes being guessed: 10 per address and 50
# in total per 15 minutes. (Uses the sign-in limiter; "email" is just a key.)
pairing_limiter = LoginLimiter(max_per_email=50, max_per_client=10)
_PAIRING_KEY = "pairing"


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def normalize_code(code: str) -> str:
    """Upper case, without spaces or dashes: "k7qm-3xpd" → "K7QM3XPD"."""
    return re.sub(r"[^A-Za-z0-9]", "", code).upper()


def _new_code() -> str:
    raw = "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))
    return f"{raw[:4]}-{raw[4:]}"


def _counts(checks: list[schemas.DeviceCheck]) -> dict:
    return {
        "passed": sum(1 for check in checks if check.status == "pass"),
        "failed": sum(1 for check in checks if check.status == "fail"),
        "unknown": sum(1 for check in checks if check.status == "unknown"),
    }


def _check_report(report: schemas.DeviceReportUpload) -> None:
    ids = [check.id for check in report.checks]
    if len(ids) != len(set(ids)):
        raise HTTPException(422, "Each check may appear only once")


def _save_report(db: Session, device: models.Device, report: schemas.DeviceReportUpload) -> models.DeviceReport:
    """Store a report, refresh the device's details, and keep only the newest reports."""
    _check_report(report)
    now = models.utc_now()
    saved = models.DeviceReport(
        device_id=device.id,
        received_at=now,
        collected_at=report.collected_at,
        checker_version=report.checker_version,
        os_version=report.device.os_version,
        # Counted here rather than trusting the summary the device sent.
        **_counts(report.checks),
        checks=[check.model_dump() for check in report.checks],
    )
    db.add(saved)
    device.model = report.device.model
    device.os_name = report.device.os_name
    device.os_version = report.device.os_version
    device.last_report_at = now
    app_watch.save(db, device, report.apps)
    db.flush()

    keep = select(models.DeviceReport.id).where(models.DeviceReport.device_id == device.id) \
        .order_by(models.DeviceReport.received_at.desc(), models.DeviceReport.id.desc()) \
        .limit(REPORTS_KEPT_PER_DEVICE)
    db.execute(
        delete(models.DeviceReport)
        .where(models.DeviceReport.device_id == device.id)
        .where(models.DeviceReport.id.not_in(keep.scalar_subquery()))
    )
    return saved


def _latest(db: Session, device_id: int) -> models.DeviceReport | None:
    return db.scalar(
        select(models.DeviceReport)
        .where(models.DeviceReport.device_id == device_id)
        .order_by(models.DeviceReport.received_at.desc(), models.DeviceReport.id.desc())
        .limit(1)
    )


def _read_report(report: models.DeviceReport) -> dict:
    try:
        checks, unreadable = report.checks, False
    except sealing.Unreadable as error:
        sealing.log_unreadable(error)
        checks, unreadable = [], True
    fields = ("id", "received_at", "collected_at", "checker_version", "os_version", "passed", "failed", "unknown")
    return {**{field: getattr(report, field) for field in fields}, "checks": checks, "unreadable": unreadable}


def _read(db: Session, device: models.Device) -> dict:
    return _describe(device, _latest(db, device.id), app_watch.of(db, device))


def _describe(device: models.Device, latest: models.DeviceReport | None, apps: models.DeviceApps | None) -> dict:
    return {
        **{field: getattr(device, field) for field in (
            "id", "name", "platform", "model", "os_name", "os_version", "paired_at", "last_report_at",
        )},
        "latest_report": _read_report(latest) if latest else None,
        "checker_update": checker_download.available_update(device.platform, latest.checker_version if latest else None),
        "apps": app_watch.describe(apps),
    }


def _get(db: Session, device_id: int) -> models.Device:
    device = db.get(models.Device, device_id)
    if device is None:
        raise HTTPException(404, "Device not found")
    return device


router = APIRouter(prefix="/devices", tags=["devices"])


# -----------------------------------------
# For people
# -----------------------------------------

@router.get("", response_model=list[schemas.DeviceRead])
def list_devices(db: Session = Depends(get_db), _user: models.User = Depends(current_user)):
    devices = db.scalars(select(models.Device).order_by(models.Device.name, models.Device.id))
    reports = newest.of_each(db, models.DeviceReport.device_id, models.DeviceReport.received_at)
    apps = app_watch.of_all(db)
    return [_describe(device, reports.get(device.id), apps.get(device.id)) for device in devices]


@router.post("/pairing-codes", response_model=schemas.PairingCodeCreated, status_code=201)
def create_pairing_code(
    db: Session = Depends(get_db),
    owner: models.User = Depends(require_owner),
    audit: Audit = Depends(get_audit),
):
    code = _new_code()
    expires_at = models.utc_now() + PAIRING_CODE_LIFETIME
    db.add(models.DevicePairingCode(
        code_hash=_hash(normalize_code(code)),
        created_by_user_id=owner.id,
        expires_at=expires_at,
    ))
    audit.log("device.pairing_code", "Created a device pairing code (valid for 15 minutes)", entity_type="device")
    db.commit()
    return {"code": code, "expires_at": expires_at}


@router.patch("/{device_id}", response_model=schemas.DeviceRead)
def rename_device(
    device_id: int,
    payload: schemas.DeviceRename,
    db: Session = Depends(get_db),
    _owner: models.User = Depends(require_owner),
    audit: Audit = Depends(get_audit),
):
    device = _get(db, device_id)
    before = snapshot("device", device)
    device.name = payload.name.strip() or device.name
    audit.updated("device", device, before)
    db.commit()
    return _read(db, device)


@router.delete("/{device_id}", status_code=204)
def remove_device(
    device_id: int,
    db: Session = Depends(get_db),
    _owner: models.User = Depends(require_owner),
    audit: Audit = Depends(get_audit),
):
    """Removes the device and its reports. Its token stops working at once."""
    device = _get(db, device_id)
    audit.deleted("device", device, " and its reports")
    db.execute(delete(models.DeviceReport).where(models.DeviceReport.device_id == device.id))
    db.delete(device)
    db.commit()
    return Response(status_code=204)


# -----------------------------------------
# For a device's checker
# -----------------------------------------

def _client(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@router.post("/pair", response_model=schemas.DevicePaired, status_code=201)
def pair_device(payload: schemas.DevicePairRequest, request: Request, db: Session = Depends(get_db)):
    """Trade a one-time code for a device token, and save the device's first report."""
    client = _client(request)
    wait = pairing_limiter.retry_after(_PAIRING_KEY, client)
    if wait:
        raise HTTPException(429, "Too many pairing attempts. Try again later.", headers={"Retry-After": str(wait)})

    with unscoped(db):  # the code is the only thing that says which workspace
        pairing = db.scalar(
            select(models.DevicePairingCode).where(
                models.DevicePairingCode.code_hash == _hash(normalize_code(payload.code))
            )
        )

    def refuse():
        pairing_limiter.record_failure(_PAIRING_KEY, client)
        # One message for every reason, so it doesn't reveal which codes exist.
        return HTTPException(400, "That pairing code isn't valid. Codes work once, for 15 minutes.")

    now = models.utc_now()
    if pairing is None or pairing.used_at is not None or _utc(pairing.expires_at) <= now:
        raise refuse()

    # The device joins the workspace whose owner made the code.
    use_workspace(db, pairing.workspace_id)

    _check_report(payload.report)
    # Use the code up in one statement, so two devices sending it at the same
    # moment can't both get in. Undone if anything below fails.
    claimed = db.execute(
        update(models.DevicePairingCode)
        .where(models.DevicePairingCode.id == pairing.id, models.DevicePairingCode.used_at.is_(None))
        .values(used_at=now)
        .execution_options(synchronize_session=False)
    ).rowcount
    if claimed != 1:
        db.rollback()
        raise refuse()

    token = TOKEN_PREFIX + secrets.token_urlsafe(32)
    identity = payload.report.device
    device = models.Device(
        name=identity.model,
        platform=payload.report.platform,
        model=identity.model,
        os_name=identity.os_name,
        os_version=identity.os_version,
        token_hash=_hash(token),
        paired_at=now,
        paired_by_user_id=pairing.created_by_user_id,
    )
    db.add(device)
    db.flush()
    _save_report(db, device, payload.report)

    creator = db.get(models.User, pairing.created_by_user_id) if pairing.created_by_user_id else None
    audit = Audit(db, None, *request_details(request))
    audit.log(
        "device.pair",
        f'Paired device "{device.name}" ({device.os_name} {device.os_version})'
        + (f" with a code from {creator.email}" if creator else ""),
        entity_type="device",
        entity_id=device.id,
    )
    usage.record(db, "computer_paired")
    db.commit()
    return {"device_id": device.id, "name": device.name, "token": token}


def device_from_token(
    db: Session = Depends(get_db),
    authorization: str | None = Header(default=None),
) -> models.Device:
    scheme, _, token = (authorization or "").partition(" ")
    device = None
    if scheme.lower() == "bearer" and token.startswith(TOKEN_PREFIX):
        with unscoped(db):  # the token is the only thing that says which device
            device = db.scalar(select(models.Device).where(models.Device.token_hash == _hash(token.strip())))
    if device is None:
        raise HTTPException(
            401,
            "This device isn't paired, or it was removed. Pair it again from the Device checks page.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    # A device only ever reports into its own workspace: nothing in the
    # request can choose another.
    use_workspace(db, device.workspace_id)
    return device


@router.post("/reports", status_code=201)
def upload_report(
    report: schemas.DeviceReportUpload,
    db: Session = Depends(get_db),
    device: models.Device = Depends(device_from_token),
):
    if report.platform != device.platform:
        raise HTTPException(422, f"This device was paired as {device.platform}")
    saved = _save_report(db, device, report)
    db.commit()
    return {"device_id": device.id, "received_at": saved.received_at}
