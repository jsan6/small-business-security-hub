"""Watch a website's certificate, so its expiry date isn't only as new as the last check by hand.

Off until an owner turns it on for a domain, and only for one this workspace has verified.
The hourly job (web.py) then looks once a week, and once a day in the last month or when
something is wrong. Each time it first looks for the workspace's TXT record: gone means it isn't
theirs to watch any more, so the watch ends and the domain isn't verified.

One look is a secure connection to the website, closed at once: no page is asked for. Only to
public addresses, checked the same way as for the domain check (domain_network.py).
"""

import logging
from datetime import timedelta

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from . import models
from .audit import Audit
from .domain_network import CertificateInvalid, DomainNetwork, DomainRefused, FetchFailed, LookupFailed, public_address
from .tenancy import unscoped, use_workspace

logger = logging.getLogger("security_hub.certificates")

EVERY = timedelta(days=7)
EVERY_SOON = timedelta(days=1)
SOON = timedelta(days=30)
# One after the other, and each can take about 20 seconds. The rest are an hour later.
MOST_AT_ONCE = 50


def of(db: Session, domain_id: int) -> models.CertificateWatch | None:
    return db.scalar(select(models.CertificateWatch).where(models.CertificateWatch.domain_id == domain_id))


def describe(watch: models.CertificateWatch | None) -> dict | None:
    if watch is None:
        return None
    return {"checked_at": watch.checked_at, "expires_at": watch.expires_at, "problem": watch.problem}


def _next_look(watch: models.CertificateWatch, now):
    """When to look again after this try."""
    soon = watch.problem is not None or (watch.expires_at is not None and watch.expires_at - now <= SOON)
    return now + (EVERY_SOON if soon else EVERY)


def _look(network: DomainNetwork, name: str, record: str) -> tuple[str, object]:
    """("expires", when), ("problem", which), ("gone", None) or ("later", None) when DNS didn't answer."""
    try:
        if not any(found.strip() == record for found in network.txt(name)):
            return "gone", None
        return "expires", network.certificate_expires(public_address(network, name), name)
    except LookupFailed:
        return "later", None
    except CertificateInvalid:
        return "problem", "not_valid"
    except DomainRefused:
        return "problem", "refused"
    except FetchFailed:
        return "problem", "no_answer"


def run_due(network: DomainNetwork | None = None) -> int:
    """Look at every certificate whose time has come. Returns how many."""
    from .database import SessionLocal
    from .domains_api import VERIFY_PREFIX

    now = models.utc_now()
    with SessionLocal() as db, unscoped(db):
        due = db.execute(
            select(models.CertificateWatch.id, models.CertificateWatch.workspace_id, models.Domain.name, models.Domain.verification_code)
            .join(models.Domain, models.Domain.id == models.CertificateWatch.domain_id)
            .where(models.Domain.verified_at.is_not(None),
                   or_(models.CertificateWatch.next_at.is_(None), models.CertificateWatch.next_at <= now))
            .order_by(models.CertificateWatch.next_at.is_not(None), models.CertificateWatch.next_at, models.CertificateWatch.id)
            .limit(MOST_AT_ONCE)
        ).all()
    if due and network is None:
        network = DomainNetwork()
    for number, workspace_id, name, code in due:
        try:
            # No database connection is held while the website is asked.
            outcome, value = _look(network, name, VERIFY_PREFIX + code)
            with SessionLocal() as db:
                use_workspace(db, workspace_id)
                _keep(db, number, outcome, value)
                db.commit()
        except Exception:  # one website's trouble mustn't stop the others
            logger.exception("Looking at a certificate failed")
    return len(due)


def _keep(db: Session, number: int, outcome: str, value) -> None:
    watch = db.scalar(select(models.CertificateWatch).where(models.CertificateWatch.id == number))
    if watch is None:
        return  # turned off in the meantime
    now = models.utc_now()
    if outcome == "gone":
        domain = db.get(models.Domain, watch.domain_id)
        db.delete(watch)
        domain.verified_at = None
        Audit(db, None, None, None).log(
            "domain.verification_lost",
            f"Verification removed for {domain.name}: its TXT record is gone. Its certificate isn't watched any more",
            entity_type="domain", entity_id=domain.id)
        return
    if outcome == "later":
        watch.next_at = now + EVERY_SOON
        return
    watch.checked_at = now
    if outcome == "expires":
        watch.expires_at, watch.problem = value, None
    else:
        watch.problem = value  # the last date we saw stays
    watch.next_at = _next_look(watch, now)
