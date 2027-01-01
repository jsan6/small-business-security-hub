"""python -m app.manage rehearse-encryption: switch encryption on for a private copy, and use it.

For before `apply-migrations` does it for real. The real database is only ever
opened for reading, and copied with SQLite's backup API, which gives a complete
copy even while the site runs. Everything else happens in a new, private folder
that's deleted at the end:

    copy -> encrypt -> check -> undo -> compare -> encrypt again
         -> run a temporary site on it, sign in and look around -> search its files

It uses the real data key, because that's the one that has to work. It only
reads it, and shows only its fingerprint. The temporary site listens on
127.0.0.1 only. Its password is random and exists only in the copy. Two-step
codes are worked out from the decrypted secret, without showing either. Email
goes to a catcher in this process, and nothing contacts the internet.
"""

import json
import os
import re
import secrets
import shutil
import socket
import socketserver
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from collections import Counter
from contextlib import contextmanager
from http.cookiejar import CookieJar
from pathlib import Path

from sqlalchemy import create_engine, insert

from . import backup, data_key, mobile_checks, models, sealing, security, swap, switch_on, two_step
from .database import BACKEND_DIR

COMMAND = "python -m app.manage rehearse-encryption"
_FOLDER = "security-hub-rehearsal-"
SITE_STARTS_WITHIN = 60  # seconds


class Failed(RuntimeError):
    """Something didn't work. Says what, never a value, a password or a key."""


def _must(good, what: str) -> None:
    if not good:
        raise Failed(what)


# -----------------------------------------
# The private folder
# -----------------------------------------

def _still_running(process: int) -> bool:
    try:
        os.kill(process, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    return True


def _remove_leftovers() -> int:
    """Folders from a rehearsal that was killed. Only ones named here, and not one that's still going."""
    removed = 0
    for path in Path(tempfile.gettempdir()).iterdir():
        match = re.fullmatch(rf"{_FOLDER}(\d+)-[a-z0-9_]{{8}}", path.name)
        if match and path.is_dir() and not path.is_symlink() and not _still_running(int(match[1])):
            shutil.rmtree(path)
            removed += 1
    return removed


# -----------------------------------------
# Email, caught here
# -----------------------------------------

class _Catcher(socketserver.ThreadingTCPServer):
    """Accepts mail and keeps only who it was for."""
    daemon_threads = True

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), _Mail)
        self.recipients: list[str] = []


class _Mail(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        def reply(text: str) -> None:
            self.wfile.write(f"{text}\r\n".encode())

        reply("220 rehearsal")
        while line := self.rfile.readline():
            word = line[:4].upper()
            if word == b"DATA":
                reply("354 go on")
                while self.rfile.readline() not in (b".\r\n", b""):
                    pass
                reply("250 kept")
            elif word == b"QUIT":
                reply("221 bye")
                return
            else:
                if word == b"RCPT":
                    self.server.recipients.append(line.decode().partition("<")[2].partition(">")[0])
                reply("250 ok")


# -----------------------------------------
# The temporary site
# -----------------------------------------

# It stops by itself if this process ends without stopping it: then its input closes.
_SITE = """
import os, sys, threading
threading.Thread(target=lambda: (sys.stdin.read(), os._exit(1)), daemon=True).start()
from app import serve
sys.exit(serve.main(sys.argv[1:]))
"""


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def _settings(folder: Path, database: Path, mail_port: int) -> dict[str, str]:
    """This computer's own settings, without any that could reach the real data, real email or the internet."""
    drop = ("SECURITY_HUB", "EMAIL_", "SMTP_", "SIGNUP_", "DATABASE_URL", "BACKUP_", "FRONTEND_", "GEOIP_", "COOKIE_")
    keep = {data_key.KEY_VARIABLE, data_key.OLD_KEYS_VARIABLE, data_key.FILE_VARIABLE, data_key.ALLOW_TEST_KEYS}
    kept = {name: value for name, value in os.environ.items() if name in keep or not name.startswith(drop)}
    web = folder / "web"
    web.mkdir(exist_ok=True)
    (web / "index.html").write_text("<title>Rehearsal</title>")
    return kept | {
        "DATABASE_URL": f"sqlite:///{database}", "BACKUP_DIR": str(folder / "backups"), "FRONTEND_DIST": str(web),
        "PASSWORD_BREACH_CHECK": "off", "SECURITY_HUB_WEAKNESS_LIST": "off", "EMAIL_MODE": "smtp", "SMTP_HOST": "127.0.0.1", "SMTP_PORT": str(mail_port),
        "SMTP_SECURITY": "none", "SMTP_FROM": "rehearsal@example.com", "SECURITY_HUB_URL": "http://127.0.0.1",
    }


def _start(port: int, settings: dict[str, str]) -> subprocess.Popen:
    return subprocess.Popen(
        [sys.executable, "-c", _SITE, "--host", "127.0.0.1", "--port", str(port), "--no-browser", "--no-auto-backup"],
        cwd=BACKEND_DIR, env=settings, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _stop(site: subprocess.Popen) -> None:
    site.terminate()
    try:
        site.wait(timeout=20)
    except subprocess.TimeoutExpired:
        site.kill()
        site.wait(timeout=20)
    finally:
        site.stdin.close()


@contextmanager
def _site(port: int, settings: dict[str, str]):
    site = _start(port, settings)
    try:
        ends = time.monotonic() + SITE_STARTS_WITHIN
        while _answers(port) is False:
            _must(site.poll() is None and time.monotonic() < ends, "the temporary site didn't start")
            time.sleep(0.05)
        yield
    finally:
        _stop(site)


def _answers(port: int) -> bool:
    try:
        socket.create_connection(("127.0.0.1", port), timeout=2).close()
    except OSError:
        return False
    return True


class _Browser:
    def __init__(self, port: int) -> None:
        self.address = f"http://127.0.0.1:{port}/api"
        # No proxy: these requests must never leave this computer.
        self.opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor(CookieJar()))

    def ask(self, path: str, body: dict | None = None) -> tuple[int, object]:
        request = urllib.request.Request(
            self.address + path, method="GET" if body is None else "POST",
            data=None if body is None else json.dumps(body).encode(),
            headers={"Content-Type": "application/json", "X-Requested-With": "SecurityHub"})
        try:
            with self.opener.open(request, timeout=30) as answer:
                status, found = answer.status, answer.read()
        except urllib.error.HTTPError as error:
            with error:
                status, found = error.code, error.read()
        try:
            return status, json.loads(found) if found else None
        except ValueError:  # an error page
            return status, None

    def get(self, path: str):
        status, found = self.ask(path)
        _must(status == 200, f"the temporary site answered {status} to {path}")
        return found


# -----------------------------------------
# What's in the copy
# -----------------------------------------

PHONE = "Rehearsal phone"
DOMAIN = "rehearsal.example"


def _person(database: Path) -> dict:
    """An owner to sign in as: one with two-step sign-in, if there is one."""
    connection = sqlite3.connect(backup._sqlite_uri(database, "ro"), uri=True)
    try:
        row = connection.execute(
            "SELECT id, workspace_id, email, two_step_enabled_at IS NOT NULL FROM users "
            "WHERE role = 'owner' AND is_active = 1 ORDER BY two_step_enabled_at IS NULL, id LIMIT 1").fetchone()
    finally:
        connection.close()
    _must(row, "there's no active owner account to sign in as")
    return dict(zip(("id", "workspace_id", "email", "two_step"), row))


def _add_made_up(database: Path, person: dict) -> None:
    """One of each kind of value, in case the real data has none. A dismissed reminder, too."""
    tables = models.Base.metadata.tables
    answers = {check.id: "done" for check in mobile_checks.CHECKS["iphone"]}
    first = next(iter(answers))
    answers[first] = "not_yet"
    now = models.utc_now()
    engine = create_engine(f"sqlite:///{database}", hide_parameters=True)
    try:
        with engine.begin() as connection:
            def add(table: str, **values) -> int:
                values["workspace_id"] = person["workspace_id"]
                return connection.execute(insert(tables[table]).values(**values)).inserted_primary_key[0]

            phone = add("mobile_devices", name=PHONE, kind="iphone", owner_user_id=person["id"])
            add("mobile_checks", mobile_device_id=phone, done=len(answers) - 1, not_done=1, answers=answers, checked_at=now)
            domain = add("domains", name=DOMAIN, verification_code="rehearsal")
            add("domain_scans", domain_id=domain, kind="basic", score=50, results=[
                {"key": "made-up", "title": "A made-up result", "severity": "low", "status": "fail",
                 "detail": "Nothing was looked up", "fix": "Nothing to do"}])
            add("audit_events", occurred_at=now, action=sealing.AUDIT_ACTION, summary="A made-up phone check",
                entity_type="phone", entity_id=str(phone), changes={sealing.AUDIT_FIELD: [None, answers]})
            add("reminder_states", user_id=person["id"], dismissed=True,
                key=f"phone:{phone}:fix:{_hash([first])}")
    finally:
        engine.dispose()


def _hash(ids: list[str]) -> str:
    import hashlib

    return hashlib.sha256(",".join(sorted(ids)).encode()).hexdigest()[:16]


def _only_added_to(whole: switch_on.Contents, original: switch_on.Contents) -> bool:
    return original.values.items() <= whole.values.items() and all(
        all(row in whole.rest[table] for row in rows) for table, rows in original.rest.items())


def _set_password(database: Path, person: dict, password: str) -> None:
    """Only in the copy. Their address counts as confirmed there, too: the summary email isn't sent otherwise."""
    connection = sqlite3.connect(database)
    try:
        with connection:
            connection.execute(
                "UPDATE users SET password_hash = ?, must_change_password = 0, two_step_last_step = NULL, "
                "email_confirmed_at = ?, email_confirmed_locally = 0 WHERE id = ?",
                (security.hash_password(password), models.utc_now().strftime("%Y-%m-%d %H:%M:%S.%f"), person["id"]))
    finally:
        connection.close()


# -----------------------------------------
# Using the temporary site
# -----------------------------------------

def _values(contents: switch_on.Contents, table: str) -> list:
    return [json.loads(value) for (name, _, _), value in contents.values.items() if name == table]


def _shows(shown, stored) -> bool:
    """Everything stored is there. A page may add to it, such as an empty field from a newer version."""
    if isinstance(stored, dict):
        return isinstance(shown, dict) and all(name in shown and _shows(shown[name], value) for name, value in stored.items())
    if isinstance(stored, list):
        return isinstance(shown, list) and len(shown) == len(stored) and all(map(_shows, shown, stored))
    return shown == stored


def _sign_in(browser: _Browser, person: dict, password: str, contents: switch_on.Contents, say) -> None:
    status, answer = browser.ask("/auth/login", {"email": person["email"], "password": password})
    _must(status == 200, f"signing in with the temporary password answered {status}")
    if not person["two_step"]:
        say("  ok  Signed in (this account doesn't use two-step sign-in)")
        return
    _must(answer == {"two_step_required": True}, "it didn't ask for a two-step code")
    _must(browser.ask("/devices")[0] == 401, "it let someone in before the two-step code")
    secret = json.loads(contents.values[("users", "two_step_secret", person["id"])])
    right = two_step.code_at(secret, two_step.current_step())
    wrong = str((int(right) + 500_000) % 1_000_000).zfill(6)
    _must(browser.ask("/auth/login/two-step", {"code": wrong})[0] == 400, "it accepted a wrong two-step code")
    status, _ = browser.ask("/auth/login/two-step", {"code": two_step.code_at(secret, two_step.current_step())})
    _must(status == 200, f"your authenticator's code answered {status}")
    say("  ok  Signed in with a two-step code made from your encrypted secret. A wrong code was refused")


def _look_around(browser: _Browser, person: dict, password: str, contents: switch_on.Contents, catcher: _Catcher, say) -> None:
    shown = 0
    for path, latest, field, table in (
        ("/devices", "latest_report", "checks", "device_reports"),
        ("/mobile-devices", "latest_check", "answers", "mobile_checks"),
        ("/domains", "latest_scan", "results", "domain_scans"),
    ):
        stored = _values(contents, table)
        for item in browser.get(path):
            if (found := item[latest]) is None:
                continue
            _must(not found["unreadable"], f"something on {path} couldn't be read")
            _must(any(_shows(found[field], one) for one in stored), f"{path} doesn't show what was stored")
            shown += 1
    _must(shown >= 2, "the Devices and Domain check pages were empty")
    say(f"  ok  Devices, phones and domains show their details ({shown} of them)")

    entries = [entry for entry in browser.get("/audit?limit=100")["items"] if entry["action"] == sealing.AUDIT_ACTION]
    _must(entries and all(entry["changes"][sealing.AUDIT_FIELD] in _values(contents, "audit_events") for entry in entries),
          "the audit log doesn't show the phone answers that were stored")
    _must(not [item for item in browser.get("/reminders")["items"] if item["kind"] == "phone_to_fix" and PHONE in item["title"]],
          "a dismissed reminder came back")
    say("  ok  The audit log shows its phone answers, and a dismissed reminder stayed dismissed")

    again = {"password": password}
    if person["two_step"]:  # the code used to sign in can't be used twice, and the next one is accepted already
        secret = json.loads(contents.values[("users", "two_step_secret", person["id"])])
        again["code"] = two_step.code_at(secret, two_step.current_step() + 1)
    status, found = browser.ask("/workspace/export", again)
    _must(status == 200, f"the temporary site answered {status} to the download")
    exported = json.dumps(found)
    _must("A made-up result" in exported and sealing.MARK not in exported, "the download isn't readable")
    _must(not any(secret in exported for secret in _values(contents, "users")), "the download holds a two-step secret")
    say("  ok  The workspace download is readable, without the two-step secret")

    status = browser.get("/backups")
    _must(status["encryption_fingerprint"] == data_key.load().fingerprint, "the Account page doesn't show the right fingerprint")
    code, made = browser.ask("/backups", {})
    _must(code == 201 and made["before_encryption"] is False, "a backup made now isn't encrypted")
    say("  ok  The Account page shows encryption on, and a new backup is encrypted")

    phone = next(item for item in browser.get("/mobile-devices") if item["name"] == PHONE)
    answers = {check.id: "done" for check in mobile_checks.CHECKS["iphone"]}
    code, _ = browser.ask(f"/mobile-devices/{phone['id']}/checks", {"answers": answers})
    _must(code == 201, f"saving a new phone check answered {code}")
    say("  ok  Saved a new phone check")

    code, _ = browser.ask("/email/test", {})
    _must(code == 204 and set(catcher.recipients) == {person["email"]}, "the summary email didn't reach the catcher")
    say("  ok  Sent a summary email, to the catcher only")


def _all_bytes(folder: Path, leave_out: set[Path]) -> bytes:
    return b"\0".join(path.read_bytes() for path in sorted(folder.rglob("*")) if path.is_file() and path not in leave_out)


# -----------------------------------------
# The whole thing
# -----------------------------------------

def _encrypt(database: Path) -> switch_on.Upgrade:
    upgrade = switch_on.Upgrade()
    with swap.site_stopped(database, private_copy=True):
        swap.change(database, upgrade.work, upgrade.check, private_copy=True)
    return upgrade


def _run(real: Path, folder: Path, password: str, port: int, say) -> None:
    pristine, database = folder / "original.db", folder / "security_hub.db"
    pristine.touch(mode=0o600)
    backup._copy_database(real, pristine)
    backup.verify_copy(pristine, real)
    backup.upgrade_file(pristine, switch_on.BEFORE)
    yours = switch_on.read(pristine, encrypted=False)
    database.touch(mode=0o600)
    shutil.copyfile(pristine, database)
    person = _person(database)
    _add_made_up(database, person)
    original = switch_on.read(database, encrypted=False)
    _must(_only_added_to(original, yours), "adding made-up values changed something else")
    say(f"  ok  Copied your database: {sum(map(len, yours.rest.values())):,} records. "
        "Added a made-up phone check and domain result to the copy")

    encrypted = _encrypt(database)
    counts = Counter(table for table, _, _ in yours.values)
    say(f"  ok  Encrypted {len(yours.values):,} values of yours and {len(original.values) - len(yours.values):,} made-up ones. "
        "All read back the same, and none was found in plain text")
    for table, number in counts.items():
        say(f"        {number:,} {switch_on.key_change.NAMES[table][number != 1]}")

    with swap.site_stopped(database, private_copy=True):
        switch_on.swap_in_undone(database, switch_on.read(database, encrypted=True), private_copy=True)
    undone = switch_on.read(database, encrypted=False)
    # Only the entries this added: an encryption that was undone earlier left its own.
    earlier = {row["id"] for row in original.rest["audit_events"]}
    undone.rest["audit_events"] = [
        row for row in undone.rest["audit_events"] if row["id"] in earlier or not row["action"].startswith("admin.encryption_")]
    key = data_key.load()
    for before, after in zip(original.rest["reminder_states"], undone.rest["reminder_states"]):
        if after["key"] == sealing.hide_reminder(key, before["key"]):
            after["key"] = before["key"]  # about a report that's gone, so it hides nothing either way
    _must(undone == original, "undoing it didn't give back exactly what was there")
    say("  ok  Undid it. Every record and value is exactly as in the original, apart from the 2 audit entries about it")

    _encrypt(database)
    say("  ok  Encrypted it again")

    _set_password(database, person, password)
    with _Catcher() as catcher:
        threading.Thread(target=catcher.serve_forever, daemon=True).start()
        try:
            settings = _settings(folder, database, catcher.server_address[1])
            with _site(port, settings):
                say("  ok  Started a temporary site that only this computer can reach")
                browser = _Browser(port)
                _sign_in(browser, person, password, original, say)
                _look_around(browser, person, password, original, catcher, say)
        finally:
            catcher.shutdown()

    now = switch_on.read(database, encrypted=True)  # raises if anything the site saved isn't encrypted
    _must(len(now.values) == len(original.values) + 2, "the new phone check wasn't saved")
    # What was there before, and what the site saved. Not reminder names as they are now: those are the protected ones.
    samples = {**encrypted.samples, **{
        (*place, "now"): pieces for place, pieces in switch_on._samples(now).items() if place[0] != "reminder_states"}}
    left = switch_on.search(samples, _all_bytes(folder, leave_out={pristine}))
    _must(not left, f"{len(left)} values could be read in the copy's files or its new backup")
    say("  ok  Searched the copy's files and its new backup. No value was found in plain text")

    before = backup.checksum(database)
    without_key = {name: value for name, value in settings.items() if name not in (data_key.KEY_VARIABLE, data_key.OLD_KEYS_VARIABLE)}
    site = _start(port, without_key | {data_key.FILE_VARIABLE: str(folder / "no.key")})
    try:
        refused = site.wait(timeout=SITE_STARTS_WITHIN) == 1
    except subprocess.TimeoutExpired:
        refused = False
    finally:
        _stop(site)
    _must(refused and backup.checksum(database) == before and not (folder / "no.key").exists(),
          "without the key, it should refuse to start and change nothing")
    say("  ok  Without the key, the site refused to start and changed nothing")


def _why(error: BaseException) -> str:
    if isinstance(error, KeyboardInterrupt):
        return "it was stopped"
    # Only messages written here, or by code that never puts a value in one.
    ours = (Failed, switch_on.NotProven, swap.SwapRefused, backup.BackupError, data_key.DataKeyError, sealing.Unreadable)
    return str(error) if isinstance(error, ours) else f"something unexpected went wrong ({type(error).__name__})"


def rehearse(say=print) -> int:
    real = backup.database_path()
    if not real.exists():
        raise backup.BackupError(f"There is no database at {real} yet.")
    if not switch_on.is_ahead_of(backup.existing_revision(real)):
        say("Encryption is on already, so there's nothing to rehearse.")
        return 1
    if problem := switch_on.key_problem():
        say(f"{problem}\nNothing was rehearsed, and your real database wasn't changed.")
        return 1

    _remove_leftovers()
    say(f"Your real database (only read): {real}")
    say(f"Your data key's fingerprint: {data_key.load().fingerprint}. {data_key.NOT_THE_KEY}")
    before = backup.checksum(real)
    password, port = secrets.token_urlsafe(24), _free_port()
    folder = Path(tempfile.mkdtemp(prefix=f"{_FOLDER}{os.getpid()}-"))  # only this account can open it
    problems = []
    try:
        _run(real, folder, password, port, say)
    except BaseException as error:  # Ctrl+C too: tidy up and say so
        problems.append(_why(error))
    finally:
        shutil.rmtree(folder, ignore_errors=True)

    if folder.exists():
        problems.append(f"the private copy couldn't be deleted. Delete this folder: {folder}")
    if _answers(port):
        problems.append("the temporary site is still running")
    if _password_works(real, password):
        problems.append("the temporary password got into your real database")
    if not problems:
        say("  ok  The temporary site, its password and the copy are gone")
    if backup.checksum(real) != before:
        problems.append(
            "your real database changed meanwhile. The rehearsal only reads it, so this is most likely Security Hub "
            "saving something. Close its pages in your browser and run this again")
    else:
        say("  ok  Your real database wasn't changed: its checksum is the same as before")

    for problem in problems:
        say(f"Problem: {problem}.")
    say("PASS" if not problems else "FAIL: don't switch encryption on yet.")
    return 1 if problems else 0


def _password_works(real: Path, password: str) -> bool:
    connection = sqlite3.connect(backup._sqlite_uri(real, "ro"), uri=True)
    try:
        hashes = [row[0] for row in connection.execute("SELECT password_hash FROM users")]
    finally:
        connection.close()
    return any(security.verify_password(stored, password) for stored in hashes)
