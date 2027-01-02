"""Sign-in, sessions and user management routes, plus the auth dependencies."""

from contextlib import nullcontext

from fastapi import APIRouter, BackgroundTasks, Cookie, Depends, HTTPException, Request, Response
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import email_codes, email_sender, known_browsers, login_events, models, pwned_passwords, schemas, signup_links, two_step
from .audit import Audit, request_audit, request_details, snapshot
from .demo import demo_on
from .database import FIRST_ACCOUNT, WORKSPACE_OWNERS, get_db, one_at_a_time
from .security import (
    LoginLimiter,
    SESSION_COOKIE,
    SESSION_LIFETIME,
    _token_id,
    cookie_settings,
    create_session,
    delete_session,
    delete_user_sessions,
    hash_password,
    login_limiter,
    network_of,
    needs_rehash,
    normalize_email,
    password_problem,
    plain_email,
    session_for_token,
    verify_password,
)
from .tenancy import unscoped, use_workspace

# New workspaces per address, when sign-up is open: 5 an hour, 50 in total.
signup_limiter = LoginLimiter(window_seconds=60 * 60, max_per_email=50, max_per_client=5)
_SIGNUP_KEY = "signup"

# Wrong guesses of the current password when changing it, or the email address: 5 per person, 20 per address, per 15 minutes.
# Without it, someone at a computer that was left signed in could keep guessing.
current_password_limiter = LoginLimiter()

# Never says that an email has an account: whoever holds a link could be asking about anyone.
EMAIL_TAKEN = ("This email can't be used for a new account. If you already have an account, sign in instead. "
               "If not, try another email.")
TAKEN_WHEN_ADDING = "This email can't be used for a new account. Ask them for another one."

# Being refused is still a hint, so there are few tries: 3 an hour with one link (or by one
# owner), and 5 from one address. A new link doesn't give more of them from the same place.
taken_limiter = LoginLimiter(window_seconds=60 * 60, max_per_email=3, max_per_client=5)

# -----------------------------------------
# Dependencies
# -----------------------------------------

def _authenticated_user(
    db: Session = Depends(get_db),
    token: str | None = Cookie(default=None, alias=SESSION_COOKIE),
) -> models.User:
    with unscoped(db):  # who is this? Their workspace isn't known yet.
        session = session_for_token(db, token)
        user = db.get(models.User, session.user_id) if session else None

    if user is None or not user.is_active:
        raise HTTPException(401, "Not signed in")

    # Everything else in this request sees only the user's own workspace.
    use_workspace(db, user.workspace_id)
    # When this browser signed in, for the "new sign-in" reminder (reminders.py).
    db.info["signed_in_at"] = session.created_at
    return user


# A viewer looks, and changes nothing. That's decided here, before any route runs, so a new
# route is closed to them until it's listed. These are only about themselves: their own sign-in,
# reminders, guides, emails, watched addresses and "I think I got hacked", helping
# another home, and telling us something.
VIEWER_MAY_CHANGE = ("/auth", "/account", "/reminders", "/guides", "/helping", "/email", "/breach-watch", "/bad-day", "/feedback", "/usage",
                     "/admin")  # has a guard of its own, and nothing of this workspace
ONLY_LOOKS = "You can look at everything here, but not change it. Ask an owner if something should change."


def _only_about_themselves(request: Request) -> bool:
    path = request.scope["path"].removeprefix(request.scope.get("root_path", ""))
    return any(path == allowed or path.startswith(f"{allowed}/") for allowed in VIEWER_MAY_CHANGE)


def current_user(
    request: Request,
    user: models.User = Depends(_authenticated_user),
) -> models.User:
    """A signed-in user who does not owe a password change, and may do this."""
    if user.must_change_password:
        raise HTTPException(
            403,
            detail={
                "code": "password_change_required",
                "message": "Choose a new password before continuing.",
            },
        )

    if user.role == "viewer" and request.method not in ("GET", "HEAD") and not _only_about_themselves(request):
        raise HTTPException(403, ONLY_LOOKS)

    return user


def get_audit(
    request: Request,
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
) -> Audit:
    """Audit recorder for signed-in routes; the actor is the current user."""
    return Audit(db, user, *request_details(request))


def require_admin(user: models.User = Depends(current_user)) -> models.User:
    """The server's admin. Anyone else gets 404, so the admin pages don't advertise themselves."""
    if not user.is_admin:
        raise HTTPException(404, "Not Found")

    return user


def require_owner(user: models.User = Depends(current_user)) -> models.User:
    if user.role != "owner":
        raise HTTPException(403, "Only an owner can manage users")

    return user


# -----------------------------------------
# Helpers
# -----------------------------------------

def _clean_email(email: str) -> str:
    cleaned = normalize_email(email)

    # Lowercasing can make a few letters longer (İ), so check the length again.
    if not plain_email(cleaned) or len(cleaned) > 254:
        raise HTTPException(422, "Enter a valid email address, like name@example.com.")

    return cleaned


def _check_password(password: str, email: str | None = None) -> None:
    problem = password_problem(password, email)

    if problem:
        raise HTTPException(422, problem)

    # Last, so only a password that's otherwise fine goes to the outside check.
    if pwned_passwords.check(password) == "found":
        raise HTTPException(422, pwned_passwords.BREACHED_MESSAGE)


def _start_session(db: Session, request: Request, response: Response, user: models.User) -> str:
    token = create_session(db, user)
    user.last_login_at = models.utc_now()
    db.commit()

    response.set_cookie(
        value=token,
        max_age=int(SESSION_LIFETIME.total_seconds()),
        **cookie_settings(),
    )
    known_browsers.remember(request, response, user)
    return token


def _email_taken(db: Session, email: str) -> bool:
    # Emails are unique across all workspaces: one account is one workspace.
    with unscoped(db):
        return db.scalar(select(models.User.id).where(models.User.email == email)) is not None


def refuse_if_taken(db: Session, email: str, asking: str, client: str, taken: str = EMAIL_TAKEN) -> None:
    """Before making an account. `asking`: the link that's used, or the owner who's adding someone."""
    with taken_limiter.trying(asking, client) as attempt:
        if attempt.wait:  # also for an email that's free, so this says nothing either
            raise HTTPException(429, "Too many tries with emails that can't be used. Try again later.",
                                headers={"Retry-After": str(attempt.wait)})
        if _email_taken(db, email):
            attempt.wrong()
            raise HTTPException(409, taken)


def add_account(db: Session, user: models.User, taken: str = EMAIL_TAKEN) -> None:
    """Save a new account. 409 if someone else just got the same email.

    _email_taken looks first, but two people can both look before either
    saves. The database lets only one in, and this gives the other the usual
    message. Everything the other had begun is undone, so their link still works.
    """
    email = user.email
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        if _email_taken(db, email):
            raise HTTPException(409, taken) from None
        raise  # something else is wrong, so don't hide it


def _new_workspace(db: Session, profile: str, country: str | None = None) -> models.Workspace:
    """A workspace with its settings, which this session then belongs to."""
    workspace = models.Workspace()
    db.add(workspace)
    db.flush()
    use_workspace(db, workspace.id)
    db.add(models.WorkspaceSettings(profile=profile, country=country))
    return workspace


def _create_owner(db: Session, payload: schemas.SetupRequest, email: str) -> models.User:
    user = models.User(
        email=email,
        name=payload.name.strip(),
        password_hash=hash_password(payload.password),
        role="owner",
    )
    add_account(db, user)
    return user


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
    with unscoped(db):
        has_users = db.scalar(select(func.count()).select_from(models.User)) or 0
        session = session_for_token(db, token)
        user = db.get(models.User, session.user_id) if session else None

    signup_mode = signup_links.mode()
    return {
        "setup_required": has_users == 0,
        "signup_open": signup_mode == "open",
        "signup_mode": signup_mode,
        "demo": demo_on(),
        "reset_by_email": email_sender.delivery(),
        "user": user if user is not None and user.is_active else None,
    }


@router.post("/setup", response_model=schemas.MeRead, status_code=201)
def setup(
    payload: schemas.SetupRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    audit: Audit = Depends(request_audit),
):
    """Create the first account (an owner). Only works while there are no users.

    Data from before accounts existed is in this copy's only workspace, so the
    first owner joins it. Otherwise a new workspace is made.
    """
    def refuse_if_done():
        if db.scalar(select(func.count()).select_from(models.User)):
            raise HTTPException(409, "Setup is already complete. Sign in instead.")

    with unscoped(db):
        refuse_if_done()

    email = _clean_email(payload.email)
    _check_password(payload.password, email)

    # Again, now that nobody else can be doing this at the same moment.
    one_at_a_time(db, FIRST_ACCOUNT)
    with unscoped(db):
        refuse_if_done()
        existing = db.scalars(select(models.Workspace.id).limit(2)).all()

    if len(existing) == 1:
        use_workspace(db, existing[0])
        # Who this copy is for picks the checklist and wording (see workspace.py).
        settings = db.scalar(select(models.WorkspaceSettings))
        if settings is None:
            settings = models.WorkspaceSettings()
            db.add(settings)
        settings.profile = payload.profile
        settings.country = payload.country
    else:
        _new_workspace(db, payload.profile, payload.country)

    user = _create_owner(db, payload, email)

    audit.actor = user
    audit.log(
        "auth.setup",
        f"Created the first account ({email}) as owner, for "
        + ("personal use" if payload.profile == "personal" else "a business or team"),
        entity_type="user",
        entity_id=user.id,
    )
    login_events.record(db, request, "success", user)

    code = email_codes.start_confirming(db, user, _client_id(request))
    _start_session(db, request, response, user)
    db.refresh(user)
    email_codes.send(code)

    return user


@router.post("/signup", response_model=schemas.MeRead, status_code=201)
def signup(
    payload: schemas.SignupRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    audit: Audit = Depends(request_audit),
):
    """Create a new workspace with this person as its owner.

    Depends on SIGNUP_MODE (see signup_links.py): closed refuses everyone,
    invite needs a sign-up link from the admin, open lets anyone in.
    """
    mode = signup_links.mode()
    if mode == "closed":
        raise HTTPException(403, "Sign-up is closed on this Security Hub.")

    client = _client_id(request)
    wait = signup_limiter.retry_after(_SIGNUP_KEY, client)
    if wait:
        raise HTTPException(
            429, "Too many new accounts from here. Try again later.", headers={"Retry-After": str(wait)}
        )

    # A link is required in invite mode. In open mode one is optional, but if
    # it's given it must be valid, and it's used up.
    link = None
    if mode == "invite" or payload.signup_token:
        if mode == "invite" and not payload.signup_token:
            raise HTTPException(403, "Sign-up on this Security Hub needs a sign-up link from its admin.")
        link = signup_links.usable(db, request, payload.signup_token)

    email = _clean_email(payload.email)
    _check_password(payload.password, email)
    refuse_if_taken(db, email, f"link:{link.id}" if link is not None else f"open:{network_of(client)}", client)

    if link is not None:
        signup_links.claim(db, link)
    _new_workspace(db, payload.profile, payload.country)
    user = _create_owner(db, payload, email)
    if link is not None:
        db.execute(
            update(models.SignupLink)
            .where(models.SignupLink.id == link.id)
            .values(used_by_user_id=user.id)
            .execution_options(synchronize_session=False)
        )
    # Counted after success, so mistakes in the form don't use up the limit.
    signup_limiter.record_failure(_SIGNUP_KEY, client)

    audit.actor = user
    audit.log(
        "auth.signup",
        f"Signed up ({email}) as owner of a new workspace, for "
        + ("personal use" if payload.profile == "personal" else "a business or team")
        + (" with a sign-up link" if link is not None else ""),
        entity_type="user",
        entity_id=user.id,
    )
    login_events.record(db, request, "success", user)

    code = email_codes.start_confirming(db, user, client)
    _start_session(db, request, response, user)
    db.refresh(user)
    email_codes.send(code)

    if link is not None:
        # In the admin's own log: which link, never who used it or the token.
        signup_links.log_for_creator(
            db, link, "admin.signup_link_used",
            f"Sign-up link {signup_links.describe(link)} was used to create a new workspace",
            audit.ip_address, audit.user_agent,
        )

    return user


@router.post("/signup-links/check", response_model=schemas.SignupLinkPreview)
def check_signup_link(payload: schemas.SignupLinkToken, request: Request, db: Session = Depends(get_db)):
    """For whoever opens a sign-up link: is it still good, and until when? Changes nothing."""
    if signup_links.mode() == "closed":
        raise HTTPException(403, "Sign-up is closed on this Security Hub.")
    link = signup_links.usable(db, request, payload.token)
    return {"expires_at": link.expires_at}


@router.post("/login", response_model=schemas.MeRead | schemas.TwoStepRequired)
def login(
    payload: schemas.LoginRequest,
    request: Request,
    response: Response,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    audit: Audit = Depends(request_audit),
):
    email = normalize_email(payload.email)
    client = _client_id(request)

    # The try counts before the password is checked, so many at the same moment get no extra ones.
    with login_limiter.trying(email, client) as attempt:
        if not attempt.wait:
            with unscoped(db):  # sign-in is by email, across all workspaces
                user = db.scalar(select(models.User).where(models.User.email == email))
            # Always run a hash check so timing does not reveal whether the email exists.
            valid = verify_password(user.password_hash if user else None, payload.password)
            if not valid or user is None or not user.is_active:
                attempt.wrong()

    if wait := attempt.wait:
        with unscoped(db):
            locked = db.scalar(select(models.User).where(models.User.email == email))
        if locked is not None:
            use_workspace(db, locked.workspace_id)
        with unscoped(db) if locked is None else nullcontext():
            if login_events.record_rate_limited(db, request, locked):
                db.commit()
        minutes = max(1, round(wait / 60))
        raise HTTPException(
            429,
            f"Too many sign-in attempts. Try again in about {minutes} minute"
            f"{'' if minutes == 1 else 's'}.",
            headers={"Retry-After": str(wait)},
        )

    if user is not None:
        # Failed attempts on an account show in its own workspace's log.
        use_workspace(db, user.workspace_id)

    if attempt.was_wrong:
        # Blocked attempts (429 above) are not logged, so the rate limit also
        # caps how fast failures can add rows. An unknown email belongs to no
        # workspace, so that event is shown to no one and deleted after
        # UNKNOWN_ACCOUNT_RETENTION (login_events.py). What was typed is never
        # stored for it: people sometimes type their password into the email box.
        with unscoped(db) if user is None else nullcontext():
            if user is None:
                audit.log("auth.login_failed", "Failed sign-in with an email that has no account")
            else:
                audit.log(
                    "auth.login_failed",
                    f"Failed sign-in for {user.email}"
                    + (" (account deactivated)" if valid and not user.is_active else ""),
                    actor_email=user.email,
                )
            login_events.record(
                db,
                request,
                "unknown_account" if user is None
                else "deactivated" if valid and not user.is_active
                else "wrong_password",
                user,
            )
            db.commit()
        raise HTTPException(401, "Incorrect email or password.")

    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(payload.password)

    # For the leaked-password check after sign-in: only the hash's two
    # halves, made here; the password stays in this request. Skipped when a
    # new password is required anyway.
    parts = (
        pwned_passwords.hash_parts(payload.password)
        if pwned_passwords.enabled() and not user.must_change_password
        else None
    )

    if two_step.enabled(user):
        # Not signed in yet: a code finishes it (POST /auth/login/two-step).
        # The ticket goes in its own HttpOnly cookie, never in this body.
        db.commit()
        two_step.start_ticket(response, user, parts)
        return schemas.TwoStepRequired()

    _finish_sign_in(db, request, response, background_tasks, audit, user, parts)
    return schemas.MeRead.model_validate(user)


def _finish_sign_in(db, request, response, background_tasks, audit, user, parts, how: str | None = None) -> None:
    login_limiter.record_success(user.email)
    audit.actor = user
    audit.log(
        "auth.login",
        "Signed in with a recovery code" if how == "recovery"
        else "Signed in with a two-step code" if how == "app"
        else "Signed in",
        entity_type="user", entity_id=user.id,
    )
    login_events.record(db, request, "success", user, audit)

    token = _start_session(db, request, response, user)
    db.refresh(user)

    # Passwords set before the leaked-password check existed: checked after
    # the response is sent, so sign-in isn't slowed.
    if parts is not None and pwned_passwords.enabled():
        session_id = _token_id(token)
        pwned_passwords.start_sign_in_check(session_id)
        background_tasks.add_task(pwned_passwords.run_sign_in_check, session_id, parts)


@router.post("/login/two-step", response_model=schemas.MeRead)
def finish_two_step(
    payload: schemas.TwoStepCode,
    request: Request,
    response: Response,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    audit: Audit = Depends(request_audit),
    ticket_token: str | None = Cookie(default=None, alias=two_step.TICKET_COOKIE),
):
    """The second step: a code from the authenticator app, or a recovery code.

    Only the halfway ticket's cookie works here, and it works nowhere else.
    """
    pending = two_step.ticket(ticket_token)
    if pending is None:
        raise HTTPException(401, "Your sign-in timed out. Enter your email and password again.")

    with unscoped(db):
        user = db.get(models.User, pending.user_id)
    if (user is None or not user.is_active or not two_step.enabled(user)
            # Changed since then, however it was changed.
            or user.password_hash != pending.password_hash or user.email != pending.email):
        two_step.end_ticket(response, ticket_token)
        raise HTTPException(401, "Enter your email and password again.")
    use_workspace(db, user.workspace_id)

    how = None
    with two_step.wrong_code_limiter.trying(f"user:{user.id}") as attempt:
        if attempt.wait:
            raise HTTPException(429, two_step.TOO_MANY, headers={"Retry-After": str(attempt.wait)})
        # Taken before the code is checked, so many at the same moment get no more than 5.
        left = two_step.take_try(ticket_token)
        if left is not None:
            how = two_step.check_code(db, user, payload.code)
            if how is None:
                attempt.wrong()
    if left is None:
        raise HTTPException(401, "Too many wrong codes. Enter your email and password again.")
    if how is None:
        # The password was right and the code wasn't: someone may know it.
        # Recorded in sign-in history and the audit log; the bell tells the
        # person (reminders.py).
        audit.actor = user
        audit.log(
            "auth.two_step_failed",
            "Correct password, wrong two-step code"
            + ("" if left else f" ({two_step.TICKET_TRIES} wrong codes: sign-in stopped)"),
            entity_type="user", entity_id=user.id,
        )
        login_events.record(db, request, "wrong_code" if left else "code_locked", user)
        db.commit()
        if not left:
            raise HTTPException(401, "Too many wrong codes. Enter your email and password again.")
        raise HTTPException(400, f"{two_step.wrong_code(user)} {left} {'try' if left == 1 else 'tries'} left.")

    two_step.end_ticket(response, ticket_token)
    _finish_sign_in(db, request, response, background_tasks, audit, user, pending.parts, how)
    return user


@router.post("/logout", status_code=204)
def logout(
    response: Response,
    db: Session = Depends(get_db),
    token: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    audit: Audit = Depends(request_audit),
):
    with unscoped(db):
        session = session_for_token(db, token)
        user = db.get(models.User, session.user_id) if session else None

    if user is not None:
        use_workspace(db, user.workspace_id)
        audit.actor = user
        audit.log("auth.logout", "Signed out", entity_type="user", entity_id=user.id)

    delete_session(db, token)
    db.commit()
    response.delete_cookie(**cookie_settings())


@router.get("/me", response_model=schemas.MeRead)
def me(user: models.User = Depends(_authenticated_user)):
    return user


@router.patch("/me", response_model=schemas.MeRead)
def change_my_name(
    payload: schemas.NameUpdate,
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
    audit: Audit = Depends(get_audit),
):
    """Your own name, and nothing else about your account."""
    before = snapshot("user", user)
    rename(db, user, payload.name, audit)
    audit.updated("user", user, before)
    db.commit()
    db.refresh(user)
    return user


def rename(db: Session, user: models.User, name: str, audit: Audit) -> None:
    """Change someone's name, and the tasks that say it. The caller audits the account and commits.

    A task's owner is typed text that has to match the person's name. Left
    alone, their tasks would drop out of My tasks and their reminders. If two
    people share the old name, nobody can tell whose tasks they are, so those stay.
    """
    old = user.name.strip().lower()
    user.name = name
    others = db.scalars(select(models.User).where(models.User.id != user.id)).all()
    if any(old == other.name.strip().lower() for other in others):
        return
    for task in db.scalars(select(models.RemediationAction)).all():
        if (task.owner or "").strip().lower() == old and task.owner != name:
            before = snapshot("remediation", task)
            task.owner = name
            audit.updated("remediation", task, before)


def check_current_password(user: models.User, password: str, request: Request) -> None:
    """Before changing how someone signs in. Wrong guesses are limited."""
    key, client = f"user:{user.id}", network_of(_client_id(request))
    with current_password_limiter.trying(key, client) as attempt:
        if attempt.wait:
            raise HTTPException(429, "Too many wrong passwords. Try again later.", headers={"Retry-After": str(attempt.wait)})
        if not verify_password(user.password_hash, password):
            attempt.wrong()
            raise HTTPException(400, "Your current password is incorrect.")


@router.post("/change-password", response_model=schemas.MeRead)
def change_password(
    payload: schemas.ChangePasswordRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: models.User = Depends(_authenticated_user),
    token: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    audit: Audit = Depends(request_audit),
):
    """Works even when a password change is required. Signs out other sessions."""
    check_current_password(user, payload.current_password, request)

    if payload.new_password == payload.current_password:
        raise HTTPException(422, "Choose a password different from your current one.")

    _check_password(payload.new_password, user.email)
    # Two-step sign-in stays on; changing the password needs its code.
    two_step.confirm(db, user, payload.code)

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
    email_codes.forget(db, user.id)
    if token:
        pwned_passwords.forget_sign_in_check(_token_id(token))

    db.commit()
    db.refresh(user)
    email_codes.tell_password_changed(user)

    return user


@router.get("/password-warning", response_model=schemas.PasswordWarning)
def password_warning(
    user: models.User = Depends(_authenticated_user),
    token: str | None = Cookie(default=None, alias=SESSION_COOKIE),
):
    """Whether this sign-in's password is on the leaked-password list.

    found is null when it isn't known: not checked, still checking after a
    few seconds, the check was unavailable, or the server restarted since.
    """
    return {"found": pwned_passwords.sign_in_warning(_token_id(token) if token else None)}


@router.post("/password-warning/dismiss", status_code=204)
def dismiss_password_warning(
    user: models.User = Depends(_authenticated_user),
    token: str | None = Cookie(default=None, alias=SESSION_COOKIE),
):
    """Not now: hide the warning until the next sign-in."""
    pwned_passwords.dismiss_sign_in_warning(_token_id(token) if token else None)
    return Response(status_code=204)


# -----------------------------------------
# /users (owners only)
# -----------------------------------------

users_router = APIRouter(
    prefix="/users",
    tags=["users"],
    dependencies=[Depends(require_owner)],
)


def _hold_owners(db: Session, owner: models.User) -> None:
    """Let one request at a time change who owns this workspace, then look again.

    Without it, two owners removing each other at the same moment would each
    see the other as the owner who's left.
    """
    owner_id = owner.id
    one_at_a_time(db, WORKSPACE_OWNERS, owner.workspace_id)
    db.expire_all()
    owner = db.get(models.User, owner_id)
    if owner is None or not owner.is_active or owner.role != "owner":
        raise HTTPException(403, "Only an owner can manage users")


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
    request: Request,
    db: Session = Depends(get_db),
    audit: Audit = Depends(get_audit),
):
    """Add someone with a temporary password they must change at first sign-in."""
    email = _clean_email(payload.email)

    # Someone in this workspace is on the owner's own list, so that can be said.
    if db.scalar(select(models.User.id).where(models.User.email == email)) is not None:
        raise HTTPException(409, "Someone here already has this email.")
    refuse_if_taken(db, email, f"user:{audit.actor.id}", _client_id(request), TAKEN_WHEN_ADDING)

    _check_password(payload.temporary_password, email)

    user = models.User(
        email=email,
        name=payload.name.strip(),
        password_hash=hash_password(payload.temporary_password),
        role=payload.role,
        must_change_password=True,
    )
    add_account(db, user, TAKEN_WHEN_ADDING)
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
    _hold_owners(db, owner)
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

    if name := changes.pop("name", None):
        rename(db, user, name, audit)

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
    email_codes.forget(db, user.id)

    audit.log(
        "user.password_reset",
        f'Reset the password for "{user.email}" and ended their sessions',
        entity_type="user",
        entity_id=user.id,
    )

    db.commit()
    db.refresh(user)
    email_codes.tell_password_changed(user)

    return user


def remove_account(db: Session, user: models.User) -> None:
    """Delete one account from its workspace, keeping the workspace's history.

    Used when an owner removes someone, and when a member leaves. The caller
    audits it and commits.
    """
    # Keep their history: the email snapshot on each event still says who it was.
    db.execute(
        update(models.AuditEvent)
        .where(models.AuditEvent.actor_user_id == user.id)
        .values(actor_user_id=None)
    )

    delete_user_sessions(db, user.id)
    db.execute(delete(models.RecoveryCode).where(models.RecoveryCode.user_id == user.id))
    db.execute(delete(models.LoginEvent).where(models.LoginEvent.user_id == user.id))
    # Their phones and tablets stay listed, belonging to nobody.
    db.execute(
        update(models.MobileDevice)
        .where(models.MobileDevice.owner_user_id == user.id)
        .values(owner_user_id=None)
    )
    # No more emails, and their unsubscribe links stop mattering.
    db.execute(delete(models.EmailPreference).where(models.EmailPreference.user_id == user.id))
    # Their progress in "I think I got hacked".
    db.execute(delete(models.BadDay).where(models.BadDay.user_id == user.id))
    # Their dismissed and snoozed reminders.
    db.execute(delete(models.ReminderState).where(models.ReminderState.user_id == user.id))
    # Sign-up links they made or used stay listed, without them.
    db.execute(update(models.SignupLink).where(models.SignupLink.created_by_user_id == user.id).values(created_by_user_id=None))
    db.execute(update(models.SignupLink).where(models.SignupLink.used_by_user_id == user.id).values(used_by_user_id=None))
    # Feedback goes with the account that sent it.
    db.execute(delete(models.Feedback).where(models.Feedback.user_id == user.id))
    db.delete(user)


@users_router.delete("/{user_id}", status_code=204)
def delete_user(
    user_id: int,
    db: Session = Depends(get_db),
    owner: models.User = Depends(require_owner),
    audit: Audit = Depends(get_audit),
):
    _hold_owners(db, owner)
    user = _get_user(db, user_id)

    if user.id == owner.id:
        raise HTTPException(422, "You can't delete your own account.")

    if user.role == "owner" and user.is_active and _active_owner_count(db) <= 1:
        raise HTTPException(422, "There must be at least one active owner.")

    audit.deleted("user", user)
    remove_account(db, user)
    db.commit()
