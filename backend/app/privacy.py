"""Facts for the public privacy page, read from the code's own settings.

  Public   GET /privacy

The page's wording lives in the frontend (PrivacyPage.tsx). Every number on
it, and whether email and sign-in locations are switched on, comes from here,
so the page describes what this server actually does.

PRIVACY_CONTACT_EMAIL sets the address people can write to. Until it's set,
the page shows a visible placeholder.
"""

import os

from fastapi import APIRouter

from . import backup, bad_day, breach_watch, devices, email_sender, login_events, mobile_api, pwned_passwords, signup_links, tenancy
from .invites import INVITE_LIFETIME
from . import makers, network_score, weaknesses
from .network import FORGET_AFTER, SCANS_KEPT
from .security import SESSION_LIFETIME

router = APIRouter(tags=["privacy"])


@router.get("/privacy")
def privacy_facts() -> dict:
    contact = os.getenv("PRIVACY_CONTACT_EMAIL", "").strip()
    return {
        "contact_email": contact or None,
        "hosted": tenancy.hosted(),
        "sign_in_records_days": login_events.RETENTION.days,
        "unknown_sign_in_days": login_events.UNKNOWN_ACCOUNT_RETENTION.days,
        "bad_day_days": bad_day.KEPT.days,
        "session_days": SESSION_LIFETIME.days,
        "invite_days": INVITE_LIFETIME.days,
        "signup_link_days": signup_links.LIFETIME.days,
        "reports_kept_per_computer": devices.REPORTS_KEPT_PER_DEVICE,
        "checks_kept_per_phone": mobile_api.CHECKS_KEPT_PER_DEVICE,
        "network_device_days": FORGET_AFTER.days,
        "network_scans_kept": SCANS_KEPT,
        "network_score_days": network_score.KEEP.days,
        # Whole public lists this server downloads. Nothing about anyone is sent for them.
        "downloads_maker_list": makers.LIST.downloading(),
        "downloads_weakness_list": weaknesses.LIST.downloading(),
        "backups": {
            # Built-in backups are SQLite only; a hosted PostgreSQL server uses its provider's.
            "built_in": backup.supported(),
            "daily_kept": backup.auto_keep(),
            "manual_kept": backup.KEEP["manual"],
            "before_upgrade_kept": backup.KEEP["pre-upgrade"],
            "before_restore_kept": backup.KEEP["pre-restore"],
        },
        "email_sending": email_sender.mode() == "smtp",
        "sign_in_location": login_events._geoip_path().is_file(),
        "password_breach_check": pwned_passwords.enabled(),
        "breach_alerts": breach_watch.enabled(),
    }
