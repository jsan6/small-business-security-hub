"""Sign-in, sessions and user management routes, plus the auth dependencies."""

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from . import models, schemas
from .audit import Audit, request_audit, request_details, snapshot
from .database import get_db
from .security import (
    EMAIL_PATTERN,
    SESSION_COOKIE,
    SESSION_LIFETIME,
    cookie_settings,
    create_session,
    delete_session,
    delete_user_sessions,
    hash_password,
    login_limiter,
    needs_rehash,
    normalize_email,
    password_problem,
    session_for_token,
    verify_password,
)

# -----------------------------------------
# Dependencies
# -----------------------------------------

def _authenticated_user(
    db: Session = Depends(get_db),
    token: str | None = Cookie(default=None, alias=SESSION_COOKIE),
) -> models.User:
    session = session_for_token(db, token)
    user = db.get(models.User, session.user_id) if session else None

    if user is None or not user.is_active:
        raise HTTPException(401, "Not signed in")

    return user


def current_user(
    user: models.User = Depends(_authenticated_user),
) -> models.User:
    """A signed-in user who does not owe a password change."""
    if user.must_change_password:
        raise HTTPException(
            403,
            detail={
                "code": "password_change_required",
                "message": "Choose a new password before continuing.",
            },
        )

    return user


def get_audit(
    request: Request,
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
) -> Audit:
    """Audit recorder for signed-in routes; the actor is the current user."""
    return Audit(db, user, *request_details(request))


def require_owner(user: models.User = Depends(current_user)) -> models.User:
    if user.role != "owner":
        raise HTTPException(403, "Only an owner can manage users")

    return user


# -----------------------------------------
# Helpers
# -----------------------------------------

def _clean_email(email: str) -> str:
    cleaned = normalize_email(email)

    if not EMAIL_PATTERN.match(cleaned):
        raise HTTPException(422, "Enter a valid email address, like name@example.com.")

    return cleaned


def _check_password(password: str, email: str | None = None) -> None:
    problem = password_problem(password, email)

    if problem:
        raise HTTPException(422, problem)


def _start_session(db: Session, response: Response, user: models.User) -> None:
    token = create_session(db, user)
    user.last_login_at = models.utc_now()
    db.commit()

    response.set_cookie(
        value=token,
        max_age=int(SESSION_LIFETIME.total_seconds()),
        **cookie_settings(),
    )


def _active_owner_count(db: Session) -> int:
    return db.scalar(
        select(func.count())
        .select_from(models.User)
        .where(models.User.role == "owner", models.User.is_active.is_(True))
    ) or 0


def _client_id(request: Request) -> str:
    return request.client.host if request.client else "unknown"


# -----------------------------------------
# /auth
# -----------------------------------------

router = APIRouter(prefix="/auth", tags=["auth"])


@router.get("/status", response_model=schemas.AuthStatus)
def auth_status(
    db: Session = Depends(get_db),
    token: str | None = Cookie(default=None, alias=SESSION_COOKIE),
):
    """Public. Tells the frontend whether to show setup, sign-in or the app."""
    has_users = db.scalar(select(func.count()).select_from(models.User)) or 0

    session = session_for_token(db, token)
    user = db.get(models.User, session.user_id) if session else None

    return {
        "setup_required": has_users == 0,
        "user": user if user is not None and user.is_active else None,
    }


@router.post("/setup", response_model=schemas.UserRead, status_code=201)
def setup(
    payload: schemas.SetupRequest,
    response: Response,
    db: Session = Depends(get_db),
    audit: Audit = Depends(request_audit),
):
    """Create the first account (an owner). Only works while there are no users."""
    if db.scalar(select(func.count()).select_from(models.User)):
        raise HTTPException(409, "Setup is already complete. Sign in instead.")

    email = _clean_email(payload.email)
    _check_password(payload.password, email)

    user = models.User(
        email=email,
        name=payload.name.strip(),
        password_hash=hash_password(payload.password),
        role="owner",
    )
    db.add(user)

    # Who this copy is for picks the checklist and wording (see workspace.py).
    settings = db.get(models.WorkspaceSettings, 1)
    if settings is None:
        settings = models.WorkspaceSettings(id=1)
        db.add(settings)
    settings.profile = payload.profile
    db.flush()

    audit.actor = user
    audit.log(
        "auth.setup",
        f"Created the first account ({email}) as owner, for "
        + ("personal use" if payload.profile == "personal" else "a business or team"),
        entity_type="user",
        entity_id=user.id,
    )

    _start_session(db, response, user)
    db.refresh(user)

    return user


@router.post("/login", response_model=schemas.UserRead)
def login(
    payload: schemas.LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    audit: Audit = Depends(request_audit),
):
    email = normalize_email(payload.email)
    client = _client_id(request)

    wait = login_limiter.retry_after(email, client)
    if wait:
        minutes = max(1, round(wait / 60))
        raise HTTPException(
            429,
            f"Too many sign-in attempts. Try again in about {minutes} minute"
            f"{'' if minutes == 1 else 's'}.",
            headers={"Retry-After": str(wait)},
        )

    user = db.scalar(select(models.User).where(models.User.email == email))

    # Always run a hash check so timing does not reveal whether the email exists.
    valid = verify_password(user.password_hash if user else None, payload.password)

    if not valid or user is None or not user.is_active:
        login_limiter.record_failure(email, client)
        # Blocked attempts (429 above) are not logged, so the rate limit also
        # caps how fast failures can add rows.
        audit.log(
            "auth.login_failed",
            f"Failed sign-in for {email[:200]}"
            + (" (account deactivated)" if valid and user and not user.is_active else ""),
            actor_email=email[:254],
        )
        db.commit()
        raise HTTPException(401, "Incorrect email or password.")

    login_limiter.record_success(email)
    audit.actor = user
    audit.log("auth.login", "Signed in", entity_type="user", entity_id=user.id)

    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(payload.password)

    _start_session(db, response, user)
    db.refresh(user)

    return user


@router.post("/logout", status_code=204)
def logout(
    response: Response,
    db: Session = Depends(get_db),
    token: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    audit: Audit = Depends(request_audit),
):
    session = session_for_token(db, token)
    user = db.get(models.User, session.user_id) if session else None

    if user is not None:
        audit.actor = user
        audit.log("auth.logout", "Signed out", entity_type="user", entity_id=user.id)

    delete_session(db, token)
    db.commit()
    response.delete_cookie(**cookie_settings())


@router.get("/me", response_model=schemas.UserRead)
def me(user: models.User = Depends(_authenticated_user)):
    return user


@router.post("/change-password", response_model=schemas.UserRead)
def change_password(
    payload: schemas.ChangePasswordRequest,
    db: Session = Depends(get_db),
    user: models.User = Depends(_authenticated_user),
    token: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    audit: Audit = Depends(request_audit),
):
    """Works even when a password change is required. Signs out other sessions."""
    if not verify_password(user.password_hash, payload.current_password):
        raise HTTPException(400, "Your current password is incorrect.")

    if payload.new_password == payload.current_password:
        raise HTTPException(422, "Choose a password different from your current one.")

    _check_password(payload.new_password, user.email)

    audit.actor = user
    audit.log(
        "auth.password_change",
        "Replaced their temporary password"
        if user.must_change_password
        else "Changed their password",
        entity_type="user",
        entity_id=user.id,
    )

    user.password_hash = hash_password(payload.new_password)
    user.must_change_password = False
    delete_user_sessions(db, user.id, keep_token=token)

    db.commit()
    db.refresh(user)

    return user


# -----------------------------------------
# /users (owners only)
# -----------------------------------------

users_router = APIRouter(
    prefix="/users",
    tags=["users"],
    dependencies=[Depends(require_owner)],
)


def _get_user(db: Session, user_id: int) -> models.User:
    user = db.get(models.User, user_id)

    if user is None:
        raise HTTPException(404, "User not found")

    return user


@users_router.get("", response_model=list[schemas.UserRead])
def list_users(db: Session = Depends(get_db)):
    return db.scalars(select(models.User).order_by(models.User.id)).all()


@users_router.post("", response_model=schemas.UserRead, status_code=201)
def create_user(
    payload: schemas.UserCreate,
    db: Session = Depends(get_db),
    audit: Audit = Depends(get_audit),
):
    """Add someone with a temporary password they must change at first sign-in."""
    email = _clean_email(payload.email)

    if db.scalar(select(models.User).where(models.User.email == email)):
        raise HTTPException(409, "An account with that email already exists.")

    _check_password(payload.temporary_password, email)

    user = models.User(
        email=email,
        name=payload.name.strip(),
        password_hash=hash_password(payload.temporary_password),
        role=payload.role,
        must_change_password=True,
    )
    db.add(user)
    audit.created("user", user)
    db.commit()
    db.refresh(user)

    return user


@users_router.patch("/{user_id}", response_model=schemas.UserRead)
def update_user(
    user_id: int,
    payload: schemas.UserUpdate,
    db: Session = Depends(get_db),
    owner: models.User = Depends(require_owner),
    audit: Audit = Depends(get_audit),
):
    user = _get_user(db, user_id)
    changes = payload.model_dump(exclude_unset=True)
    before = snapshot("user", user)

    if user.id == owner.id and (
        changes.get("role", user.role) != user.role
        or changes.get("is_active", True) is False
    ):
        raise HTTPException(
            422, "You can't change your own role or deactivate yourself."
        )

    losing_owner = user.role == "owner" and user.is_active and (
        changes.get("role", "owner") != "owner"
        or changes.get("is_active", True) is False
    )

    if losing_owner and _active_owner_count(db) <= 1:
        raise HTTPException(422, "There must be at least one active owner.")

    if "name" in changes and changes["name"] is not None:
        changes["name"] = changes["name"].strip()

    for field, value in changes.items():
        if value is not None:
            setattr(user, field, value)

    if changes.get("is_active") is False:
        delete_user_sessions(db, user.id)

    audit.updated("user", user, before)
    db.commit()
    db.refresh(user)

    return user


@users_router.post("/{user_id}/reset-password", response_model=schemas.UserRead)
def reset_password(
    user_id: int,
    payload: schemas.PasswordReset,
    db: Session = Depends(get_db),
    owner: models.User = Depends(require_owner),
    audit: Audit = Depends(get_audit),
):
    """Set a temporary password and sign the person out everywhere."""
    user = _get_user(db, user_id)

    if user.id == owner.id:
        raise HTTPException(422, "Use Change password for your own account.")

    _check_password(payload.temporary_password, user.email)

    user.password_hash = hash_password(payload.temporary_password)
    user.must_change_password = True
    delete_user_sessions(db, user.id)

    audit.log(
        "user.password_reset",
        f'Reset the password for "{user.email}" and ended their sessions',
        entity_type="user",
        entity_id=user.id,
    )

    db.commit()
    db.refresh(user)

    return user


@users_router.delete("/{user_id}", status_code=204)
def delete_user(
    user_id: int,
    db: Session = Depends(get_db),
    owner: models.User = Depends(require_owner),
    audit: Audit = Depends(get_audit),
):
    user = _get_user(db, user_id)

    if user.id == owner.id:
        raise HTTPException(422, "You can't delete your own account.")

    if user.role == "owner" and user.is_active and _active_owner_count(db) <= 1:
        raise HTTPException(422, "There must be at least one active owner.")

    audit.deleted("user", user)

    # Keep their history: the email snapshot on each event still says who it was.
    db.execute(
        update(models.AuditEvent)
        .where(models.AuditEvent.actor_user_id == user.id)
        .values(actor_user_id=None)
    )

    delete_user_sessions(db, user.id)
    db.delete(user)
    db.commit()
