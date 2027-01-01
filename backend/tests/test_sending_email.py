"""Sending email safely: caught at home, in the background, to one plain address, and never in a log
(app/email_sender.py, app/caught_emails.py, app/outbox.py). The only mail server is a fake one on this machine."""

import logging
import os
import signal
import socket
import socketserver
import stat
import subprocess
import sys
import threading
import time
from email.message import EmailMessage

import pytest

from app import caught_emails, data_key, email_login, email_sender, email_summaries, manage, models, outbox, security
from tests.conftest import BACKEND_DIR, TEST_OWNER, make_client, owner_db, sign_in_owner, wipe_database

CODE = "48151623"
PASSWORD = "the mail login 9f2c"
NAMES = ("EMAIL_MODE", "SECURITY_HUB_URL", "SECURITY_HUB_HOSTED", "SMTP_HOST", "SMTP_PORT", "SMTP_SECURITY",
         "SMTP_USERNAME", "SMTP_PASSWORD", "SMTP_FROM")


class MailServer(socketserver.ThreadingTCPServer):
    """Takes mail and keeps it, or misbehaves: "refuse", "busy", "login" or "hang"."""
    daemon_threads = True

    def __init__(self, trouble: str = ""):
        super().__init__(("127.0.0.1", 0), Conversation)
        self.trouble, self.received, self.tries = trouble, [], 0


class Conversation(socketserver.StreamRequestHandler):
    def handle(self):
        def reply(text):
            self.wfile.write(f"{text}\r\n".encode())

        # Its trouble is settled before the try is counted, so a test that waits for a try can then change it.
        server, to, trouble = self.server, [], self.server.trouble
        server.tries += 1
        if trouble == "hang":
            time.sleep(60)
            return
        reply("220 test")
        while line := self.rfile.readline():
            word = line[:4].upper()
            if word == b"EHLO":
                reply("250-test\r\n250 AUTH PLAIN LOGIN")
            elif word == b"AUTH":
                reply("535 no" if trouble == "login" else "235 ok")
            elif word == b"RCPT" and trouble in ("refuse", "busy"):
                reply("550 never" if trouble == "refuse" else "450 not now")
            elif word == b"RCPT":
                to.append(line.decode().partition("<")[2].partition(">")[0])
                reply("250 ok")
            elif word == b"DATA":
                reply("354 go on")
                text = b""
                while (part := self.rfile.readline()) not in (b".\r\n", b""):
                    text += part
                server.received.append((to, text.decode()))
                to = []
                reply("250 kept")
            elif word == b"QUIT":
                reply("221 bye")
                return
            else:
                reply("250 ok")


@pytest.fixture(autouse=True)
def own_place(monkeypatch, tmp_path):
    for name in NAMES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv(caught_emails.FOLDER_VARIABLE, str(tmp_path / "caught"))
    monkeypatch.setenv(data_key.FILE_VARIABLE, str(tmp_path / "private" / "data.key"))
    monkeypatch.setattr(data_key, "_skip_in_time_machine", lambda path: None)
    # The tests' alembic.ini logging setup disables existing loggers; the app's own startup doesn't.
    monkeypatch.setattr(logging.getLogger("security_hub.email"), "disabled", False)


@pytest.fixture
def server(monkeypatch):
    with MailServer() as made:
        threading.Thread(target=made.serve_forever, daemon=True).start()
        for name, value in smtp(made).items():
            monkeypatch.setenv(name, value)
        yield made
        made.shutdown()


def smtp(server) -> dict[str, str]:
    return {
        "EMAIL_MODE": "smtp", "SECURITY_HUB_URL": "https://hub.example.com", "SMTP_HOST": "127.0.0.1",
        "SMTP_PORT": str(server.server_address[1]), "SMTP_SECURITY": "none", "SMTP_USERNAME": "hub",
        "SMTP_PASSWORD": PASSWORD, "SMTP_FROM": "Security Hub <hub@example.com>",
    }


@pytest.fixture
def box():
    made = outbox.Outbox()
    yield made
    made.stop()


def an_email(to="olive@example.com", text=f"Your code is {CODE}") -> EmailMessage:
    message = EmailMessage()
    message["Subject"], message["From"] = "Your code", "hub@example.com"
    email_sender.address_to(message, to)
    message.set_content(text)
    return message


# -----------------------------------------
# Caught, not sent
# -----------------------------------------

def test_at_home_nothing_is_sent_until_its_set_up(monkeypatch, capsys):
    """The default. It never opens a connection, and a page can't be told that email works."""
    monkeypatch.setattr(socket, "create_connection", lambda *args, **options: pytest.fail("it connected"))
    settings, sender = email_sender.current_sender()
    assert settings.mode == "catch" and isinstance(sender, email_sender.CatchSender)
    assert manage.main(["show-emails"]) == 0 and "No emails" in capsys.readouterr().out

    sender.send(an_email())
    assert manage.main(["show-emails"]) == 0
    shown = capsys.readouterr().out
    assert "To: olive@example.com" in shown and f"Your code is {CODE}" in shown and "None of them was sent" in shown
    state = email_sender.status()
    assert state["available"] is False and state["mode"] == "catch" and "show-emails" in state["problem"]


def test_the_old_log_mode_catches_and_logs_nothing(monkeypatch, caplog):
    """It used to write whole emails to the server's log."""
    monkeypatch.setenv("EMAIL_MODE", "log")
    caplog.set_level(logging.DEBUG)
    email_sender.current_sender()[1].send(an_email())
    assert CODE not in caplog.text and "olive" not in caplog.text
    assert [CODE in caught_emails.as_text(message) for message in caught_emails.caught()] == [True]


def test_a_shared_server_never_catches(monkeypatch):
    monkeypatch.setenv("SECURITY_HUB_HOSTED", "1")
    assert email_sender.mode() == "off"
    for mode in ("off", "catch", "log"):
        monkeypatch.setenv("EMAIL_MODE", mode)
        with pytest.raises(email_sender.EmailNotConfigured):
            email_sender.current_sender()


@pytest.mark.skipif(os.name != "posix", reason="File permissions")
def test_only_this_account_can_read_them(tmp_path):
    old = os.umask(0)
    try:
        caught_emails.catch(an_email())
        folder = caught_emails.folder()
        folder.chmod(0o755)  # someone opened it up
        caught_emails.catch(an_email())
    finally:
        os.umask(old)
    assert stat.S_IMODE(folder.stat().st_mode) == 0o700
    files = list(folder.iterdir())
    assert len(files) == 2 and {stat.S_IMODE(path.stat().st_mode) for path in files} == {0o600}


def test_the_folder_is_left_out_of_time_machine(monkeypatch):
    skipped = []
    monkeypatch.setattr(data_key, "_skip_in_time_machine", skipped.append)
    caught_emails.catch(an_email())
    caught_emails.catch(an_email())
    assert skipped == [caught_emails.folder()]


def test_by_default_theyre_kept_next_to_the_data_key(monkeypatch):
    monkeypatch.delenv(caught_emails.FOLDER_VARIABLE)
    assert caught_emails.folder() == data_key.key_path().parent / "caught-emails"
    assert BACKEND_DIR.parent not in caught_emails.folder().parents


def test_theyre_deleted_after_an_hour_and_nothing_else_is(monkeypatch):
    caught_emails.catch(an_email(text="old"))
    folder = caught_emails.folder()
    (folder / "notes.eml").write_text("mine")
    start = time.time()
    monkeypatch.setattr(caught_emails.time, "time", lambda: start + 59 * 60)
    caught_emails.catch(an_email(text="new"))
    assert len(caught_emails.caught()) == 2
    monkeypatch.setattr(caught_emails.time, "time", lambda: start + 61 * 60)
    assert ["new" in caught_emails.as_text(message) for message in caught_emails.caught()] == [True]
    assert (folder / "notes.eml").read_text() == "mine" and len(list(folder.iterdir())) == 2


def test_they_cant_fill_the_disk(monkeypatch):
    monkeypatch.setattr(caught_emails, "MOST", 3)
    for number in range(6):
        caught_emails.catch(an_email(text=f"number {number}"))
    assert [caught_emails.as_text(message)[-1] for message in caught_emails.caught()] == ["3", "4", "5"]


def test_an_email_cant_control_the_terminal():
    shown = caught_emails.as_text(an_email(text="Hello\x1b[2J\x07 there\x9b31m"))
    assert "Hello" in shown and not set(shown) & {"\x1b", "\x07", "\x9b"}


# -----------------------------------------
# The email login file
# -----------------------------------------

@pytest.fixture
def terminal(monkeypatch):
    """Someone at a terminal, who types these answers."""
    monkeypatch.setattr(sys, "stdin", type("Terminal", (), {"isatty": lambda self: True})())

    def answer(*typed, password=PASSWORD):
        left = iter(typed)
        monkeypatch.setattr("builtins.input", lambda question: next(left, ""))
        monkeypatch.setattr(manage.getpass, "getpass", lambda question: password)
    return answer


def test_setting_up_the_email_login(terminal, server, monkeypatch, capfd, caplog):
    """Used from then on, by itself. The password isn't shown, and nothing is sent by saving it."""
    monkeypatch.delenv("EMAIL_MODE")
    terminal("127.0.0.1", str(server.server_address[1]), "none", "hub", "Hub <hub@example.com>", "http://localhost:8000")
    assert manage.main(["set-email-login"]) == 0
    shown = "".join(capfd.readouterr())
    assert PASSWORD not in shown + caplog.text and "Nothing was sent" in shown and server.tries == 0

    for name in NAMES:
        monkeypatch.delenv(name, raising=False)
    settings, sender = email_sender.current_sender()
    assert settings.mode == "smtp" and settings.password == PASSWORD and email_sender.status()["available"] is True
    sender.send(an_email())
    assert len(server.received) == 1

    assert manage.main(["forget-email-login"]) == 0 and not email_login.exists()
    assert email_sender.mode() == "catch"
    assert "no email login" in (manage.main(["forget-email-login"]), capfd.readouterr().out)[1]


@pytest.mark.skipif(os.name != "posix", reason="File permissions")
def test_the_email_login_is_as_private_as_the_data_key(monkeypatch):
    skipped = []
    monkeypatch.setattr(data_key, "_skip_in_time_machine", skipped.append)
    old = os.umask(0)
    try:
        email_login.save({"SMTP_PASSWORD": PASSWORD})
        email_login.save({"SMTP_PASSWORD": PASSWORD})
    finally:
        os.umask(old)
    file = email_login.path()
    assert stat.S_IMODE(file.stat().st_mode) == 0o600 and stat.S_IMODE(file.parent.stat().st_mode) == 0o700
    assert skipped == [file, file]  # replacing the file makes a new one, so it's left out again
    assert [item.name for item in file.parent.iterdir()] == ["email.login"]  # no half-written copy
    assert file.parent == data_key.key_path().parent and BACKEND_DIR.parent not in file.parents

    file.chmod(0o644)
    assert email_login.load()["SMTP_PASSWORD"] == PASSWORD
    assert stat.S_IMODE(file.stat().st_mode) == 0o600


def test_the_email_login_isnt_in_a_backup(tmp_path):
    from app import backup

    email_login.save({"SMTP_PASSWORD": PASSWORD})
    if not backup.supported():
        pytest.skip("Built-in backups are for SQLite")
    saved = tmp_path / "copy.db"
    backup._copy_database(backup.database_path(), saved)
    assert PASSWORD.encode() not in saved.read_bytes()


def test_the_file_and_the_environment_are_never_mixed(monkeypatch):
    email_login.save({"SMTP_HOST": "file.example.com", "SMTP_PASSWORD": PASSWORD, "SMTP_FROM": "a@example.com",
                      "SECURITY_HUB_URL": "https://a.example"})
    assert email_sender.settings().host == "file.example.com"
    monkeypatch.setenv("SMTP_HOST", "env.example.com")  # without EMAIL_MODE, it isn't used
    assert email_sender.settings().host == "file.example.com"
    monkeypatch.setenv("EMAIL_MODE", "smtp")
    with pytest.raises(email_sender.EmailNotConfigured, match="SECURITY_HUB_URL"):
        email_sender.settings()
    monkeypatch.setenv("EMAIL_MODE", "catch")
    assert email_sender.settings().mode == "catch"
    monkeypatch.delenv("EMAIL_MODE")
    monkeypatch.setenv("SECURITY_HUB_HOSTED", "1")
    assert email_sender.mode() == "off"


def test_a_damaged_email_login_says_so_without_showing_it():
    email_login.save({})
    email_login.path().write_text(f'{{"SMTP_PASSWORD": "{PASSWORD}"')
    state = email_sender.status()
    assert state["available"] is False and "damaged" in state["problem"] and PASSWORD not in str(state)


@pytest.mark.parametrize("problem", ["no terminal", "hosted", "bad address", "no password"])
def test_a_bad_email_login_isnt_saved(terminal, monkeypatch, capsys, problem):
    terminal("", "", "", "", "a@example.com, b@example.com" if problem == "bad address" else "",
             password="" if problem == "no password" else PASSWORD)
    if problem == "no terminal":
        monkeypatch.setattr(sys, "stdin", type("Pipe", (), {"isatty": lambda self: False})())
    elif problem == "hosted":
        monkeypatch.setenv("SECURITY_HUB_HOSTED", "1")
    assert manage.main(["set-email-login"]) == 1
    assert not email_login.exists() and PASSWORD not in "".join(capsys.readouterr())


# -----------------------------------------
# One plain address
# -----------------------------------------

GOOD = ["olive@example.com", "o.live+hub@mail.example.co.uk", "o'brien_1@example.com", "élise@example.com", "a@xn--bcher-kva.example"]
BAD = [
    "x,victim@example.com", "a<victim@example.com", "<victim@example.com>", "ann;victim@example.com", 'a"b@example.com',
    "a(b)@example.com", "a:b@example.com", "a\\b@example.com", "a@b@example.com", "a b@example.com", "a\x00b@example.com",
    "olive@example.com\nBcc: victim@example.com", "olive@example.com\r\n", "olive@example.com\n", ".a@example.com", "a..b@example.com",
    "a@example", "a@-x.example", "a@example..com", "a@example.com,b", "a@[127.0.0.1]", "@example.com", "a@", "",
]


@pytest.mark.parametrize("email", GOOD)
def test_plain_addresses_work(email):
    assert security.plain_email(email)
    message = an_email(email)
    assert [address.addr_spec for address in message["To"].addresses] == [email]
    email_sender._check_one_recipient(message)


@pytest.mark.parametrize("email", BAD)
def test_anything_else_is_refused(email):
    assert not security.plain_email(email)
    with pytest.raises(email_sender.SendFailed) as error:
        an_email(email)
    assert error.value.final and "victim" not in str(error.value)


def test_no_account_can_be_made_with_one():
    wipe_database()
    with make_client() as client:
        setup = {"name": "Olive", "email": "x,victim@example.com", "password": TEST_OWNER["password"]}
        refused = client.post("/auth/setup", json=setup)
        assert refused.status_code == 422 and "valid email" in refused.json()["detail"]
        owner = sign_in_owner(client)
        for email in ("x,victim@example.com", "a<victim@example.com"):
            made = owner.post("/users", json={"name": "Sam", "email": email, "temporary_password": "temporary pass 123"})
            assert made.status_code == 422


def test_an_older_account_with_one_gets_nothing_and_still_works(server):
    """Such an address was accepted before. Nobody else may get their email."""
    wipe_database()
    with make_client() as client:
        owner = sign_in_owner(client)
        assert outbox.outbox.wait_until_idle(10)
        server.received, server.tries = [], 0  # the code for confirming their address, while it was still plain
        with owner_db() as db:
            db.query(models.User).update({"email": "x,victim@example.com", "email_confirmed_at": models.utc_now()})
            db.commit()
        assert owner.post("/email/test").status_code == 502
        assert owner.post("/email/preview").status_code == 200
        client.cookies.clear()
        login = client.post("/auth/login", json={"email": "x,victim@example.com", "password": TEST_OWNER["password"]})
        assert login.status_code == 200
    assert server.received == [] and server.tries == 0
    wipe_database()


@pytest.mark.parametrize("header, value", [
    ("To", "olive@example.com, victim@example.com"), ("Cc", "victim@example.com"), ("Bcc", "victim@example.com"), ("To", None),
])
def test_only_one_person_ever_gets_an_email(server, header, value):
    """However the message was made, the sender looks once more."""
    message = an_email()
    if header == "To":
        del message["To"]
    if value:
        message[header] = value
    for sender in (email_sender.current_sender()[1], email_sender.CatchSender()):
        with pytest.raises(email_sender.SendFailed, match="exactly one"):
            sender.send(message)
    assert server.tries == 0 and caught_emails.caught() == []


def test_a_header_cant_be_added():
    message = an_email()
    with pytest.raises(ValueError):
        message["Reply-To"] = "a@example.com\r\nBcc: victim@example.com"


# -----------------------------------------
# In the background
# -----------------------------------------

def test_it_sends_in_the_background(server, box):
    assert box.put(an_email, outbox.CODE)
    assert box.wait_until_idle(10)
    [(to, text)] = server.received
    assert to == ["olive@example.com"] and CODE in text


def test_nothing_to_send_is_fine(server, box):
    failed = []
    box.put(lambda: None, failed=failed.append)
    assert box.wait_until_idle(10)
    assert server.tries == 0 and failed == []


def test_nobody_waits_for_a_mail_server_that_hangs(server, box):
    server.trouble = "hang"
    began = time.monotonic()
    for _ in range(20):
        assert box.put(an_email, outbox.CODE)
    assert time.monotonic() - began < 0.5
    ends = time.monotonic() + 10
    while not server.tries and time.monotonic() < ends:
        time.sleep(0.01)
    assert server.tries == 1  # it really is stuck on one
    began = time.monotonic()
    box.put(an_email)
    box.stop()
    assert time.monotonic() - began < 0.5


def test_a_failure_is_tried_again_and_the_message_is_made_once(server, box):
    made = []
    server.trouble = "busy"
    box.put(lambda: made.append(1) or an_email(), (0.05, 0.05))
    ends = time.monotonic() + 10
    while server.tries < 2 and time.monotonic() < ends:
        time.sleep(0.01)
    server.trouble = ""
    while not server.received and time.monotonic() < ends:
        time.sleep(0.01)
    assert len(server.received) == 1 and server.tries == 3 and made == [1]


@pytest.mark.parametrize("trouble, waits, tries", [("busy", (0.01, 0.01), 3), ("login", (0.01,), 2), ("refuse", (0.01, 0.01), 1)])
def test_it_gives_up_and_says_why(server, box, trouble, waits, tries, caplog):
    """After the last try, or at once if the answer was "never"."""
    server.trouble, said = trouble, threading.Event()
    failed = []
    box.put(an_email, waits, lambda why: (failed.append(why), said.set()))
    assert said.wait(10)
    assert server.tries == tries and len(failed) == 1 and "The mail server refused" in failed[0]
    assert "won't be tried again" in caplog.text
    for secret in (CODE, PASSWORD, "olive@example.com"):
        assert secret not in caplog.text + failed[0]


def test_codes_are_given_up_within_5_minutes_and_notices_within_a_day():
    assert sum(outbox.CODE) < 5 * 60 and sum(outbox.NOTICE) < 24 * 3600


def test_an_unexpected_error_shows_nothing_and_stops_nothing(server, box, caplog):
    def broken():
        raise RuntimeError(f"the code was {CODE}")

    failed = []
    box.put(broken, failed=failed.append)
    box.put(broken, failed=lambda why: 1 / 0)
    box.put(an_email)
    assert box.wait_until_idle(10)
    assert len(server.received) == 1
    assert failed == ["Something went wrong (RuntimeError)."] and CODE not in caplog.text


def test_too_many_waiting_are_dropped(server, box, monkeypatch, caplog):
    monkeypatch.setattr(outbox, "MOST", 3)
    go = threading.Event()
    box.put(lambda: go.wait(10) and None)
    ends = time.monotonic() + 10
    while box._jobs and time.monotonic() < ends:
        time.sleep(0.01)
    assert [box.put(an_email) for _ in range(5)] == [True, True, True, False, False]
    assert "dropped" in caplog.text
    go.set()
    assert box.wait_until_idle(10) and len(server.received) == 3


def test_stopping_drops_whats_waiting_and_ends_the_thread(server, box, caplog):
    server.trouble = "busy"
    box.put(an_email, (60,))
    assert box.wait_until_idle(10)
    thread = box._thread
    box.stop()
    thread.join(5)
    assert not thread.is_alive() and "Stopped before 1 email could be sent" in caplog.text and CODE not in caplog.text
    server.trouble = ""
    box.put(an_email)  # and it can start again
    assert box.wait_until_idle(10) and len(server.received) == 1
    assert box._jobs == []  # the dropped one isn't still waiting


SITE = """
import os, sys
from app import outbox, serve, web
kept = dict(os.environ)
from tests.test_sending_email import an_email
os.environ.update(kept)  # importing the tests turns email off
create = web.create_app
def with_an_email(*args, **options):
    for _ in range(3):
        outbox.outbox.put(an_email, outbox.CODE)
    return create(*args, **options)
web.create_app = with_an_email
sys.exit(serve.main(sys.argv[1:]))
"""


@pytest.mark.skipif(os.name != "posix", reason="Needs signals")
@pytest.mark.parametrize("stop", [signal.SIGTERM, signal.SIGINT])  # kill, and Ctrl+C, which waits for ordinary threads
@pytest.mark.parametrize("trouble", ["hang", "busy"])
def test_the_real_site_stops_at_once_and_leaves_nothing_running(tmp_path, trouble, stop):
    """While its mail server hangs, and while emails wait to be tried again."""
    (tmp_path / "web").mkdir()
    (tmp_path / "web" / "index.html").write_text("<p>hello</p>")
    with MailServer(trouble) as server, socket.socket() as free:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
        free.close()
        env = os.environ | smtp(server) | {
            "DATABASE_URL": f"sqlite:///{tmp_path / 'hub.db'}", "BACKUP_DIR": str(tmp_path / "backups"), "FRONTEND_DIST": str(tmp_path / "web"),
        }
        site = subprocess.Popen(
            [sys.executable, "-c", SITE, "--port", str(port), "--no-browser", "--no-auto-backup"],
            cwd=BACKEND_DIR, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True)
        try:
            ends = time.monotonic() + 60
            while time.monotonic() < ends and site.poll() is None:
                try:
                    socket.create_connection(("127.0.0.1", port), timeout=1).close()
                    if server.tries:
                        break
                except OSError:
                    pass
                time.sleep(0.05)
            assert server.tries, site.poll()
            began = time.monotonic()
            site.send_signal(stop)
            shown = site.communicate(timeout=30)[0]
            took = time.monotonic() - began
        finally:
            site.kill()
            site.wait()
        assert took < 5, f"took {took:.1f} seconds"
        with pytest.raises(ProcessLookupError):  # nor anything it started
            os.killpg(site.pid, 0)
        assert "Stopped before 3 emails could be sent" in shown
        assert not [secret for secret in (CODE, PASSWORD, "olive@example.com") if secret in shown]
        server.shutdown()


# -----------------------------------------
# Never shown
# -----------------------------------------

@pytest.mark.parametrize("trouble", ["", "login", "refuse", "busy"])
def test_the_login_and_the_email_are_never_shown(server, trouble, caplog, capfd):
    server.trouble = trouble
    caplog.set_level(logging.DEBUG)
    try:
        email_sender.current_sender()[1].send(an_email())
        said = ""
    except email_sender.SendFailed as error:
        said = str(error) + repr(error) + repr(error.__cause__)
    assert bool(said) == bool(trouble)
    everything = caplog.text + "".join(capfd.readouterr()) + said + str(email_sender.status()) + repr(email_sender.settings())
    for secret in (PASSWORD, CODE):
        assert secret not in everything


def test_the_weekly_summary_isnt_counted_as_sent_when_caught(server, monkeypatch):
    monkeypatch.setenv("EMAIL_MODE", "catch")
    monkeypatch.setattr(email_summaries, "SessionLocal", lambda: pytest.fail("it went on"))
    assert email_summaries.send_due() == {"sent": 0, "quiet": 0, "failed": 0, "not_due": 0}
