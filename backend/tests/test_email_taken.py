"""Signing up with an email that has an account: nothing says so, and there are few tries."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app import auth, invites, models, signup_links, tenancy
from app.database import get_db
from app.main import app
from app.security import login_limiter
from tests.conftest import CSRF_HEADERS
from tests.databases import new_database

PASSWORD = "a long and unusual passphrase"
TAKEN = "other@example.com"  # someone in another workspace
LIMITERS = (login_limiter, auth.signup_limiter, auth.taken_limiter, signup_links.link_limiter, invites.invite_limiter)


def new_client(**options):
    return TestClient(app, headers=CSRF_HEADERS, **options)


def person(email, **more):
    return {"name": "Made Up", "email": email, "password": PASSWORD, **more}


@pytest.fixture
def server(monkeypatch):
    """A shared server with two workspaces: Olive's (the admin), and someone else's."""
    Session = sessionmaker(bind=new_database(), autoflush=False)

    def isolated_db():
        with Session() as db:
            yield db

    for limiter in LIMITERS:
        limiter.reset()
    monkeypatch.setitem(app.dependency_overrides, get_db, isolated_db)
    monkeypatch.setenv("SIGNUP_MODE", "open")
    olive = new_client()
    assert olive.post("/auth/setup", json=person("olive@example.com", profile="business")).status_code == 201
    assert new_client().post("/auth/signup", json=person(TAKEN, profile="personal")).status_code == 201
    with Session() as db, tenancy.unscoped(db):
        db.query(models.User).filter_by(email="olive@example.com").update({"is_admin": True})
        db.commit()
    for limiter in LIMITERS:
        limiter.reset()
    yield olive
    for limiter in LIMITERS:
        limiter.reset()


def by_sign_up(olive):
    return lambda email: new_client().post("/auth/signup", json=person(email, profile="personal"))


def by_link(olive):
    token = olive.post("/admin/signup-links", json={}).json()["token"]
    return lambda email: new_client().post("/auth/signup", json=person(email, profile="personal", signup_token=token))


def by_invite(olive):
    token = olive.post("/invites", json={}).json()["token"]
    return lambda email: new_client().post("/invites/accept", json=person(email, token=token))


def by_adding(olive):
    return lambda email: olive.post("/users", json={
        "name": "Made Up", "email": email, "temporary_password": "temporary pass 123", "role": "member"})


WAYS = pytest.mark.parametrize("way", [by_sign_up, by_link, by_invite, by_adding])


@WAYS
def test_nothing_says_that_the_email_has_an_account(server, way):
    answer = way(server)(TAKEN.upper())
    assert answer.status_code == 409
    said = answer.json()["detail"].lower()
    assert "can't be used" in said
    for hint in ("exist", "taken", "already has", "in use", "registered", TAKEN):
        assert hint not in said


@WAYS
def test_three_tries_and_then_free_emails_wait_too(server, way):
    ask = way(server)
    assert [ask(TAKEN).status_code for _ in range(4)] == [409, 409, 409, 429]
    # The same answer for an email nobody has: otherwise the wait would only be a detour.
    free = ask("nobody@example.com")
    assert free.status_code == 429 and int(free.headers["retry-after"]) > 0
    assert free.json() == ask(TAKEN).json()


def test_a_new_link_gives_no_more_than_five_from_one_place(server):
    codes = []
    for _ in range(3):
        ask = by_invite(server)
        codes += [ask(TAKEN).status_code for _ in range(2)]
    assert codes == [409] * 5 + [429]


@WAYS
def test_mistakes_dont_use_up_a_link(server, way):
    ask = way(server)
    assert ask(TAKEN).status_code == 409
    assert ask("nobody@example.com").status_code == 201


def test_an_owner_is_told_about_their_own_people(server):
    add = by_adding(server)
    for _ in range(5):  # not counted: everyone here is on the owner's list
        answer = add("olive@example.com")
        assert answer.status_code == 409 and answer.json()["detail"] == "Someone here already has this email."
    assert add("sam@example.com").status_code == 201
