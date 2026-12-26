"""Invite-only sign-up: SIGNUP_MODE, the admin's sign-up links, their audit
trail, and how they stay separate from workspace invites."""

import logging
from datetime import timedelta

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, update
from sqlalchemy.orm import sessionmaker

from app import auth, backup, invites, manage, models, signup_links, tenancy
from app.database import get_db
from app.main import app
from app.security import login_limiter
from tests.conftest import CSRF_HEADERS

PASSWORD = "a long and unusual passphrase"
ADMIN = {"name": "Admin Person", "email": "admin@example.com", "password": PASSWORD, "profile": "personal"}
LIMITERS = (login_limiter, auth.signup_limiter, signup_links.link_limiter, invites.invite_limiter)


def person(n: int, **extra) -> dict:
    return {"name": f"Friend {n}", "email": f"friend{n}@example.com", "password": PASSWORD, "profile": "personal", **extra}


@pytest.fixture
def server(tmp_path, monkeypatch):
    """A shared server in invite mode, on a database of its own, with its admin signed in."""
    path = tmp_path / "signup.db"
    backup.upgrade_file(path)
    engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})
    Session = sessionmaker(bind=engine, autoflush=False)

    def isolated_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    monkeypatch.setenv("SECURITY_HUB_HOSTED", "1")
    monkeypatch.setenv("SIGNUP_MODE", "invite")
    monkeypatch.setattr(manage, "SessionLocal", Session)
    app.dependency_overrides[get_db] = isolated_db
    for limiter in LIMITERS:
        limiter.reset()
    try:
        with TestClient(app, headers=CSRF_HEADERS) as admin:
            assert admin.post("/auth/setup", json=ADMIN).status_code == 201
            assert manage.set_admin(ADMIN["email"], True) == 0
            yield {"admin": admin, "Session": Session, "monkeypatch": monkeypatch}
    finally:
        app.dependency_overrides.pop(get_db, None)
        for limiter in LIMITERS:
            limiter.reset()
        engine.dispose()


def new_client():
    return TestClient(app, headers=CSRF_HEADERS)


def create_link(admin, label="Mum"):
    response = admin.post("/admin/signup-links", json={"label": label})
    assert response.status_code == 201, response.text
    return response.json()


def statuses(admin):
    return {link["label"]: link["status"] for link in admin.get("/admin/signup-links").json()["links"]}


def admin_events(admin):
    return [e for e in admin.get("/audit", params={"category": "admin"}).json()["items"]]


def age(server, link_id, days=15):
    with server["Session"]() as db:
        db.execute(update(models.SignupLink).where(models.SignupLink.id == link_id)
                   .values(expires_at=models.utc_now() - timedelta(days=days - 14)))
        db.commit()


# -----------------------------------------
# SIGNUP_MODE
# -----------------------------------------

@pytest.mark.parametrize("hosted, value, expected", [
    ("1", "invite", "invite"),
    ("1", "open", "open"),
    ("1", "closed", "closed"),
    ("1", " Invite ", "invite"),
    ("1", "", "closed"),          # missing: closed, never open
    ("1", "yes", "closed"),       # invalid: closed
    ("1", "opne", "closed"),
    ("", "", "closed"),           # a copy run locally: closed unless set
    ("", "invite", "invite"),     # ...and the same setting as a shared server when set
    ("", "opne", "closed"),
])
def test_mode_is_closed_unless_clearly_set(monkeypatch, hosted, value, expected):
    monkeypatch.setenv("SECURITY_HUB_HOSTED", hosted)
    monkeypatch.setenv("SIGNUP_MODE", value)
    assert signup_links.mode() == expected


def test_startup_warns_when_a_shared_server_is_closed_by_accident(monkeypatch):
    monkeypatch.setenv("SECURITY_HUB_HOSTED", "1")
    monkeypatch.delenv("SIGNUP_MODE", raising=False)
    assert "SIGNUP_MODE isn't set" in signup_links.startup_warning()
    monkeypatch.setenv("SIGNUP_MODE", "opne")
    assert 'SIGNUP_MODE="opne"' in signup_links.startup_warning()
    monkeypatch.setenv("SIGNUP_MODE", "closed")
    assert signup_links.startup_warning() is None  # closed on purpose
    monkeypatch.setenv("SECURITY_HUB_HOSTED", "")
    monkeypatch.delenv("SIGNUP_MODE")
    assert signup_links.startup_warning() is None  # a personal copy: closed is normal
    monkeypatch.setenv("SIGNUP_MODE", "opne")
    assert 'SIGNUP_MODE="opne"' in signup_links.startup_warning()  # a typo is worth a warning


def test_links_work_the_same_on_a_copy_run_locally(server):
    """With SIGNUP_MODE=invite, a local copy behaves like the shared server."""
    server["monkeypatch"].delenv("SECURITY_HUB_HOSTED")
    with new_client() as anon:
        assert anon.post("/auth/signup", json=person(20)).status_code == 403  # needs a link
    link = create_link(server["admin"])
    with new_client() as friend_client:
        assert friend_client.post("/auth/signup-links/check", json={"token": link["token"]}).status_code == 200
        joined = friend_client.post("/auth/signup", json=person(21, signup_token=link["token"]))
        assert joined.status_code == 201, joined.text
    assert statuses(server["admin"])["Mum"] == "used"
    server["monkeypatch"].delenv("SIGNUP_MODE")
    with new_client() as anon:
        assert anon.post("/auth/signup", json=person(22)).status_code == 403  # unset: closed


def test_closed_mode_blocks_every_sign_up(server):
    link = create_link(server["admin"])
    server["monkeypatch"].setenv("SIGNUP_MODE", "closed")
    with new_client() as visitor:
        assert visitor.get("/auth/status").json()["signup_mode"] == "closed"
        assert visitor.post("/auth/signup", json=person(1)).status_code == 403
        assert visitor.post("/auth/signup", json=person(1, signup_token=link["token"])).status_code == 403
        assert visitor.post("/auth/signup-links/check", json={"token": link["token"]}).status_code == 403
    assert statuses(server["admin"]) == {"Mum": "unused"}  # nothing was used up


def test_a_missing_setting_also_blocks_every_sign_up(server):
    link = create_link(server["admin"])
    server["monkeypatch"].delenv("SIGNUP_MODE")
    with new_client() as visitor:
        assert visitor.post("/auth/signup", json=person(1, signup_token=link["token"])).status_code == 403


def test_open_mode_needs_no_link_but_checks_one_if_given(server):
    server["monkeypatch"].setenv("SIGNUP_MODE", "open")
    with new_client() as visitor:
        assert visitor.get("/auth/status").json()["signup_open"] is True
        assert visitor.post("/auth/signup", json=person(1, signup_token="made-up")).status_code == 400
        assert visitor.post("/auth/signup", json=person(1)).status_code == 201


# -----------------------------------------
# Using a link
# -----------------------------------------

def test_invite_mode_needs_a_link_and_it_starts_a_new_workspace(server):
    admin = server["admin"]
    link = create_link(admin)
    assert link["status"] == "unused" and len(link["token"]) >= 40
    with new_client() as visitor:
        status = visitor.get("/auth/status").json()
        assert status["signup_mode"] == "invite" and status["signup_open"] is False
        refused = visitor.post("/auth/signup", json=person(1))
        assert refused.status_code == 403 and "sign-up link" in refused.json()["detail"]
        assert visitor.post("/auth/signup-links/check", json={"token": link["token"]}).status_code == 200
        created = visitor.post("/auth/signup", json=person(1, signup_token=link["token"]))
        assert created.status_code == 201, created.text
        assert created.json()["role"] == "owner" and created.json()["is_admin"] is False
        # Signed in, in a workspace of their own: none of the admin's data.
        assert visitor.get("/users").json()[0]["email"] == "friend1@example.com"
        assert len(visitor.get("/users").json()) == 1
    with server["Session"]() as db, tenancy.unscoped(db):
        workspaces = dict(db.execute(select(models.User.email, models.User.workspace_id)).all())
        link_row = db.get(models.SignupLink, link["id"])
        assert link_row.used_by_user_id is not None
    assert workspaces["friend1@example.com"] != workspaces[ADMIN["email"]]
    assert statuses(admin) == {"Mum": "used"}


def test_a_link_works_once(server):
    link = create_link(server["admin"])
    with new_client() as first, new_client() as second:
        assert first.post("/auth/signup", json=person(1, signup_token=link["token"])).status_code == 201
        reused = second.post("/auth/signup", json=person(2, signup_token=link["token"]))
        assert reused.status_code == 400 and "isn't valid" in reused.json()["detail"]
        assert second.post("/auth/signup-links/check", json={"token": link["token"]}).status_code == 400
    with server["Session"]() as db, tenancy.unscoped(db):
        assert db.scalar(select(models.User).where(models.User.email == "friend2@example.com")) is None


def test_two_people_using_one_link_at_the_same_moment(server):
    """Both pass the first check; only one may claim the link."""
    link = create_link(server["admin"])
    with server["Session"]() as first, server["Session"]() as second:
        mine = first.get(models.SignupLink, link["id"])
        theirs = second.get(models.SignupLink, link["id"])
        assert signup_links.status(mine) == signup_links.status(theirs) == "unused"
        signup_links.claim(first, mine)
        first.commit()
        with pytest.raises(HTTPException) as refused:
            signup_links.claim(second, theirs)
        assert refused.value.status_code == 400


def test_expired_links_are_refused(server):
    link = create_link(server["admin"])
    age(server, link["id"])
    with new_client() as visitor:
        assert visitor.post("/auth/signup-links/check", json={"token": link["token"]}).status_code == 400
        assert visitor.post("/auth/signup", json=person(1, signup_token=link["token"])).status_code == 400
    assert statuses(server["admin"]) == {"Mum": "expired"}


def test_cancelled_links_are_refused_and_only_unused_ones_can_be_cancelled(server):
    admin = server["admin"]
    keep, cancel = create_link(admin, "Keep"), create_link(admin, "Cancel")
    assert admin.delete(f"/admin/signup-links/{cancel['id']}").status_code == 204
    assert admin.delete(f"/admin/signup-links/{cancel['id']}").status_code == 409  # already cancelled
    with new_client() as visitor:
        assert visitor.post("/auth/signup", json=person(1, signup_token=cancel["token"])).status_code == 400
        assert visitor.post("/auth/signup", json=person(1, signup_token=keep["token"])).status_code == 201
    used = admin.delete(f"/admin/signup-links/{keep['id']}")
    assert used.status_code == 409 and "used" in used.json()["detail"]
    expired = create_link(admin, "Old")
    age(server, expired["id"])
    assert admin.delete(f"/admin/signup-links/{expired['id']}").status_code == 409
    assert admin.delete("/admin/signup-links/99999").status_code == 404
    assert statuses(admin) == {"Keep": "used", "Cancel": "cancelled", "Old": "expired"}


def test_the_list_never_shows_a_token(server):
    admin = server["admin"]
    link = create_link(admin)
    with server["Session"]() as db:
        token_hash = db.get(models.SignupLink, link["id"]).token_hash
    listed = admin.get("/admin/signup-links")
    assert link["token"] not in listed.text and token_hash not in listed.text
    assert set(listed.json()["links"][0]) == {"id", "label", "status", "created_at", "expires_at", "used_at", "cancelled_at"}
    assert listed.json()["mode"] == "invite" and listed.json()["warning"] is None


def test_only_the_admin_manages_links(server):
    link = create_link(server["admin"])
    with new_client() as friend:
        friend.post("/auth/signup", json=person(1, signup_token=link["token"]))
        assert friend.get("/admin/signup-links").status_code == 404
        assert friend.post("/admin/signup-links", json={}).status_code == 404
        assert friend.delete(f"/admin/signup-links/{link['id']}").status_code == 404
    with new_client() as anonymous:
        assert anonymous.post("/admin/signup-links", json={}).status_code == 401


# -----------------------------------------
# Audit and logs
# -----------------------------------------

def test_created_used_expired_and_cancelled_are_audited_once(server):
    admin = server["admin"]
    used, cancelled, expired = create_link(admin, "Used"), create_link(admin, "Cancelled"), create_link(admin, "Expired")
    with new_client() as friend:
        friend.post("/auth/signup", json=person(1, signup_token=used["token"]))
        assert [e["action"] for e in friend.get("/audit").json()["items"]][-1] == "auth.signup"
        assert "with a sign-up link" in friend.get("/audit").json()["items"][-1]["summary"]
    admin.delete(f"/admin/signup-links/{cancelled['id']}")
    age(server, expired["id"])
    admin.get("/admin/signup-links")
    admin.get("/admin/signup-links")  # noting expiry happens once
    with server["Session"]() as db:
        assert signup_links.log_expired(db) == 0  # the hourly job finds nothing left

    events = admin_events(admin)
    actions = sorted(e["action"] for e in events)
    assert actions == sorted([
        "admin.signup_link_created", "admin.signup_link_created", "admin.signup_link_created",
        "admin.signup_link_used", "admin.signup_link_cancelled", "admin.signup_link_expired",
    ])
    used_event = next(e for e in events if e["action"] == "admin.signup_link_used")
    assert '"Used"' in used_event["summary"] and "friend1" not in str(used_event)


def test_the_token_never_appears_in_logs(server, caplog, monkeypatch):
    # The tests' alembic.ini logging setup switches existing loggers off; turn
    # every one back on, so a token written to any log would be seen here.
    for logger in logging.Logger.manager.loggerDict.values():
        if isinstance(logger, logging.Logger):
            monkeypatch.setattr(logger, "disabled", False)
    admin = server["admin"]
    with caplog.at_level(logging.DEBUG):
        link = create_link(admin)
        token = link["token"]
        with new_client() as visitor:
            visitor.post("/auth/signup-links/check", json={"token": token})
            visitor.post("/auth/signup", json=person(1, signup_token=token))
            visitor.post("/auth/signup", json=person(2, signup_token=token))  # a refused reuse
        admin.delete(f"/admin/signup-links/{link['id']}")
        admin.get("/admin/signup-links")
    assert token not in caplog.text
    with server["Session"]() as db, tenancy.unscoped(db):
        for event in db.scalars(select(models.AuditEvent)).all():
            assert token not in f"{event.summary} {event.changes} {event.entity_id} {event.user_agent}"
        for sign_in in db.scalars(select(models.LoginEvent)).all():
            assert token not in str(vars(sign_in))


# -----------------------------------------
# Separate from workspace invites
# -----------------------------------------

def test_a_sign_up_link_cant_join_someone_elses_workspace(server):
    link = create_link(server["admin"])
    with new_client() as visitor:
        assert visitor.post("/invites/check", json={"token": link["token"]}).status_code == 400
        joined = visitor.post("/invites/accept", json={
            "token": link["token"], "name": "Sneaky", "email": "sneaky@example.com", "password": PASSWORD,
        })
        assert joined.status_code == 400
    with server["Session"]() as db, tenancy.unscoped(db):
        assert db.scalar(select(models.User).where(models.User.email == "sneaky@example.com")) is None
    assert statuses(server["admin"]) == {"Mum": "unused"}


def test_a_workspace_invite_cant_create_a_new_workspace(server):
    invite = server["admin"].post("/invites", json={"label": "Partner"}).json()
    with new_client() as visitor:
        assert visitor.post("/auth/signup-links/check", json={"token": invite["token"]}).status_code == 400
        assert visitor.post("/auth/signup", json=person(1, signup_token=invite["token"])).status_code == 400
    with server["Session"]() as db, tenancy.unscoped(db):
        assert db.scalar(select(models.User).where(models.User.email == "friend1@example.com")) is None
        assert len(db.scalars(select(models.Workspace)).all()) == 1


# -----------------------------------------
# Rate limits
# -----------------------------------------

def test_guessing_links_is_rate_limited(server):
    with new_client() as visitor:
        codes = [visitor.post("/auth/signup-links/check", json={"token": f"guess-{n}"}).status_code for n in range(11)]
        assert codes[:10] == [400] * 10 and codes[10] == 429
        # The real link doesn't help once the limit is reached.
        link = create_link(server["admin"])
        assert visitor.post("/auth/signup", json=person(1, signup_token=link["token"])).status_code == 429


def test_new_accounts_per_address_are_still_limited(server):
    admin = server["admin"]
    links = [create_link(admin, f"L{n}") for n in range(6)]
    codes = []
    for n, link in enumerate(links):
        with new_client() as visitor:
            codes.append(visitor.post("/auth/signup", json=person(n, signup_token=link["token"])).status_code)
    assert codes == [201] * 5 + [429]
    assert statuses(admin)["L5"] == "unused"  # a refused sign-up doesn't use up the link
