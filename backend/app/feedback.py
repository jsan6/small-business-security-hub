"""Send feedback: anyone signed in can send the server's admin a message.

  Signed in   POST /feedback
  Admin only  GET /admin/feedback, PATCH and DELETE /admin/feedback/{id}
              (in admin_api.py)

What's saved: the message, the page it was sent from, the workspace's
account type (personal or business), the workspace, the sender and the time.
The page is cleaned on the server (schemas.clean_page), whatever the browser
sends, so the tokens in invite and sign-up links never reach the table.

The message is stored and returned as plain text. The admin page shows it as
text, never as HTML.
"""

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from . import models, schemas, workspace
from .auth import current_user
from .database import get_db
from .security import LoginLimiter

router = APIRouter(prefix="/feedback", tags=["feedback"])

# 10 messages an hour per person, and 30 from one address. (A sign-in
# limiter; its "email" key is the person here.)
feedback_limiter = LoginLimiter(window_seconds=60 * 60, max_per_email=10, max_per_client=30)


def _client_id(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@router.post("", status_code=201)
def send_feedback(
    payload: schemas.FeedbackCreate,
    request: Request,
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
) -> dict:
    """Save a message for the admin. Returns only that it was received."""
    key, client = f"user:{user.id}", _client_id(request)
    wait = feedback_limiter.retry_after(key, client)
    if wait:
        raise HTTPException(
            429, "You've sent a lot of feedback in the last hour. Try again later.",
            headers={"Retry-After": str(wait)},
        )

    db.add(models.Feedback(
        workspace_id=user.workspace_id,
        user_id=user.id,
        account_type=workspace.current_profile(db),
        page=payload.page,
        message=payload.message,
    ))
    db.commit()
    feedback_limiter.record_failure(key, client)  # counts every message sent
    return {"received": True}
