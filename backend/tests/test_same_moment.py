"""Two or more people doing the same one-time thing at the same moment: only one succeeds.

Each request runs in its own thread with its own database connection. To make
them truly overlap, every request is held just before the write that matters
until the others get there too (or, if the app makes them wait their turn,
until PAUSE has passed). Without the app's protection they all get through.
"""

import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app import auth, devices, invites, models, signup_links, tenancy, two_step, two_step_api
from app.database import get_db
from app.main import app
from app.security import login_limiter
from tests.conftest import CSRF_HEADERS
from tests.databases import new_database
from tests.test_devices import REPORT

PEOPLE = 4
PAUSE = 1.0  # seconds
PASSWORD = "a long and unusual passphrase"
OLIVE = {"name": "Olive", "email": "olive@example.com", "password": PASSWORD, "profile": "business"}
LIMITERS = (login_limiter, auth.signup_limiter, signup_links.link_limiter, invites.invite_limiter,
            two_step_api.password_limiter, devices.pairing_limiter)


def browser():
    return TestClient(app, headers=CSRF_HEADERS)


class Server:
    def __init__(self, engine):
        self.engine = engine
        self.Session = sessionmaker(bind=engine, autoflush=False)
        self.step = 1_000_000

    def get_db(self):
        db = self.Session()
        try:
            yield db
        finally:
            db.close()

    @contextmanager
    def read(self):
        with self.Session() as db, tenancy.unscoped(db):
            yield db

    def count(self, model, *where):
        with self.read() as db:
            return db.scalar(select(func.count()).select_from(model).where(*where))

    def secret(self, email):
        with self.read() as db:
            return db.scalar(select(models.User.two_step_secret).where(models.User.email == email))

    def code(self, email):
        return two_step.code_at(self.secret(email), self.step)

    def together(self, write, requests):
        """Send the requests at once, meeting just before their first `write` statement."""
        meeting = threading.Barrier(len(requests))
        arrived, lock, met = set(), threading.Lock(), []

        def hold(connection, _cursor, statement, *_rest):
            if not statement.startswith(write):
                return
            with lock:
                me = id(connection.connection.dbapi_connection)
                if me in arrived:
                    return
                arrived.add(me)
            try:
                meeting.wait(PAUSE)
                met.append(me)
            except threading.BrokenBarrierError:
                pass  # the others are waiting their turn, or have been refused

        event.listen(self.engine, "before_cursor_execute", hold)
        try:
            with ThreadPoolExecutor(len(requests)) as pool:
                answers = [f.result(timeout=60) for f in [pool.submit(request) for request in requests]]
        finally:
            event.remove(self.engine, "before_cursor_execute", hold)
        assert arrived, f"no request reached {write!r}, so this tested nothing"
        return sorted(answer.status_code for answer in answers)


@pytest.fixture
def server(monkeypatch):
    engine = new_database()
    here = Server(engine)
    monkeypatch.setenv("SECURITY_HUB_HOSTED", "1")
    monkeypatch.setenv("SIGNUP_MODE", "invite")
    monkeypatch.setattr(two_step, "current_step", lambda now=None: here.step)
    app.dependency_overrides[get_db] = here.get_db
    for limiter in LIMITERS:
        limiter.reset()
    two_step.reset()
    yield here
    app.dependency_overrides.pop(get_db, None)
    for limiter in LIMITERS:
        limiter.reset()
    two_step.reset()
    engine.dispose()


@pytest.fixture
def olive(server):
    client = browser()
    assert client.post("/auth/setup", json=OLIVE).status_code == 201
    return client


def person(n):
    return {"name": f"Person {n}", "email": f"person{n}@example.com", "password": PASSWORD}


def test_first_time_setup(server):
    clients = [browser() for _ in range(PEOPLE)]
    answers = server.together("INSERT INTO workspaces", [
        lambda n=n, c=c: c.post("/auth/setup", json={**person(n), "profile": "personal"}) for n, c in enumerate(clients)
    ])
    assert answers == [201] + [409] * (PEOPLE - 1)
    assert server.count(models.User) == server.count(models.Workspace) == 1


def test_a_pairing_code(server, olive):
    code = olive.post("/devices/pairing-codes").json()["code"]
    answers = server.together("UPDATE device_pairing_codes", [
        lambda c=browser(): c.post("/devices/pair", json={"code": code, "report": REPORT}) for _ in range(PEOPLE)
    ])
    assert answers == [201] + [400] * (PEOPLE - 1)
    assert server.count(models.Device) == server.count(models.DeviceReport) == 1


def test_an_invite(server, olive):
    token = olive.post("/invites", json={}).json()["token"]
    answers = server.together("UPDATE invites", [
        lambda n=n, c=browser(): c.post("/invites/accept", json={**person(n), "token": token}) for n in range(PEOPLE)
    ])
    assert answers == [201] + [400] * (PEOPLE - 1)
    assert server.count(models.User) == 2


def test_a_signup_link(server, olive):
    with server.read() as db:
        db.scalar(select(models.User)).is_admin = True
        db.commit()
    link = olive.post("/admin/signup-links", json={}).json()
    token = link.get("token") or link["url"].split("=")[-1]
    answers = server.together("UPDATE signup_links", [
        lambda n=n, c=browser(): c.post("/auth/signup", json={**person(n), "profile": "personal", "signup_token": token})
        for n in range(PEOPLE)
    ])
    assert answers == [201] + [400] * (PEOPLE - 1)
    assert server.count(models.Workspace) == 2


# -----------------------------------------
# The same email, twice at once
# -----------------------------------------

TAKEN = "An account with that email already exists. Sign in instead."
SAME = "sam@example.com"


def together_with_answers(server, requests):
    """server.together, meeting before the account is saved, and what each was told."""
    told = []

    def noting(request):
        answer = request()
        told.append(answer.json())
        return answer

    codes = server.together("INSERT INTO users", [lambda r=r: noting(r) for r in requests])
    return codes, [body["detail"] for body in told if "detail" in body]


def same_email(n):
    # Typed differently, but the same address.
    return {**person(n), "email": [SAME, "SAM@example.com", " Sam@Example.com ", SAME][n]}


def signup_link(olive):
    return olive.post("/admin/signup-links", json={}).json()["token"]


@pytest.fixture
def admin(server, olive):
    with server.read() as db:
        db.scalar(select(models.User)).is_admin = True
        db.commit()
    return olive


def test_the_same_email_with_open_sign_up(server, olive, monkeypatch):
    monkeypatch.setenv("SIGNUP_MODE", "open")
    clients = [browser() for _ in range(PEOPLE)]
    codes, told = together_with_answers(server, [
        lambda n=n, c=c: c.post("/auth/signup", json={**same_email(n), "profile": "personal"}) for n, c in enumerate(clients)
    ])
    assert codes == [201] + [409] * (PEOPLE - 1)
    assert told == [TAKEN] * (PEOPLE - 1)

    # One account, and nothing half-made left behind by the others.
    assert server.count(models.User, models.User.email == SAME) == 1
    assert server.count(models.Workspace) == server.count(models.WorkspaceSettings) == 2  # Olive's and Sam's
    assert server.count(models.AuditEvent, models.AuditEvent.action == "auth.signup") == 1
    assert server.count(models.LoginEvent, models.LoginEvent.outcome == "success") == 2
    signed_in = [c.get("/auth/status").json()["user"] for c in clients]
    assert [user["email"] for user in signed_in if user] == [SAME]


def test_the_same_email_with_two_sign_up_links(server, admin):
    links = [signup_link(admin), signup_link(admin)]
    codes, told = together_with_answers(server, [
        lambda n=n, link=link, c=browser(): c.post(
            "/auth/signup", json={**same_email(n), "profile": "personal", "signup_token": link})
        for n, link in enumerate(links)
    ])
    assert codes == [201, 409] and told == [TAKEN]
    assert server.count(models.User, models.User.email == SAME) == 1

    # The link that wasn't needed still works, for a different email.
    assert server.count(models.SignupLink, models.SignupLink.used_at.is_(None)) == 1
    again = [browser().post("/auth/signup", json={**person(9), "profile": "personal", "signup_token": link}).status_code
             for link in links]
    assert sorted(again) == [201, 400]


def test_the_same_email_with_two_invites(server, olive):
    tokens = [olive.post("/invites", json={}).json()["token"] for _ in range(2)]
    codes, told = together_with_answers(server, [
        lambda n=n, token=token, c=browser(): c.post("/invites/accept", json={**same_email(n), "token": token})
        for n, token in enumerate(tokens)
    ])
    assert codes == [201, 409] and told == [TAKEN]
    assert server.count(models.User, models.User.email == SAME) == 1
    assert server.count(models.Invite, models.Invite.used_at.is_(None)) == 1


def test_adding_the_same_person_twice(server, olive):
    cookies = dict(olive.cookies)
    codes, told = together_with_answers(server, [
        lambda n=n, c=TestClient(app, headers=CSRF_HEADERS, cookies=cookies): c.post("/users", json={
            "name": f"Person {n}", "email": same_email(n)["email"], "role": "member", "temporary_password": PASSWORD})
        for n in range(PEOPLE)
    ])
    assert codes == [201] + [409] * (PEOPLE - 1)
    assert told == ["An account with that email already exists."] * (PEOPLE - 1)
    assert server.count(models.User, models.User.email == SAME) == 1
    assert server.count(models.AuditEvent, models.AuditEvent.action == "user.create") == 1


def test_another_problem_saving_an_account_is_not_called_a_taken_email(server, olive):
    with server.Session() as db, tenancy.unscoped(db):
        broken = models.User(workspace_id=999, email=SAME, name="Sam", password_hash="x", role="member")
        with pytest.raises(IntegrityError):
            auth.add_account(db, broken)


def turn_on(server, olive):
    assert olive.post("/auth/two-step/start", json={"password": PASSWORD}).status_code == 200
    answer = olive.post("/auth/two-step/enable", json={"code": server.code(OLIVE["email"])})
    assert answer.status_code == 200
    server.step += 5
    return answer.json()["codes"]


def halfway(count):
    clients = [browser() for _ in range(count)]
    for client in clients:
        answer = client.post("/auth/login", json={"email": OLIVE["email"], "password": PASSWORD})
        assert answer.json() == {"two_step_required": True}, answer.text
    return clients


def sign_ins(server):
    return server.count(models.LoginEvent, models.LoginEvent.outcome == "success") - 1  # not counting setup


def test_a_two_step_code(server, olive):
    turn_on(server, olive)
    code = server.code(OLIVE["email"])
    answers = server.together("UPDATE users", [
        lambda c=c: c.post("/auth/login/two-step", json={"code": code}) for c in halfway(PEOPLE)
    ])
    assert answers == [200] + [400] * (PEOPLE - 1)
    assert sign_ins(server) == 1


def test_a_recovery_code(server, olive):
    code = turn_on(server, olive)[0]
    answers = server.together("UPDATE recovery_codes", [
        lambda c=c: c.post("/auth/login/two-step", json={"code": code}) for c in halfway(PEOPLE)
    ])
    assert answers == [200] + [400] * (PEOPLE - 1)
    assert sign_ins(server) == 1
    assert server.count(models.RecoveryCode, models.RecoveryCode.used_at.is_not(None)) == 1


def test_turning_two_step_on(server, olive):
    """Only one answer may show recovery codes, or someone could write down dead ones."""
    assert olive.post("/auth/two-step/start", json={"password": PASSWORD}).status_code == 200
    code = server.code(OLIVE["email"])
    cookies = dict(olive.cookies)
    answers = server.together("UPDATE users", [
        lambda c=TestClient(app, headers=CSRF_HEADERS, cookies=cookies): c.post("/auth/two-step/enable", json={"code": code})
        for _ in range(PEOPLE)
    ])
    assert answers == [200] + [409] * (PEOPLE - 1)
    assert server.count(models.RecoveryCode) == two_step.RECOVERY_CODE_COUNT


@pytest.mark.parametrize("how, write, done", [
    ("demote", "UPDATE users", 200), ("deactivate", "UPDATE users", 200), ("delete", "DELETE FROM recovery_codes", 204),
])
def test_owners_removing_each_other(server, olive, how, write, done):
    token = olive.post("/invites", json={"role": "owner"}).json()["token"]
    omar = browser()
    omar_id = omar.post("/invites/accept", json={**person(1), "token": token}).json()["id"]
    olive_id = olive.get("/auth/status").json()["user"]["id"]

    def remove(client, user_id):
        if how == "delete":
            return client.delete(f"/users/{user_id}")
        return client.patch(f"/users/{user_id}", json={"role": "member"} if how == "demote" else {"is_active": False})

    answers = server.together(write, [lambda: remove(olive, omar_id), lambda: remove(omar, olive_id)])
    assert answers == [done, 403]
    assert server.count(models.User, models.User.role == "owner", models.User.is_active.is_(True)) == 1


def test_two_owners_deleting_the_same_person(server, olive):
    token = olive.post("/invites", json={"role": "owner"}).json()["token"]
    omar = browser()
    assert omar.post("/invites/accept", json={**person(1), "token": token}).status_code == 201
    member = olive.post("/users", json={"name": "Mo", "email": "mo@example.com", "role": "member",
                                        "temporary_password": PASSWORD}).json()["id"]
    answers = server.together("DELETE FROM recovery_codes", [
        lambda: olive.delete(f"/users/{member}"), lambda: omar.delete(f"/users/{member}"),
    ])
    assert answers == [204, 404]
