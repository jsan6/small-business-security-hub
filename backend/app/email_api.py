"""The weekly email summary, from the person's side.

  Signed in (own settings only)  GET /email/settings, PUT /email/settings,
                                 POST /email/preview, GET /email/preview.html,
                                 POST /email/test
  Anyone with an email link      POST /email/unsubscribe

Each person turns the summary on for themselves; nobody can turn it on for
someone else, and it only ever goes to the address they sign in with, once
that's confirmed: a typing mistake mustn't send someone's score to a stranger.
Whether the server can send email at all is set by whoever runs it, through
environment variables (see email_sender.py). Nothing here stores a password.

The unsubscribe link carries its token after "#", so it stays out of server
logs, and the app sends it here in a POST once the person presses a button.
A link scanner that opens the link therefore can't unsubscribe anyone.
"""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from . import email_codes, email_sender, email_summaries, models, schemas, tenancy
from .audit import Audit, request_details
from .auth import _client_id, current_user, get_audit
from .database import get_db
from .security import LoginLimiter

router = APIRouter(prefix="/email", tags=["email"])

# Three test emails an hour per person, so the button can't be used to flood an inbox.
test_limiter = LoginLimiter(window_seconds=3600, max_per_email=3, max_per_client=10)
# Wrong unsubscribe tokens, per client address (and a ceiling across everyone).
unsubscribe_limiter = LoginLimiter(window_seconds=3600, max_per_email=200, max_per_client=20)
_UNSUBSCRIBE_KEY = "unsubscribe"


def _settings_read(pref: models.EmailPreference, user: models.User) -> schemas.EmailSettingsRead:
    state = email_sender.status()
    return schemas.EmailSettingsRead(
        available=state["available"],
        problem=state["problem"],
        confirmed=email_codes.proven(user),
        weekly_summary=pref.weekly_summary,
        time_zone=pref.time_zone,
        last_sent_at=pref.last_sent_at,
        last_error=pref.last_error,
    )


@router.get("/settings", response_model=schemas.EmailSettingsRead)
def get_settings(db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    pref = email_summaries.preference(db, user)
    db.commit()
    return _settings_read(pref, user)


@router.put("/settings", response_model=schemas.EmailSettingsRead)
def update_settings(
    data: schemas.EmailSettingsUpdate,
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
    audit: Audit = Depends(get_audit),
):
    if not email_summaries.valid_time_zone(data.time_zone):
        raise HTTPException(422, "That isn't a time zone this server knows, such as Europe/London.")
    pref = email_summaries.preference(db, user)
    turning_on = data.weekly_summary and not pref.weekly_summary
    if turning_on and not email_sender.status()["available"]:
        raise HTTPException(409, "This server isn't set up to send email yet. See the guide's email section.")
    if turning_on and not email_codes.proven(user):
        raise HTTPException(409, email_codes.CONFIRM_FIRST)

    was_on = pref.weekly_summary
    pref.weekly_summary, pref.time_zone = data.weekly_summary, data.time_zone
    if was_on != data.weekly_summary:
        audit.log(
            "email.summary_on" if data.weekly_summary else "email.summary_off",
            f"{user.email} turned {'on' if data.weekly_summary else 'off'} their weekly email summary",
            entity_type="user", entity_id=user.id,
            changes={"weekly_summary": [was_on, data.weekly_summary]},
        )
    db.commit()
    return _settings_read(pref, user)


@router.post("/preview", response_model=schemas.EmailPreviewRead)
def preview(db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    """The email as it would look right now. Sends and saves nothing."""
    return email_summaries.preview(db, user)


# The email uses inline styles, which the app's own policy forbids. This page
# gets a stricter one instead: no scripts at all, nothing loaded from anywhere,
# and only Security Hub itself may show it in a frame.
PREVIEW_POLICY = "; ".join([
    "default-src 'none'",
    "style-src 'unsafe-inline'",
    "img-src data:",
    "base-uri 'none'",
    "form-action 'none'",
    "frame-ancestors 'self'",
])


@router.get("/preview.html", response_class=HTMLResponse)
def preview_page(db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    """The HTML email on its own, for the Account page's preview frame."""
    return HTMLResponse(
        email_summaries.preview(db, user)["html"],
        headers={"Content-Security-Policy": PREVIEW_POLICY, "X-Frame-Options": "SAMEORIGIN", "Cache-Control": "no-store"},
    )


@router.post("/test", status_code=204)
def send_test(
    request: Request,
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
    audit: Audit = Depends(get_audit),
):
    """Send this person their summary now, to their own address, marked as a test."""
    client = _client_id(request)
    key = f"user:{user.id}"
    wait = test_limiter.retry_after(key, client)
    if wait:
        raise HTTPException(429, "That's a few test emails already. Try again later.", headers={"Retry-After": str(wait)})
    if not email_sender.status()["available"]:
        raise HTTPException(409, "This server isn't set up to send email yet. See the guide's email section.")
    if not email_codes.proven(user):
        raise HTTPException(409, email_codes.CONFIRM_FIRST)
    test_limiter.record_failure(key, client)  # every attempt counts, sent or not

    pref = email_summaries.preference(db, user)
    db.flush()
    result = email_summaries.send_one(db, user, pref, datetime.now(timezone.utc), audit, force=True)
    if result == "failed":
        raise HTTPException(502, "The mail server didn't accept the email. Whoever runs this server can check its settings.")
    return Response(status_code=204)


@router.post("/unsubscribe", status_code=204)
def unsubscribe(data: schemas.EmailUnsubscribeRequest, request: Request, db: Session = Depends(get_db)):
    """Turn the weekly summary off from an email link. No sign-in needed."""
    client = _client_id(request)
    wait = unsubscribe_limiter.retry_after(_UNSUBSCRIBE_KEY, client)
    if wait:
        raise HTTPException(429, "Too many attempts. Try again later.", headers={"Retry-After": str(wait)})

    pref = email_summaries.find_by_token(db, data.token)
    if pref is None:
        unsubscribe_limiter.record_failure(_UNSUBSCRIBE_KEY, client)
        raise HTTPException(
            404,
            "This link doesn't work anymore. Sign in and turn the weekly summary off on your Account page.",
        )

    tenancy.use_workspace(db, pref.workspace_id)
    if pref.weekly_summary:
        pref.weekly_summary = False
        user = db.get(models.User, pref.user_id)
        Audit(db, None, *request_details(request)).log(
            "email.unsubscribe",
            f"{user.email if user else 'Someone'} turned off their weekly email summary from an email link",
            entity_type="user", entity_id=pref.user_id,
            changes={"weekly_summary": [True, False]},
        )
    db.commit()
    return Response(status_code=204)
