"""Invite links: an owner shares a one-time link, and the person who opens it joins."""

from datetime import timedelta

import pytest
from alembic import command
from sqlalchemy import select, update

from app import invites, models, tenancy
from app.database import SessionLocal
from app.security import login_limiter
from tests.conftest import TEST_OWNER, alembic_config, make_client, owner_db, sign_in_owner

NEWCOMER = {"name": "Sam Newcomer", "email": "Sam@Example.com", "password": "a long and unusual passphrase"}


@pytest.fixture
def owner(migrated_database):
    """An owner on a freshly wiped database, with no limits used up."""
    config = alembic_config()
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    login_limiter.reset()
    invites.invite_limiter.reset()
    with make_client() as client:
        yield sign_in_owner(client)
    invites.invite_limiter.reset()


def invite(owner, **body):
    response = owner.post("/invites", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def accept(token, **overrides):
    with make_client() as newcomer:
        response = newcomer.post("/invites/accept", json={"token": token, **NEWCOMER, **overrides})
        me = newcomer.get("/auth/me") if response.status_code == 201 else None
    return response, me


def check(token):
    with make_client() as anyone:
        return anyone.post("/invites/check", json={"token": token})


def set_invite(**values):
    with owner_db() as db:
        db.execute(update(models.Invite).values(**values))
        db.commit()


# -----------------------------------------
# The whole journey
# -----------------------------------------

def test_an_invite_link_brings_someone_into_the_workspace(owner):
    owner.patch("/workspace", json={"name": "Acme Ltd"})
    created = invite(owner, label="  Sam from accounts  ")
    assert created["role"] == "member"
    assert created["label"] == "Sam from accounts"
    assert created["created_by"] == TEST_OWNER["name"]

    listed = owner.get("/invites").json()
    assert [item["id"] for item in listed] == [created["id"]]
    assert "token" not in listed[0]

    preview = check(created["token"])
    assert preview.status_code == 200, preview.text
    assert preview.json() | {"expires_at": None} == {
        "workspace_name": "Acme Ltd", "profile": "business", "role": "member",
        "invited_by": TEST_OWNER["name"], "expires_at": None,
    }

    response, me = accept(created["token"])
    assert response.status_code == 201, response.text
    joined = response.json()
    assert joined["email"] == "sam@example.com" and joined["role"] == "member"
    assert joined["must_change_password"] is False
    # They're signed in straight away, in the owner's workspace.
    assert me.status_code == 200 and me.json()["id"] == joined["id"]
    assert "sam@example.com" in [u["email"] for u in owner.get("/users").json()]

    # The link is spent: it no longer shows, and can't be used again.
    assert owner.get("/invites").json() == []
    assert check(created["token"]).status_code == 400
    assert accept(created["token"], email="other@example.com")[0].status_code == 400


def test_an_owner_invite_makes_an_owner(owner):
    response, _ = accept(invite(owner, role="owner")["token"])
    assert response.status_code == 201 and response.json()["role"] == "owner"


def test_only_the_tokens_hash_is_stored_and_logged(owner):
    created = invite(owner, label="Sam")
    accept(created["token"])
    with owner_db() as db:
        stored = db.scalar(select(models.Invite))
        assert stored.token_hash != created["token"] and len(stored.token_hash) == 64
        assert stored.used_by_user_id is not None
    log = owner.get("/audit", params={"limit": 200}).text
    assert created["token"] not in log
    actions = [event["action"] for event in owner.get("/audit").json()["items"]]
    assert "user.invite" in actions and "user.invite_accept" in actions


# -----------------------------------------
# Links that don't work
# -----------------------------------------

def test_wrong_expired_and_cancelled_links_all_get_the_same_answer(owner):
    unknown = check("not-a-real-token")
    assert unknown.status_code == 400

    expired = invite(owner)
    set_invite(expires_at=models.utc_now() - timedelta(minutes=1))
    assert check(expired["token"]).json() == unknown.json()
    assert accept(expired["token"])[0].json() == unknown.json()

    cancelled = invite(owner)
    assert owner.delete(f"/invites/{cancelled['id']}").status_code == 204
    assert owner.delete(f"/invites/{cancelled['id']}").status_code == 404
    assert check(cancelled["token"]).json() == unknown.json()

    actions = [event["action"] for event in owner.get("/audit").json()["items"]]
    assert "user.invite_cancel" in actions


@pytest.mark.parametrize("change", [{"role": "member"}, {"is_active": False}])
def test_links_stop_working_when_their_owner_loses_owner_rights(owner, change):
    created = invite(owner)
    second = owner.post("/users", json={
        "name": "Second Owner", "email": "second@example.com", "role": "owner",
        "temporary_password": "temporary pass 123",
    }).json()
    with owner_db() as db:
        db.execute(update(models.Invite).values(created_by_user_id=second["id"]))
        db.commit()
    assert owner.patch(f"/users/{second['id']}", json=change).status_code == 200

    assert owner.get("/invites").json() == []
    assert check(created["token"]).status_code == 400


def test_a_taken_email_or_weak_password_leaves_the_link_usable(owner):
    created = invite(owner)
    taken, _ = accept(created["token"], email=TEST_OWNER["email"].upper())
    assert taken.status_code == 409
    weak, _ = accept(created["token"], password="short")
    assert weak.status_code == 422
    assert accept(created["token"])[0].status_code == 201


def test_wrong_links_are_rate_limited(owner):
    for _ in range(10):
        assert check("guess").status_code == 400
    assert check("guess").status_code == 429
    # A real link is refused too, while the limit lasts.
    assert check(invite(owner)["token"]).status_code == 429


def test_a_link_claimed_by_someone_else_at_the_same_moment_is_refused(owner, monkeypatch):
    """Two people accept together: the second sees the link as already used."""
    created = invite(owner)
    real = invites._usable_invite

    def checked_then_claimed_elsewhere(db, request, token):
        found = real(db, request, token)
        with SessionLocal() as other, tenancy.unscoped(other):
            other.execute(update(models.Invite).values(used_at=models.utc_now()))
            other.commit()
        return found

    monkeypatch.setattr(invites, "_usable_invite", checked_then_claimed_elsewhere)
    response, _ = accept(created["token"])
    assert response.status_code == 400
    assert "sam@example.com" not in [u["email"] for u in owner.get("/users").json()]


# -----------------------------------------
# Who can do what
# -----------------------------------------

def test_only_owners_manage_invites(owner):
    created = invite(owner, role="owner")
    member, _ = accept(invite(owner)["token"])
    with make_client() as as_member:
        as_member.post("/auth/login", json={"email": NEWCOMER["email"], "password": NEWCOMER["password"]})
        assert as_member.get("/invites").status_code == 403
        assert as_member.post("/invites", json={}).status_code == 403
        assert as_member.delete(f"/invites/{created['id']}").status_code == 403
    with make_client() as anonymous:
        assert anonymous.get("/invites").status_code == 401
        assert anonymous.post("/invites", json={}).status_code == 401


def test_open_invites_are_capped(owner, monkeypatch):
    monkeypatch.setattr(invites, "MAX_PENDING", 2)
    invite(owner)
    invite(owner)
    assert owner.post("/invites", json={}).status_code == 422
    # Cancelling one makes room again.
    first = owner.get("/invites").json()[0]
    owner.delete(f"/invites/{first['id']}")
    invite(owner)
