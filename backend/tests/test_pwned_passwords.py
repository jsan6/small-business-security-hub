"""The leaked-password check (Have I Been Pwned, k-anonymity).

The real internet is never used: a fake service stands in for it, and any
attempt to open a real connection fails the test.
"""

import hashlib
import logging
import socket
import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app import auth, backup, invites, manage, models, pwned_passwords, signup_links, tenancy
from app.database import get_db
from app.main import app
from app.security import login_limiter
from tests.conftest import CSRF_HEADERS

LEAKED = "password123456"
CLEAN = "a long and unusual passphrase"
OTHER_CLEAN = "another long and unusual passphrase"
LIMITERS = (login_limiter, auth.signup_limiter, signup_links.link_limiter, invites.invite_limiter)
ADMIN = {"name": "Admin Person", "email": "admin@example.com", "profile": "personal"}
# The real network call, kept before any test replaces it.
REAL_FETCH_RANGE = pwned_passwords.fetch_range


def sha1(password: str) -> str:
    return hashlib.sha1(password.encode()).hexdigest().upper()


def range_reply(prefix: str, leaked=(LEAKED,), padding: int = 850) -> str:
    """What the service sends: real matches for this prefix, plus padding lines with count 0."""
    lines = [f"{sha1(p)[5:]}:{12345}" for p in leaked if sha1(p).startswith(prefix)]
    lines += [f"{i:035X}:0" for i in range(padding)]
    return "\r\n".join(lines)


class FakeService:
    """Stands in for fetch_range. Records the prefixes asked about."""

    def __init__(self):
        self.asked: list[str] = []
        self.leaked = [LEAKED]
        self.behaviour = None  # None, or a callable(prefix) that replaces the reply

    def __call__(self, prefix: str) -> str:
        self.asked.append(prefix)
        if self.behaviour:
            return self.behaviour(prefix)
        return range_reply(prefix, self.leaked)


@pytest.fixture
def no_internet(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("A test tried to use the real internet")

    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket.socket, "connect", refuse)


@pytest.fixture
def service(monkeypatch, no_internet):
    fake = FakeService()
    monkeypatch.setenv("PASSWORD_BREACH_CHECK", "on")
    monkeypatch.setattr(pwned_passwords, "fetch_range", fake)
    # The tests' alembic.ini logging setup disables existing loggers; the app's own startup doesn't.
    monkeypatch.setattr(pwned_passwords.logger, "disabled", False)
    pwned_passwords.reset()
    yield fake
    pwned_passwords.reset()


@pytest.fixture
def server(tmp_path, monkeypatch, service):
    """A shared server in invite mode on its own database. Nobody has an account yet."""
    path = tmp_path / "pwned.db"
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
        yield {"Session": Session, "service": service}
    finally:
        app.dependency_overrides.pop(get_db, None)
        for limiter in LIMITERS:
            limiter.reset()
        engine.dispose()


def new_client():
    return TestClient(app, headers=CSRF_HEADERS)


@pytest.fixture
def admin(server):
    """The first account, set up with a clean password, signed in as the server's admin."""
    client = new_client()
    assert client.post("/auth/setup", json={**ADMIN, "password": CLEAN}).status_code == 201
    assert manage.set_admin(ADMIN["email"], True) == 0
    yield client
    client.close()


def rejected(response):
    assert response.status_code == 422, response.text
    assert response.json()["detail"] == pwned_passwords.BREACHED_MESSAGE
    # Never the hash, or any piece of it.
    assert sha1(LEAKED)[:10] not in response.text


def whole_database(Session) -> str:
    with Session() as db, tenancy.unscoped(db):
        return "\n".join(
            repr(row) for table in models.Base.metadata.sorted_tables for row in db.execute(select(table)).all()
        )


# -----------------------------------------
# Every place a password is set
# -----------------------------------------

def test_first_account_setup(server):
    with new_client() as client:
        rejected(client.post("/auth/setup", json={**ADMIN, "password": LEAKED}))
        assert client.post("/auth/setup", json={**ADMIN, "password": CLEAN}).status_code == 201


def test_sign_up_with_a_sign_up_link(admin):
    token = admin.post("/admin/signup-links", json={"label": "Friend"}).json()["token"]
    friend = {"name": "Friend", "email": "friend@example.com", "profile": "personal", "signup_token": token}
    with new_client() as client:
        rejected(client.post("/auth/signup", json={**friend, "password": LEAKED}))
        assert client.post("/auth/signup", json={**friend, "password": CLEAN}).status_code == 201


def test_accepting_a_workspace_invite(admin):
    token = admin.post("/invites", json={}).json()["token"]
    newcomer = {"token": token, "name": "Sam", "email": "sam@example.com"}
    with new_client() as client:
        rejected(client.post("/invites/accept", json={**newcomer, "password": LEAKED}))
        assert client.post("/invites/accept", json={**newcomer, "password": CLEAN}).status_code == 201


def test_changing_your_password(admin):
    change = {"current_password": CLEAN}
    rejected(admin.post("/auth/change-password", json={**change, "new_password": LEAKED}))
    assert admin.post("/auth/change-password", json={**change, "new_password": OTHER_CLEAN}).status_code == 200


def test_an_owner_adding_someone_with_a_temporary_password(admin):
    member = {"name": "Sam", "email": "sam@example.com", "role": "member"}
    rejected(admin.post("/users", json={**member, "temporary_password": LEAKED}))
    assert admin.post("/users", json={**member, "temporary_password": CLEAN}).status_code == 201


def test_an_owner_resetting_someones_password(admin):
    member = admin.post("/users", json={"name": "Sam", "email": "sam@example.com", "temporary_password": CLEAN}).json()
    rejected(admin.post(f"/users/{member['id']}/reset-password", json={"temporary_password": LEAKED}))
    reset = admin.post(f"/users/{member['id']}/reset-password", json={"temporary_password": OTHER_CLEAN})
    assert reset.status_code == 200


def typed(monkeypatch, password):
    monkeypatch.setattr(manage.getpass, "getpass", lambda prompt="": password)


def test_the_command_line_reset(admin, monkeypatch, capsys):
    typed(monkeypatch, LEAKED)
    assert manage.reset_password(ADMIN["email"]) == 1
    assert pwned_passwords.BREACHED_MESSAGE in capsys.readouterr().out

    typed(monkeypatch, OTHER_CLEAN)
    assert manage.reset_password(ADMIN["email"]) == 0
    with new_client() as client:
        assert client.post("/auth/login", json={"email": ADMIN["email"], "password": OTHER_CLEAN}).status_code == 200


def test_the_command_line_says_when_it_couldnt_check(admin, monkeypatch, capsys, server):
    server["service"].behaviour = lambda prefix: (_ for _ in ()).throw(ConnectionRefusedError())
    typed(monkeypatch, LEAKED)
    assert manage.reset_password(ADMIN["email"]) == 0
    assert pwned_passwords.UNAVAILABLE_MESSAGE in capsys.readouterr().out


def test_the_other_rules_come_first(admin, server):
    # A password that fails a free check never goes to the outside service.
    before = len(server["service"].asked)
    response = admin.post("/auth/change-password", json={"current_password": "wrong", "new_password": LEAKED})
    assert response.status_code == 400
    assert admin.post("/auth/change-password", json={"current_password": CLEAN, "new_password": "short"}).status_code == 422
    assert len(server["service"].asked) == before


# -----------------------------------------
# When the service can't answer
# -----------------------------------------

def slow(prefix):
    time.sleep(0.5)
    return range_reply(prefix)


def error_status(prefix):
    raise pwned_passwords.UnexpectedReply()


def garbled(prefix):
    return "<html>Service unavailable</html>"


def refused(prefix):
    raise ConnectionRefusedError()


@pytest.mark.parametrize("behaviour", [slow, error_status, garbled, refused])
def test_an_outage_lets_the_password_through(service, monkeypatch, caplog, behaviour):
    monkeypatch.setattr(pwned_passwords, "TIMEOUT_SECONDS", 0.1)
    service.behaviour = behaviour
    caplog.set_level(logging.WARNING, "security_hub.password_check")

    assert pwned_passwords.check(LEAKED) == "unavailable"
    assert "Leaked-password check unavailable" in caplog.text
    assert "password allowed" in caplog.text


def test_an_outage_doesnt_block_changing_your_password(admin, server, monkeypatch):
    monkeypatch.setattr(pwned_passwords, "TIMEOUT_SECONDS", 0.1)
    server["service"].behaviour = slow
    started = time.monotonic()
    response = admin.post("/auth/change-password", json={"current_password": CLEAN, "new_password": LEAKED})
    assert response.status_code == 200
    assert time.monotonic() - started < 2


def test_padding_lines_are_not_matches(service):
    # A padding line with our suffix and a count of 0 must not count.
    service.behaviour = lambda prefix: f"{sha1(CLEAN)[5:]}:0\r\n" + range_reply(prefix, leaked=())
    assert pwned_passwords.check(CLEAN) == "clear"


def test_lower_case_replies_still_match(service):
    service.behaviour = lambda prefix: range_reply(prefix).lower()
    assert pwned_passwords.check(LEAKED) == "found"


def test_a_clean_password_passes(service):
    assert pwned_passwords.check(CLEAN) == "clear"


def test_switched_off_asks_nothing(service, monkeypatch):
    monkeypatch.setenv("PASSWORD_BREACH_CHECK", "off")
    assert pwned_passwords.check(LEAKED) == "off"
    assert service.asked == []


# -----------------------------------------
# Only the 5-character prefix leaves the server
# -----------------------------------------

class RecordingConnection:
    """Stands in for http.client.HTTPSConnection: records exactly what would be sent."""

    sent: list[dict] = []

    def __init__(self, host, timeout=None, context=None):
        self.call = {"host": host, "timeout": timeout, "tls": context is not None}

    def request(self, method, path, body=None, headers=None):
        self.call.update(method=method, path=path, body=body, headers=dict(headers or {}))
        RecordingConnection.sent.append(self.call)

    def getresponse(self):
        prefix = self.call["path"].rsplit("/", 1)[1]
        body = range_reply(prefix).encode()

        class Reply:
            status = 200

            def read(self, limit):
                return body[:limit]

        return Reply()

    def close(self):
        pass


def test_only_the_prefix_leaves_the_server(server, monkeypatch, caplog):
    # The real fetch_range, with only the connection replaced.
    monkeypatch.setattr(pwned_passwords, "fetch_range", REAL_FETCH_RANGE)
    monkeypatch.setattr(pwned_passwords, "HTTPSConnection", RecordingConnection)
    RecordingConnection.sent = []
    caplog.set_level(logging.DEBUG)

    with new_client() as client:
        rejected(client.post("/auth/setup", json={**ADMIN, "password": LEAKED}))
        assert client.post("/auth/setup", json={**ADMIN, "password": CLEAN}).status_code == 201
        assert client.post("/auth/login", json={"email": ADMIN["email"], "password": CLEAN}).status_code == 200

    assert len(RecordingConnection.sent) == 3  # two passwords set, one sign-in
    for call in RecordingConnection.sent:
        assert call["host"] == "api.pwnedpasswords.com" and call["tls"]
        assert call["method"] == "GET" and call["body"] is None
        assert call["path"] in {f"/range/{sha1(LEAKED)[:5]}", f"/range/{sha1(CLEAN)[:5]}"}
        assert call["headers"] == {"User-Agent": "SecurityHub-PasswordCheck", "Add-Padding": "true", "Accept": "text/plain"}
        assert call["timeout"] == pwned_passwords.TIMEOUT_SECONDS

    sent = repr(RecordingConnection.sent)
    stored = whole_database(server["Session"])
    for password in (LEAKED, CLEAN):
        digest = sha1(password)
        for secret in (password, digest, digest.lower(), digest[5:], digest[5:].lower()):
            assert secret not in sent, secret
            assert secret not in caplog.text, secret
            assert secret not in stored, secret


def test_a_crash_inside_the_check_logs_nothing_sensitive(service, caplog):
    digest = sha1(LEAKED)

    def crash(prefix):
        # The worst case: an error whose message holds the password and hash.
        raise ValueError(f"boom {LEAKED} {digest} {digest[5:]}")

    service.behaviour = crash
    caplog.set_level(logging.DEBUG)
    assert pwned_passwords.check(LEAKED) == "unavailable"

    assert "ValueError" in caplog.text
    for secret in (LEAKED, digest, digest[5:], digest[:5]):
        assert secret not in caplog.text, secret
    assert all(record.exc_info is None and not record.exc_text for record in caplog.records)


def test_hash_parts_hide_themselves():
    parts = pwned_passwords.hash_parts(LEAKED)
    assert repr(parts) == str(parts) == "HashParts(hidden)"
    assert parts.prefix + parts.suffix == sha1(LEAKED)


# -----------------------------------------
# Passwords set before the check: the warning after sign-in
# -----------------------------------------

def set_password_unchecked(server, email, password, monkeypatch):
    """Give an account an old password, as if set before this check existed."""
    monkeypatch.setenv("PASSWORD_BREACH_CHECK", "off")
    monkeypatch.setattr(manage.getpass, "getpass", lambda prompt="": password)
    assert manage.reset_password(email) == 0
    monkeypatch.setenv("PASSWORD_BREACH_CHECK", "on")


def sign_in(email, password):
    client = new_client()
    assert client.post("/auth/login", json={"email": email, "password": password}).status_code == 200
    return client


def test_the_warning_shows_for_a_leaked_existing_password(admin, server, monkeypatch):
    set_password_unchecked(server, ADMIN["email"], LEAKED, monkeypatch)
    with sign_in(ADMIN["email"], LEAKED) as client:
        assert client.get("/auth/password-warning").json() == {"found": True}

        # Not now: hidden until the next sign-in.
        assert client.post("/auth/password-warning/dismiss").status_code == 204
        assert client.get("/auth/password-warning").json() == {"found": False}
    with sign_in(ADMIN["email"], LEAKED) as client:
        assert client.get("/auth/password-warning").json() == {"found": True}

        # Changing the password clears it.
        changed = client.post("/auth/change-password", json={"current_password": LEAKED, "new_password": CLEAN})
        assert changed.status_code == 200
        assert client.get("/auth/password-warning").json() == {"found": None}


def test_no_warning_for_a_clean_password(admin):
    with sign_in(ADMIN["email"], CLEAN) as client:
        assert client.get("/auth/password-warning").json() == {"found": False}


def test_no_warning_when_switched_off(admin, monkeypatch, server):
    monkeypatch.setenv("PASSWORD_BREACH_CHECK", "off")
    asked = len(server["service"].asked)
    with sign_in(ADMIN["email"], CLEAN) as client:
        assert client.get("/auth/password-warning").json() == {"found": None}
    assert len(server["service"].asked) == asked


def test_no_warning_check_when_a_new_password_is_required_anyway(admin, server, monkeypatch):
    member = admin.post("/users", json={"name": "Sam", "email": "sam@example.com", "temporary_password": CLEAN}).json()
    assert member["must_change_password"]
    asked = len(server["service"].asked)
    with sign_in("sam@example.com", CLEAN) as client:
        assert client.get("/auth/password-warning").json() == {"found": None}
    assert len(server["service"].asked) == asked


def test_the_background_task_gets_only_the_hash_halves(admin, monkeypatch):
    # Sign-in hands the check to a task that runs after the response is sent.
    # It gets the session and the hash's two halves, never the password.
    received = []
    monkeypatch.setattr(pwned_passwords, "run_sign_in_check", lambda *args: received.append(args))
    with sign_in(ADMIN["email"], CLEAN):
        pass
    (session_id, parts), = received
    assert isinstance(parts, pwned_passwords.HashParts)
    assert CLEAN not in repr(received) and session_id != CLEAN
    assert (parts.prefix, parts.suffix) == (sha1(CLEAN)[:5], sha1(CLEAN)[5:])


def test_the_warning_needs_sign_in(server):
    with new_client() as anonymous:
        assert anonymous.get("/auth/password-warning").status_code == 401
        assert anonymous.post("/auth/password-warning/dismiss").status_code == 401


def test_the_privacy_page_says_whether_the_check_is_on(server, monkeypatch):
    with new_client() as anyone:
        assert anyone.get("/privacy").json()["password_breach_check"] is True
        monkeypatch.setenv("PASSWORD_BREACH_CHECK", "off")
        assert anyone.get("/privacy").json()["password_breach_check"] is False


# -----------------------------------------
# The startup warning when Python can't make secure connections
# -----------------------------------------

class FakeContext:
    def __init__(self, cas):
        self.cas = cas

    def cert_store_stats(self):
        return {"x509": self.cas, "crl": 0, "x509_ca": self.cas}


def certificates(monkeypatch, tmp_path, cas, capath_files=0):
    capath = tmp_path / "certs"
    capath.mkdir()
    for n in range(capath_files):
        (capath / f"{n}.0").write_text("certificate")
    monkeypatch.setattr(pwned_passwords.ssl, "create_default_context", lambda: FakeContext(cas))
    paths = pwned_passwords.ssl.get_default_verify_paths()._replace(capath=str(capath))
    monkeypatch.setattr(pwned_passwords.ssl, "get_default_verify_paths", lambda: paths)


def test_a_warning_when_python_has_no_trusted_certificates(monkeypatch, tmp_path):
    monkeypatch.setenv("PASSWORD_BREACH_CHECK", "on")
    certificates(monkeypatch, tmp_path, cas=0)
    warning = pwned_passwords.startup_warning()
    assert "no trusted certificates" in warning and "Install Certificates.command" in warning
    assert "PASSWORD_BREACH_CHECK=off" in warning


def test_no_warning_when_certificates_are_there(monkeypatch, tmp_path):
    monkeypatch.setenv("PASSWORD_BREACH_CHECK", "on")
    certificates(monkeypatch, tmp_path, cas=113)
    assert pwned_passwords.startup_warning() is None


def test_no_warning_for_a_certificate_folder_read_when_needed(monkeypatch, tmp_path):
    # Some Linux systems: the count shows 0, but the folder has the certificates.
    monkeypatch.setenv("PASSWORD_BREACH_CHECK", "on")
    certificates(monkeypatch, tmp_path, cas=0, capath_files=3)
    assert pwned_passwords.startup_warning() is None


def test_no_warning_when_the_check_is_off(monkeypatch, tmp_path):
    monkeypatch.setenv("PASSWORD_BREACH_CHECK", "off")
    certificates(monkeypatch, tmp_path, cas=0)
    assert pwned_passwords.startup_warning() is None

