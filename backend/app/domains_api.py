"""Domain check routes. Everyone in a workspace can read results; owners add, verify and run checks.

  GET    /domains                 Domains, each with its latest results and score history
  POST   /domains                 Add a domain (owners)
  DELETE /domains/{id}            Remove it and its results (owners)
  POST   /domains/{id}/verify     Look for this workspace's TXT record (owners)
  POST   /domains/{id}/scans      Run a basic or verified check (owners)
  GET    /domains/{id}/doors      Which doors are open on its server (owners, like the next two)
  POST   /domains/{id}/doors      Check them, after proving the server is yours again (server_doors.py)
  PATCH  /domains/{id}/doors      Which ones should be open
  PUT    /domains/{id}/certificate-watch   {on}: look at its certificate by itself (owners, certificate_watch.py)

Verification belongs to the workspace that did it: each workspace has its own
code for a domain, and another workspace's record doesn't count. A verified
check looks for the record again first, and drops verification if it's gone.
"""

import secrets
from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import certificate_watch, models, schemas, sealing, server_doors
from .audit import Audit
from .auth import current_user, get_audit, require_owner
from .database import get_db
from .domain_checks import as_dicts, run_scan, score
from .domain_network import DomainNetwork, DomainRefused, FetchFailed, LookupFailed, validate_domain
from .security import LoginLimiter

MAX_DOMAINS = 20
HISTORY_LIMIT = 100
VERIFIED_SCAN_INTERVAL = timedelta(hours=1)
VERIFY_PREFIX = "securityhub-verify="

# Basic checks: 10 an hour per person and 30 per workspace. Verification
# attempts: 20 an hour per workspace. (Sign-in limiters; the keys are ours.)
check_limiter = LoginLimiter(window_seconds=60 * 60, max_per_email=10, max_per_client=30)
verify_limiter = LoginLimiter(window_seconds=60 * 60, max_per_email=20, max_per_client=20)

router = APIRouter(prefix="/domains", tags=["domains"])


def get_domain_network() -> DomainNetwork:
    """The real network. Tests override this dependency with a fake."""
    return DomainNetwork()


def get_server_network() -> server_doors.ServerNetwork:
    """The real network. Tests override this dependency with a fake."""
    return server_doors.ServerNetwork()


def _get(db: Session, domain_id: int) -> models.Domain:
    domain = db.get(models.Domain, domain_id)
    if domain is None:
        raise HTTPException(404, "Domain not found")
    return domain


def _record(domain: models.Domain) -> str:
    return VERIFY_PREFIX + domain.verification_code


def _last_verified_scan(db: Session, domain: models.Domain):
    return db.scalar(
        select(func.max(models.DomainScan.run_at)).where(
            models.DomainScan.domain_id == domain.id, models.DomainScan.kind == "verified"
        )
    )


def _read_scan(scan: models.DomainScan) -> dict:
    try:
        results, unreadable = scan.results, False
    except sealing.Unreadable as error:
        sealing.log_unreadable(error)
        results, unreadable = [], True
    fields = ("id", "run_at", "kind", "score", "certificate_expires_at")
    return {**{field: getattr(scan, field) for field in fields}, "results": results, "unreadable": unreadable}


def _read_all(db: Session, domains: list[models.Domain]) -> list[dict]:
    """Three questions to the database, however many domains there are."""
    ids = [domain.id for domain in domains]
    place = func.row_number().over(
        partition_by=models.DomainScan.domain_id, order_by=[models.DomainScan.run_at.desc(), models.DomainScan.id.desc()]).label("place")
    ranked = select(models.DomainScan.id, place).where(models.DomainScan.domain_id.in_(ids)).subquery()
    scans: dict[int, list[models.DomainScan]] = {number: [] for number in ids}  # newest first
    for scan in db.scalars(
        select(models.DomainScan).join(ranked, ranked.c.id == models.DomainScan.id).where(ranked.c.place <= HISTORY_LIMIT)
        .order_by(models.DomainScan.run_at.desc(), models.DomainScan.id.desc())
    ):
        scans[scan.domain_id].append(scan)
    last_verified = dict(map(tuple, db.execute(
        select(models.DomainScan.domain_id, func.max(models.DomainScan.run_at))
        .where(models.DomainScan.domain_id.in_(ids), models.DomainScan.kind == "verified")
        .group_by(models.DomainScan.domain_id)
    )))
    watches = {watch.domain_id: watch for watch in db.scalars(
        select(models.CertificateWatch).where(models.CertificateWatch.domain_id.in_(ids)))}

    now = models.utc_now()
    shown = []
    for domain in domains:
        next_allowed = last_verified[domain.id] + VERIFIED_SCAN_INTERVAL if domain.id in last_verified else None
        shown.append({
            "id": domain.id,
            "name": domain.name,
            "created_at": domain.created_at,
            "verified_at": domain.verified_at,
            "verification_record": _record(domain),
            "next_verified_scan_at": next_allowed if next_allowed and next_allowed > now else None,
            "latest_scan": _read_scan(scans[domain.id][0]) if scans[domain.id] else None,
            "history": list(reversed(scans[domain.id])),
            "certificate_watch": certificate_watch.describe(watches.get(domain.id)),
        })
    return shown


def _read(db: Session, domain: models.Domain) -> dict:
    return _read_all(db, [domain])[0]


def _wait(seconds: int, message: str) -> HTTPException:
    minutes = max(1, round(seconds / 60))
    return HTTPException(
        429, f"{message} Try again in about {minutes} minute{'' if minutes == 1 else 's'}.",
        headers={"Retry-After": str(seconds)},
    )


def _has_record(network: DomainNetwork, domain: models.Domain) -> bool:
    """LookupFailed if DNS didn't answer; we never drop verification on a failed lookup."""
    wanted = _record(domain)
    return any(record.strip() == wanted for record in network.txt(domain.name))


def _lose_verification(db: Session, domain: models.Domain, audit: Audit) -> None:
    domain.verified_at = None
    db.execute(delete(models.CertificateWatch).where(models.CertificateWatch.domain_id == domain.id))
    audit.log(
        "domain.verification_lost",
        f"Verification removed for {domain.name}: its TXT record is gone",
        entity_type="domain", entity_id=domain.id,
    )
    db.commit()


# -----------------------------------------
# Reading (everyone in the workspace)
# -----------------------------------------

@router.get("", response_model=list[schemas.DomainRead])
def list_domains(db: Session = Depends(get_db), _user: models.User = Depends(current_user)):
    domains = db.scalars(select(models.Domain).order_by(models.Domain.name, models.Domain.id)).all()
    return _read_all(db, domains)


# -----------------------------------------
# Owners
# -----------------------------------------

@router.post("", response_model=schemas.DomainRead, status_code=201)
def add_domain(
    payload: schemas.DomainCreate,
    db: Session = Depends(get_db),
    owner: models.User = Depends(require_owner),
    audit: Audit = Depends(get_audit),
):
    try:
        name = validate_domain(payload.name)
    except DomainRefused as error:
        raise HTTPException(422, str(error)) from None
    if db.scalar(select(models.Domain.id).where(models.Domain.name == name)) is not None:
        raise HTTPException(409, f"{name} is already on your list.")
    if (db.scalar(select(func.count()).select_from(models.Domain)) or 0) >= MAX_DOMAINS:
        raise HTTPException(422, f"You can check up to {MAX_DOMAINS} domains. Remove one you no longer need first.")

    domain = models.Domain(name=name, verification_code=secrets.token_hex(16), added_by_user_id=owner.id)
    db.add(domain)
    db.flush()
    audit.log("domain.add", f"Added domain {name}", entity_type="domain", entity_id=domain.id)
    db.commit()
    return _read(db, domain)


@router.delete("/{domain_id}", status_code=204)
def remove_domain(
    domain_id: int,
    db: Session = Depends(get_db),
    _owner: models.User = Depends(require_owner),
    audit: Audit = Depends(get_audit),
):
    domain = _get(db, domain_id)
    audit.log("domain.remove", f"Removed domain {domain.name} and its results", entity_type="domain", entity_id=domain.id)
    db.execute(delete(models.DomainScan).where(models.DomainScan.domain_id == domain.id))
    db.delete(domain)
    db.commit()
    return Response(status_code=204)


@router.post("/{domain_id}/verify", response_model=schemas.DomainRead)
def verify_domain(
    domain_id: int,
    db: Session = Depends(get_db),
    owner: models.User = Depends(require_owner),
    audit: Audit = Depends(get_audit),
    network: DomainNetwork = Depends(get_domain_network),
):
    domain = _get(db, domain_id)
    key = f"workspace:{owner.workspace_id}"
    wait = verify_limiter.retry_after(key, key)
    if wait:
        raise _wait(wait, "Too many verification attempts.")
    verify_limiter.record_failure(key, key)  # counts every attempt

    try:
        found = _has_record(network, domain)
    except LookupFailed:
        raise HTTPException(503, f"Couldn't look up {domain.name}'s DNS records just now. Try again in a minute.") from None

    if not found:
        if domain.verified_at is not None:
            _lose_verification(db, domain, audit)
        raise HTTPException(
            422,
            f'The TXT record wasn\'t found at {domain.name}. Add "{_record(domain)}" as a TXT record there. '
            "DNS changes can take a few minutes, sometimes longer, to show up.",
        )
    if domain.verified_at is None:
        domain.verified_at = models.utc_now()
        audit.log("domain.verify", f"Verified {domain.name} with a DNS TXT record", entity_type="domain", entity_id=domain.id)
        db.commit()
    return _read(db, domain)


@router.post("/{domain_id}/scans", response_model=schemas.DomainScanRead, status_code=201)
def run_check(
    domain_id: int,
    payload: schemas.DomainScanRequest,
    db: Session = Depends(get_db),
    owner: models.User = Depends(require_owner),
    audit: Audit = Depends(get_audit),
    network: DomainNetwork = Depends(get_domain_network),
):
    domain = _get(db, domain_id)
    verified = payload.kind == "verified"

    if verified:
        if domain.verified_at is None:
            raise HTTPException(403, f"Verify {domain.name} first. The full check only runs on domains this workspace has verified.")
        last = _last_verified_scan(db, domain)
        if last is not None and models.utc_now() - last < VERIFIED_SCAN_INTERVAL:
            remaining = int((last + VERIFIED_SCAN_INTERVAL - models.utc_now()).total_seconds()) + 1
            raise _wait(remaining, "A full check runs at most once an hour per domain.")
        try:
            still_there = _has_record(network, domain)
        except LookupFailed:
            raise HTTPException(503, f"Couldn't confirm {domain.name}'s verification record just now. Try again in a minute.") from None
        if not still_there:
            _lose_verification(db, domain, audit)
            raise HTTPException(409, f"The verification record is no longer at {domain.name}, so it isn't verified any more. Add it back and verify again.")
    else:
        user_key, workspace_key = f"user:{owner.id}", f"workspace:{owner.workspace_id}"
        wait = check_limiter.retry_after(user_key, workspace_key)
        if wait:
            raise _wait(wait, "Too many checks.")
        check_limiter.record_failure(user_key, workspace_key)  # counts every check

    try:
        results, expires = run_scan(network, domain.name, verified=verified)
    except DomainRefused as error:
        audit.log("domain.check_refused", f"Refused to check {domain.name}: {error}", entity_type="domain", entity_id=domain.id)
        db.commit()
        raise HTTPException(422, str(error)) from None

    value = score(results)
    scan = models.DomainScan(
        domain_id=domain.id,
        run_at=models.utc_now(),
        kind=payload.kind,
        score=value,
        results=as_dicts(results),
        certificate_expires_at=expires,
        run_by_user_id=owner.id,
    )
    db.add(scan)
    db.flush()
    audit.log(
        "domain.check",
        f"Ran a {'full (verified)' if verified else 'basic'} check of {domain.name}: "
        + (f"score {value}" if value is not None else "nothing could be scored"),
        entity_type="domain", entity_id=domain.id,
    )
    db.commit()
    db.refresh(scan)
    return _read_scan(scan)


class CertificateWatchChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    on: bool


@router.put("/{domain_id}/certificate-watch", response_model=schemas.DomainRead)
def watch_certificate(
    domain_id: int, payload: CertificateWatchChange,
    db: Session = Depends(get_db), _owner: models.User = Depends(require_owner), audit: Audit = Depends(get_audit),
):
    """On: the hourly job looks, the first time within an hour."""
    domain = db.scalar(select(models.Domain).where(models.Domain.id == domain_id).with_for_update())  # two at once: one after the other
    if domain is None:
        raise HTTPException(404, "Domain not found")
    if payload.on and domain.verified_at is None:
        raise HTTPException(403, f"Verify {domain.name} first.")
    watch = certificate_watch.of(db, domain_id)
    if payload.on and watch is None:
        db.add(models.CertificateWatch(domain_id=domain_id))
    elif not payload.on and watch is not None:
        db.delete(watch)
    if payload.on == (watch is None):
        said = "Started" if payload.on else "Stopped"
        audit.log("domain.certificate_watch", f"{said} watching the certificate of {domain.name}", entity_type="domain", entity_id=domain.id)
    try:
        db.commit()
    except IntegrityError:  # two owners at once: it's on either way
        db.rollback()
    return _read(db, _get(db, domain_id))


# -----------------------------------------
# Open doors on its server (owners)
# -----------------------------------------

class ServerDoorsAgree(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # "This server is mine, or I'm allowed to check it." There's no other value.
    this_server_is_mine: Literal[True]


class ServerDoorsPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    should_be_open: list[Literal[tuple(server_doors.DOORS)]] = Field(max_length=len(server_doors.DOORS))


@router.get("/{domain_id}/doors")
def read_doors(domain_id: int, db: Session = Depends(get_db), _owner: models.User = Depends(require_owner)):
    return server_doors.describe(server_doors.of(db, _get(db, domain_id).id), models.utc_now())


@router.patch("/{domain_id}/doors")
def set_doors(
    domain_id: int, payload: ServerDoorsPolicy, db: Session = Depends(get_db), _owner: models.User = Depends(require_owner),
):
    check = server_doors.of(db, _get(db, domain_id).id)
    if check is None or check.results_at is None:
        raise HTTPException(409, "Check the server first.")
    if server_doors.read(check) is None:
        raise HTTPException(409, "These results can't be read, so they can't be changed.")
    server_doors.should_be_open(check, payload.should_be_open)
    db.commit()
    return server_doors.describe(check, models.utc_now())


@router.post("/{domain_id}/doors")
def check_doors(
    domain_id: int,
    payload: ServerDoorsAgree,
    db: Session = Depends(get_db),
    owner: models.User = Depends(require_owner),
    audit: Audit = Depends(get_audit),
    network: server_doors.ServerNetwork = Depends(get_server_network),
):
    domain = _get(db, domain_id)
    name, record, key = domain.name, _record(domain), f"workspace:{owner.workspace_id}"
    if domain.verified_at is None:
        raise HTTPException(403, f"Verify {name} first.")
    now = models.utc_now()
    if (wait := server_doors.describe(server_doors.of(db, domain_id), now)["again_in"]):
        raise _wait(wait, "A server's doors can be checked at most once an hour.")
    if wait := verify_limiter.retry_after(key, key):
        raise _wait(wait, "Too many attempts.")
    verify_limiter.record_failure(key, key)  # counts every attempt
    if not server_doors.claim(db, domain_id, owner.id, now):
        raise _wait(60 * 60, "A server's doors can be checked at most once an hour.")
    audit.log(
        "domain.doors", f"Said the server of {name} is theirs, and agreed to check which doors are open",
        entity_type="domain", entity_id=domain_id,
    )
    db.commit()  # nobody else has to wait while the server is asked

    def refuse(status: int, message: str) -> HTTPException:
        """Not one door was tried, so trying again needn't wait an hour."""
        if check := server_doors.of(db, domain_id):
            check.started_at = None
            db.commit()
        return HTTPException(status, message)

    try:
        if not _has_record(network, domain):
            _lose_verification(db, domain, audit)
            raise refuse(409, f"The verification record is no longer at {name}, so it isn't verified any more. Add it back and verify again.")
        db.commit()
        address = server_doors.proved_address(network, name, record)
    except LookupFailed:
        raise refuse(503, f"Couldn't confirm {name}'s verification record just now. Try again in a minute.") from None
    except (server_doors.NotProved, DomainRefused) as error:
        raise refuse(422, str(error)) from None
    except FetchFailed:
        raise refuse(422, f"{name} has no address to check.") from None

    try:
        results = server_doors.look(network, address)
    except server_doors.CouldntConnect:
        raise HTTPException(
            503, f"Security Hub's own connection had a problem, so this says nothing about {name}. Try again in an hour.") from None
    check = server_doors.of(db, domain_id)
    if check is None:
        raise HTTPException(404, "Domain not found")  # removed in the meantime
    server_doors.keep(check, results, models.utc_now())
    db.commit()
    return server_doors.describe(check, models.utc_now())
