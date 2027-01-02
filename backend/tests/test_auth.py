from datetime import timedelta

import pytest
from sqlalchemy import select

from app import models
from app.database import SessionLocal
from app.security import login_limiter
from tests.conftest import TEST_OWNER, make_client, owner_db, sign_in_owner, wipe_database

MEMBER = {
    "name": "Sam Member",
    "email": "Sam@Example.com",
    "temporary_password": "temporary pass 123",
}


@pytest.fixture
def empty_database(migrated_database):
    """Wipe the test database so setup can be exercised from scratch."""
    wipe_database()
    login_limiter.reset()
    yield
    login_limiter.reset()


@pytest.fixture
def owner(empty_database):
    with make_client() as client:
        yield sign_in_owner(client)


def add_member(owner, **overrides):
    response = owner.post("/users", json={**MEMBER, **overrides})
    assert response.status_code == 201, response.text
    return response.json()


def login(client, email, password):
    return client.post("/auth/login", json={"email": email, "password": password})


# -----------------------------------------
# Protection
# -----------------------------------------

def test_routes_require_sign_in(empty_database):
    with make_client() as anonymous:
        assert anonymous.get("/health").status_code == 200
        for path in ["/assets", "/assessments", "/risks", "/remediation", "/dashboard", "/users"]:
            assert anonymous.get(path).status_code == 401, path
        assert anonymous.post("/risks", json={"title": "x", "description": "y"}).status_code == 401


def test_state_changes_require_csrf_header(owner):
    from fastapi.testclient import TestClient
    from app.main import app

    no_header = TestClient(app, cookies=owner.cookies)
    assert no_header.post("/risks", json={"title": "x", "description": "y"}).status_code == 403
    assert no_header.post("/auth/login", json={"email": "a@b.co", "password": "x"}).status_code == 403
    # Reads do not need it.
    assert no_header.get("/risks").status_code == 200


# -----------------------------------------
# Setup, sign-in, sign-out
# -----------------------------------------

def test_first_run_setup(empty_database):
    with make_client() as client:
        status = client.get("/auth/status").json()
        assert status == {"setup_required": True, "signup_open": False, "signup_mode": "closed", "user": None,
                          "reset_by_email": "unavailable", "demo": False}  # email is off in the tests

        weak = client.post("/auth/setup", json={**TEST_OWNER, "password": "short"})
        assert weak.status_code == 422
        bad_email = client.post("/auth/setup", json={**TEST_OWNER, "email": "not-an-email"})
        assert bad_email.status_code == 422

        created = client.post("/auth/setup", json={**TEST_OWNER, "email": " Owner@Example.COM "})
        assert created.status_code == 201
        body = created.json()
        assert body["role"] == "owner"
        assert body["email"] == "owner@example.com"
        assert "password_hash" not in body

        cookie = created.headers["set-cookie"].lower()
        assert "httponly" in cookie and "samesite=lax" in cookie

        status = client.get("/auth/status").json()
        assert status["setup_required"] is False
        assert status["user"]["email"] == "owner@example.com"
        assert client.get("/assets").status_code == 200

    with make_client() as other:
        again = other.post("/auth/setup", json={**TEST_OWNER, "email": "second@example.com"})
        assert again.status_code == 409


def test_password_is_hashed(owner):
    with owner_db() as db:
        user = db.scalar(select(models.User))
        assert user.password_hash.startswith("$argon2id$")
        assert TEST_OWNER["password"] not in user.password_hash


def test_login_and_logout(owner):
    with make_client() as client:
        wrong = login(client, TEST_OWNER["email"], "wrong password here")
        unknown = login(client, "nobody@example.com", "wrong password here")
        assert wrong.status_code == unknown.status_code == 401
        assert wrong.json() == unknown.json()

        ok = login(client, "  OWNER@example.com", TEST_OWNER["password"])
        assert ok.status_code == 200
        assert ok.json()["last_login_at"] is not None
        assert client.get("/risks").status_code == 200

        assert client.post("/auth/logout").status_code == 204
        assert client.get("/risks").status_code == 401
        assert client.get("/auth/status").json()["user"] is None


def test_login_rate_limit(owner):
    with make_client() as client:
        for _ in range(5):
            assert login(client, TEST_OWNER["email"], "wrong password here").status_code == 401

        blocked = login(client, TEST_OWNER["email"], TEST_OWNER["password"])
        assert blocked.status_code == 429
        assert int(blocked.headers["retry-after"]) > 0


def test_expired_session_is_rejected(owner):
    with SessionLocal() as db:
        for session in db.scalars(select(models.UserSession)):
            session.expires_at = models.utc_now() - timedelta(minutes=1)
        db.commit()

    assert owner.get("/risks").status_code == 401

    with SessionLocal() as db:
        assert db.scalars(select(models.UserSession)).first() is None


# -----------------------------------------
# Users and passwords
# -----------------------------------------

def test_member_must_change_temporary_password(owner):
    member = add_member(owner)
    assert member["email"] == "sam@example.com"
    assert member["must_change_password"] is True

    assert owner.post("/users", json=MEMBER).status_code == 409

    with make_client() as client:
        assert login(client, MEMBER["email"], MEMBER["temporary_password"]).status_code == 200

        blocked = client.get("/assets")
        assert blocked.status_code == 403
        assert blocked.json()["detail"]["code"] == "password_change_required"
        assert client.get("/auth/me").status_code == 200

        bad = client.post("/auth/change-password", json={
            "current_password": "not the password",
            "new_password": "a brand new password",
        })
        assert bad.status_code == 400

        same = client.post("/auth/change-password", json={
            "current_password": MEMBER["temporary_password"],
            "new_password": MEMBER["temporary_password"],
        })
        assert same.status_code == 422

        changed = client.post("/auth/change-password", json={
            "current_password": MEMBER["temporary_password"],
            "new_password": "a brand new password",
        })
        assert changed.status_code == 200
        assert changed.json()["must_change_password"] is False
        assert client.get("/assets").status_code == 200

        # Members cannot manage users.
        assert client.get("/users").status_code == 403


def test_change_password_signs_out_other_sessions(owner):
    with make_client() as laptop, make_client() as phone:
        login(laptop, TEST_OWNER["email"], TEST_OWNER["password"])
        login(phone, TEST_OWNER["email"], TEST_OWNER["password"])

        changed = laptop.post("/auth/change-password", json={
            "current_password": TEST_OWNER["password"],
            "new_password": "an even longer new passphrase",
        })
        assert changed.status_code == 200

        assert laptop.get("/risks").status_code == 200
        assert phone.get("/risks").status_code == 401
        assert owner.get("/risks").status_code == 401


def test_owner_safeguards(owner):
    me = owner.get("/auth/me").json()

    assert owner.patch(f"/users/{me['id']}", json={"role": "member"}).status_code == 422
    assert owner.patch(f"/users/{me['id']}", json={"is_active": False}).status_code == 422
    assert owner.delete(f"/users/{me['id']}").status_code == 422
    assert owner.post(
        f"/users/{me['id']}/reset-password", json={"temporary_password": "x" * 12}
    ).status_code == 422

    # Renaming yourself is fine.
    renamed = owner.patch(f"/users/{me['id']}", json={"name": "Renamed Owner"})
    assert renamed.status_code == 200
    assert renamed.json()["name"] == "Renamed Owner"


def test_people_can_change_their_own_name_and_only_that(owner):
    member = add_member(owner)
    owner_id = owner.get("/auth/me").json()["id"]
    with make_client() as client:
        login(client, MEMBER["email"], MEMBER["temporary_password"])
        # Not before replacing the temporary password.
        assert client.patch("/auth/me", json={"name": "Too Soon"}).status_code == 403
        client.post("/auth/change-password", json={
            "current_password": MEMBER["temporary_password"], "new_password": "member chosen password"})

        changed = client.patch("/auth/me", json={"name": "  Sam New  "})
        assert changed.status_code == 200, changed.text
        assert changed.json()["name"] == client.get("/auth/me").json()["name"] == "Sam New"

        for refused in ({"name": "   "}, {"name": ""}, {"name": "x" * 121}, {"name": None}, {},
                        {"name": "Sam", "role": "owner"}, {"name": "Sam", "email": "other@example.com"}):
            assert client.patch("/auth/me", json=refused).status_code == 422, refused
        assert client.get("/auth/me").json()["role"] == "member"
        # Nobody but an owner can rename someone else.
        assert client.patch(f"/users/{owner_id}", json={"name": "Not You"}).status_code == 403

    with make_client() as anonymous:
        assert anonymous.patch("/auth/me", json={"name": "Nobody"}).status_code == 401

    # The audit log shows who did it, and the old name.
    event = next(e for e in owner.get("/audit").json()["items"] if e["action"] == "user.update")
    assert event["actor_email"] == member["email"]
    assert event["changes"] == {"name": ["Sam Member", "Sam New"]}


@pytest.mark.parametrize("by", ["themselves", "an owner"])
def test_a_new_name_keeps_the_persons_tasks(owner, by):
    me = owner.get("/auth/me").json()

    def task(who):
        return owner.post("/remediation", json={"title": f"For {who}", "owner": who}).json()["id"]

    mine, by_email, someone_else = task(f" {me['name'].upper()} "), task(me["email"]), task("Alex")

    def change(name):
        path = "/auth/me" if by == "themselves" else f"/users/{me['id']}"
        assert owner.patch(path, json={"name": name}).status_code == 200

    def owners():
        found = {item["id"]: item["owner"] for item in owner.get("/remediation").json()}
        return [found[mine], found[by_email], found[someone_else]]

    change("New Name")
    assert owners() == ["New Name", me["email"], "Alex"]
    assert any(e["action"] == "remediation.update" and "owner" in (e["changes"] or {})
               for e in owner.get("/audit").json()["items"])

    # Two people with the same name: whose tasks they are is a guess, so they stay.
    add_member(owner, name="new name")
    change("Third Name")
    assert owners() == ["New Name", me["email"], "Alex"]


def test_a_name_cant_be_only_spaces(owner):
    member = add_member(owner)
    assert owner.patch(f"/users/{member['id']}", json={"name": "   "}).status_code == 422
    assert owner.patch(f"/users/{member['id']}", json={"name": " Kim "}).json()["name"] == "Kim"


def test_deactivate_and_reset_member(owner):
    member = add_member(owner)

    with make_client() as client:
        login(client, MEMBER["email"], MEMBER["temporary_password"])
        client.post("/auth/change-password", json={
            "current_password": MEMBER["temporary_password"],
            "new_password": "member chosen password",
        })
        assert client.get("/risks").status_code == 200

        # Deactivating ends their sessions and blocks sign-in.
        assert owner.patch(f"/users/{member['id']}", json={"is_active": False}).status_code == 200
        assert client.get("/risks").status_code == 401
        assert login(client, MEMBER["email"], "member chosen password").status_code == 401

        # Reactivate, then reset: old sessions end and a change is required again.
        owner.patch(f"/users/{member['id']}", json={"is_active": True})
        assert login(client, MEMBER["email"], "member chosen password").status_code == 200

        reset = owner.post(
            f"/users/{member['id']}/reset-password",
            json={"temporary_password": "fresh temporary pw"},
        )
        assert reset.status_code == 200
        assert reset.json()["must_change_password"] is True
        assert client.get("/auth/me").status_code == 401
        assert login(client, MEMBER["email"], "fresh temporary pw").status_code == 200

    # A second owner can be demoted; then the last owner is protected.
    second = add_member(owner, email="second@example.com", role="owner")
    assert owner.patch(f"/users/{second['id']}", json={"role": "member"}).status_code == 200
    assert owner.delete(f"/users/{second['id']}").status_code == 204
    assert owner.delete(f"/users/{member['id']}").status_code == 204
    assert [u["email"] for u in owner.get("/users").json()] == [TEST_OWNER["email"]]


def test_cli_reset_password(owner, monkeypatch, capsys):
    from app import manage

    passwords = iter(["recovered password 1", "recovered password 1"])
    monkeypatch.setattr(manage.getpass, "getpass", lambda prompt="": next(passwords))

    assert manage.main(["reset-password", "OWNER@example.com"]) == 0
    assert "Password updated" in capsys.readouterr().out

    # The existing session was ended; the new password works.
    assert owner.get("/risks").status_code == 401
    with make_client() as client:
        assert login(client, TEST_OWNER["email"], "recovered password 1").status_code == 200

    assert manage.main(["reset-password", "missing@example.com"]) == 1

    # Put the owner's password back for the test modules that run after this one.
    passwords = iter([TEST_OWNER["password"], TEST_OWNER["password"]])
    assert manage.main(["reset-password", TEST_OWNER["email"]]) == 0


@pytest.mark.parametrize("deactivated", [True, False])
def test_cli_reset_password_says_when_it_reactivates_the_account(owner, monkeypatch, capsys, deactivated):
    from app import manage

    person = owner.post("/users", json={"name": "Dee", "email": "dee@example.com", "role": "member",
                                        "temporary_password": "temporary password 1"}).json()
    if deactivated:
        assert owner.patch(f"/users/{person['id']}", json={"is_active": False}).status_code == 200
    asked = []

    def answer(prompt=""):
        asked.append(capsys.readouterr().out)  # what it had said by then
        return "recovered password 2"

    monkeypatch.setattr(manage.getpass, "getpass", answer)
    assert manage.main(["reset-password", "dee@example.com"]) == 0
    said = capsys.readouterr().out
    entry = next(e for e in owner.get("/audit").json()["items"] if e["action"] == "user.password_reset")
    owner.delete(f"/users/{person['id']}")

    assert ("This account is deactivated" in asked[0]) is deactivated  # before the password is asked for
    assert ("active again" in said) is deactivated
    assert ("reactivated the account" in entry["summary"]) is deactivated


def test_the_app_hashes_passwords_at_full_cost():
    """The tests use a cheap hash (conftest.py), so check the app's own code in a fresh copy."""
    import importlib.util

    from argon2.profiles import RFC_9106_LOW_MEMORY as recommended

    from app import security

    spec = importlib.util.spec_from_file_location("app.security_as_shipped", security.__file__)
    shipped = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(shipped)

    assert shipped._hasher.time_cost >= recommended.time_cost
    assert shipped._hasher.memory_cost >= recommended.memory_cost
    assert shipped.hash_password("correct horse battery staple").startswith(
        f"$argon2id$v=19$m={shipped._hasher.memory_cost},t={shipped._hasher.time_cost},"
    )
