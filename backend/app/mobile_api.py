"""Phones and tablets: added by hand and self-checked (see mobile_checks.py).

  GET    /mobile-devices                The workspace's phones and tablets, each with its latest check
  GET    /mobile-devices/checks         What each kind of device is asked, with how to check and fix
  POST   /mobile-devices                Add one (anyone: members add their own)
  PATCH  /mobile-devices/{id}           Rename (its owner or a workspace owner); change whose it is (owners)
  DELETE /mobile-devices/{id}           Remove it and its checks (its owner or a workspace owner)
  POST   /mobile-devices/{id}/checks    Save a self-check (its owner or a workspace owner)

Everyone in the workspace can see the list, like the Devices page. Members
can only change phones that are theirs; owners can change any.
"""


from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from . import ages, mobile_checks, models, newest, schemas, sealing, usage
from .audit import Audit
from .auth import current_user, get_audit
from .database import get_db

MAX_MOBILE_DEVICES = 100
CHECKS_KEPT_PER_DEVICE = 20

router = APIRouter(prefix="/mobile-devices", tags=["phones and tablets"])


def _get(db: Session, device_id: int) -> models.MobileDevice:
    device = db.get(models.MobileDevice, device_id)
    if device is None:
        raise HTTPException(404, "Phone or tablet not found")
    return device


def _may_manage(user: models.User, device: models.MobileDevice) -> bool:
    return user.role == "owner" or (user.role == "member" and device.owner_user_id == user.id)


def _require_manage(user: models.User, device: models.MobileDevice) -> None:
    if not _may_manage(user, device):
        raise HTTPException(403, "Only its owner or a workspace owner can change this device")


def _person(db: Session, user_id: int) -> models.User:
    """An active person in this workspace (the lookup is scoped by tenancy)."""
    person = db.get(models.User, user_id)
    if person is None or not person.is_active:
        raise HTTPException(422, "Choose someone in this workspace")
    return person


def _latest(db: Session, device_id: int) -> models.MobileCheck | None:
    return db.scalar(
        select(models.MobileCheck)
        .where(models.MobileCheck.mobile_device_id == device_id)
        .order_by(models.MobileCheck.checked_at.desc(), models.MobileCheck.id.desc())
        .limit(1)
    )


def _read(db: Session, device: models.MobileDevice, user: models.User) -> dict:
    latest = _latest(db, device.id)
    return _describe(device, latest, _names(db, [device], [latest]), user)


def _names(db: Session, devices, checks) -> dict[int, str]:
    """Of whoever these belong to, and whoever checked them."""
    ids = {device.owner_user_id for device in devices} | {check.checked_by_user_id for check in checks if check}
    return {person.id: person.name for person in db.execute(select(models.User.id, models.User.name).where(models.User.id.in_(ids - {None})))}


def _describe(device: models.MobileDevice, latest: models.MobileCheck | None, names: dict[int, str], user: models.User) -> dict:
    answers, unreadable = {}, False
    if latest is not None:
        try:
            answers = latest.answers
        except sealing.Unreadable as error:
            sealing.log_unreadable(error)
            unreadable = True
    return {
        "id": device.id,
        "name": device.name,
        "kind": device.kind,
        "owner_user_id": device.owner_user_id,
        "owner_name": names.get(device.owner_user_id),
        "created_at": device.created_at,
        "latest_check": None if latest is None else {
            "id": latest.id,
            "checked_at": latest.checked_at,
            "checked_by": names.get(latest.checked_by_user_id),
            "os_version": latest.os_version,
            "done": latest.done,
            "not_done": latest.not_done,
            "answers": answers,
            "unreadable": unreadable,
        },
        "recheck_due": latest is not None and ages.older_than(latest.checked_at, mobile_checks.RECHECK_AFTER_DAYS),
        "stale": latest is not None and ages.older_than(latest.checked_at, mobile_checks.STALE_AFTER_DAYS),
        "can_manage": _may_manage(user, device),
    }


# -----------------------------------------
# Reading (everyone in the workspace)
# -----------------------------------------

@router.get("", response_model=list[schemas.MobileDeviceRead])
def list_mobile_devices(db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    devices = db.scalars(select(models.MobileDevice).order_by(models.MobileDevice.name, models.MobileDevice.id)).all()
    checks = newest.of_each(db, models.MobileCheck.mobile_device_id, models.MobileCheck.checked_at)
    names = _names(db, devices, checks.values())
    return [_describe(device, checks.get(device.id), names, user) for device in devices]


@router.get("/checks", response_model=dict[schemas.MobileKind, list[schemas.MobileCheckDefinition]])
def list_checks(_user: models.User = Depends(current_user)):
    return {kind: mobile_checks.as_dicts(kind) for kind in mobile_checks.KINDS}


# -----------------------------------------
# Changing (its owner, or a workspace owner)
# -----------------------------------------

@router.post("", response_model=schemas.MobileDeviceRead, status_code=201)
def add_mobile_device(
    payload: schemas.MobileDeviceCreate,
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
    audit: Audit = Depends(get_audit),
):
    if "owner_user_id" not in payload.model_fields_set:
        owner_id = user.id
    elif payload.owner_user_id == user.id:
        owner_id = user.id
    elif user.role != "owner":
        raise HTTPException(403, "Members can add their own phones and tablets. Ask an owner to add someone else's.")
    else:
        owner_id = None if payload.owner_user_id is None else _person(db, payload.owner_user_id).id

    if (db.scalar(select(func.count()).select_from(models.MobileDevice)) or 0) >= MAX_MOBILE_DEVICES:
        raise HTTPException(422, f"You can list up to {MAX_MOBILE_DEVICES} phones and tablets.")

    device = models.MobileDevice(
        name=payload.name.strip() or mobile_checks.KIND_LABELS[payload.kind],
        kind=payload.kind,
        owner_user_id=owner_id,
        added_by_user_id=user.id,
    )
    db.add(device)
    db.flush()
    audit.log(
        "device.phone_add", f'Added {mobile_checks.KIND_LABELS[device.kind]} "{device.name}"',
        entity_type="phone", entity_id=device.id,
    )
    usage.record(db, "phone_added")
    db.commit()
    return _read(db, device, user)


@router.patch("/{device_id}", response_model=schemas.MobileDeviceRead)
def update_mobile_device(
    device_id: int,
    payload: schemas.MobileDeviceUpdate,
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
    audit: Audit = Depends(get_audit),
):
    device = _get(db, device_id)
    _require_manage(user, device)
    changes: dict[str, list] = {}

    if payload.name is not None and payload.name.strip() and payload.name.strip() != device.name:
        changes["name"] = [device.name, payload.name.strip()]
        device.name = payload.name.strip()

    if "owner_user_id" in payload.model_fields_set and payload.owner_user_id != device.owner_user_id:
        if user.role != "owner":
            raise HTTPException(403, "Only an owner can change whose device this is")
        new_owner = None if payload.owner_user_id is None else _person(db, payload.owner_user_id).id
        changes["owner_user_id"] = [device.owner_user_id, new_owner]
        device.owner_user_id = new_owner

    if changes:
        audit.log(
            "device.phone_update", f'Updated phone or tablet "{device.name}": {", ".join(changes)}',
            entity_type="phone", entity_id=device.id, changes=changes,
        )
        db.commit()
    return _read(db, device, user)


@router.delete("/{device_id}", status_code=204)
def remove_mobile_device(
    device_id: int,
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
    audit: Audit = Depends(get_audit),
):
    device = _get(db, device_id)
    _require_manage(user, device)
    audit.log(
        "device.phone_remove", f'Removed phone or tablet "{device.name}" and its checks',
        entity_type="phone", entity_id=device.id,
    )
    db.execute(delete(models.MobileCheck).where(models.MobileCheck.mobile_device_id == device.id))
    db.delete(device)
    db.commit()
    return Response(status_code=204)


@router.post("/{device_id}/checks", response_model=schemas.MobileDeviceRead, status_code=201)
def save_check(
    device_id: int,
    payload: schemas.MobileCheckCreate,
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
    audit: Audit = Depends(get_audit),
):
    device = _get(db, device_id)
    _require_manage(user, device)
    problem = mobile_checks.validate_answers(device.kind, payload.answers)
    if problem:
        raise HTTPException(422, problem)

    done, not_done = mobile_checks.count(payload.answers)
    db.add(models.MobileCheck(
        mobile_device_id=device.id,
        checked_by_user_id=user.id,
        os_version=(payload.os_version or "").strip() or None,
        done=done,
        not_done=not_done,
        answers=dict(payload.answers),
    ))
    db.flush()

    # Keep only the newest few checks.
    keep = (
        select(models.MobileCheck.id)
        .where(models.MobileCheck.mobile_device_id == device.id)
        .order_by(models.MobileCheck.checked_at.desc(), models.MobileCheck.id.desc())
        .limit(CHECKS_KEPT_PER_DEVICE)
    )
    db.execute(
        delete(models.MobileCheck)
        .where(models.MobileCheck.mobile_device_id == device.id)
        .where(models.MobileCheck.id.not_in(keep.scalar_subquery()))
    )

    audit.log(
        "device.phone_check",
        f'Self-checked "{device.name}": {done} of {done + not_done} done',
        entity_type="phone", entity_id=device.id,
        changes={"answers": [None, dict(payload.answers)]},
    )
    usage.record(db, "phone_check_finished")
    db.commit()
    return _read(db, device, user)
