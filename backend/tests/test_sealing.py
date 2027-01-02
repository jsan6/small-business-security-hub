"""Encrypting and reading back (app/sealing.py)."""

import base64
import json
import logging

import pytest
from sqlalchemy import column as sa_column, insert, inspect, select, table as sa_table, text, update
from sqlalchemy.orm import Session

from app import data_key, deletion, models, sealing, serve, tenancy, two_step
from tests import databases

CHECKS = [{"id": "firewall", "title": "Firewall", "status": "fail", "evidence": "SECRET-EVIDENCE is off", "fix": "Turn it on"}]
SECRET = "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP"


@pytest.fixture
def key(monkeypatch, tmp_path):
    """A key of its own, read by the app the normal way."""
    made = data_key.new_key("mac")
    path = tmp_path / "data.key"
    path.write_text(made.text())
    monkeypatch.setenv(data_key.FILE_VARIABLE, str(path))
    monkeypatch.delenv(data_key.KEY_VARIABLE, raising=False)
    sealing.forget_keys()
    yield made
    sealing.forget_keys()


def use(engine, made: data_key.DataKey) -> None:
    with engine.begin() as connection:
        connection.execute(insert(models.EncryptionKey).values(
            version=made.version, label=made.label, fingerprint=made.fingerprint))


@pytest.fixture
def off(key):
    """Something is wrong: the database names no key."""
    engine = databases.new_database()
    with engine.begin() as connection:
        connection.execute(models.EncryptionKey.__table__.delete())
    with open_session(engine) as db:
        yield db
    engine.dispose()


@pytest.fixture
def on(off, key):
    use(off.get_bind(), key)
    return off


def open_session(engine) -> Session:
    db = Session(engine, autoflush=False)
    if db.scalar(select(models.Workspace.id)) is None:
        db.add(models.Workspace())
        db.commit()
    tenancy.use_workspace(db, db.scalar(select(models.Workspace.id)))
    return db


def add_everything(db: Session) -> dict:
    user = models.User(email="a@example.com", name="A", password_hash="x", role="owner", two_step_secret=SECRET)
    device = models.Device(name="Mac", platform="macos", model="M", os_name="macOS", os_version="26", token_hash="t")
    phone = models.MobileDevice(name="Phone", kind="iphone")
    domain = models.Domain(name="example.com", verification_code="v")
    db.add_all([user, device, phone, domain])
    db.flush()
    now = models.utc_now()
    items = {
        "users": user,
        "device_reports": models.DeviceReport(
            device_id=device.id, collected_at=now, checker_version="1", os_version="26",
            passed=0, failed=1, unknown=0, checks=CHECKS),
        "mobile_checks": models.MobileCheck(
            mobile_device_id=phone.id, done=0, not_done=1, answers={"SECRET-ANSWER": "not_yet"}),
        "domain_scans": models.DomainScan(domain_id=domain.id, kind="basic", results=[{"detail": "SECRET-RESULT"}]),
        "audit_events": models.AuditEvent(
            occurred_at=now, action=sealing.AUDIT_ACTION, summary="Self-checked",
            changes={"answers": [None, {"SECRET-AUDIT": "not_yet"}]}),
    }
    db.add_all(items.values())
    db.commit()
    return items


def add_plain(engine) -> None:
    """The same, stored readable, as the code from before encryption did. Written straight to the tables."""
    now = models.utc_now()
    rows = [
        ("workspaces", dict(id=1)),
        ("users", dict(id=1, email="a@example.com", name="A", password_hash="x", role="owner", two_step_secret=SECRET)),
        ("devices", dict(id=1, name="Mac", platform="macos", model="M", os_name="macOS", os_version="26", token_hash="t")),
        ("mobile_devices", dict(id=1, name="Phone", kind="iphone")),
        ("domains", dict(id=1, name="example.com", verification_code="v")),
        ("device_reports", dict(id=1, device_id=1, collected_at=now, checker_version="1", os_version="26",
                                passed=0, failed=1, unknown=0, checks=CHECKS)),
        ("mobile_checks", dict(id=1, mobile_device_id=1, done=0, not_done=1, answers={"SECRET-ANSWER": "not_yet"})),
        ("domain_scans", dict(id=1, domain_id=1, kind="basic", results=[{"detail": "SECRET-RESULT"}])),
        ("audit_events", dict(id=1, occurred_at=now, action=sealing.AUDIT_ACTION, summary="Self-checked",
                              changes={"answers": [None, {"SECRET-AUDIT": "not_yet"}]})),
    ]
    with engine.begin() as connection:
        for name, values in rows:
            table = models.Base.metadata.tables[name]
            if name == "workspaces":
                if connection.scalar(select(table.c.id)) is not None:
                    continue
            elif "workspace_id" in table.c:
                values["workspace_id"] = 1
            # Only the columns this version of the database has: later migrations add more.
            there = {column["name"] for column in inspect(connection).get_columns(name)}
            columns = [column for column in table.c if column.name in there]
            for column in columns:
                if column.name not in values and column.default is not None:
                    values[column.name] = column.default.arg(None) if column.default.is_callable else column.default.arg
            connection.execute(insert(sa_table(name, *(sa_column(c.name, c.type) for c in columns))).values(**values))


READ = {
    "users": ("two_step_secret", SECRET),
    "device_reports": ("checks", CHECKS),
    "mobile_checks": ("answers", {"SECRET-ANSWER": "not_yet"}),
    "domain_scans": ("results", [{"detail": "SECRET-RESULT"}]),
    "audit_events": ("changes", {"answers": [None, {"SECRET-AUDIT": "not_yet"}]}),
}
HIDDEN = [SECRET, "SECRET-EVIDENCE", "SECRET-ANSWER", "SECRET-RESULT", "SECRET-AUDIT"]


def raw(db: Session, table: str, column: str):
    """Exactly what's in the database."""
    return db.connection().execute(text(f"SELECT CAST({column} AS TEXT) FROM {table} ORDER BY id")).scalars().all()


def everything_stored(db: Session) -> str:
    return "\n".join(
        str(row) for table in models.Base.metadata.sorted_tables
        for row in db.connection().execute(text(f'SELECT * FROM "{table.name}"'))
    )


# -----------------------------------------
# One value
# -----------------------------------------

@pytest.mark.parametrize("value", ["text", "é 🔑 \n", "", [], {}, CHECKS, {"a": [None, True, 1.5]}, "x" * 100_000])
def test_a_value_reads_back_exactly(value):
    key = data_key.new_key("mac")
    stored = sealing.seal(value, key, "users", "two_step_secret", 7)
    assert sealing.unseal(stored, {1: key}, "users", "two_step_secret", 7) == value


def test_the_same_value_never_looks_the_same():
    """A nonce used twice with one key would break the encryption."""
    key = data_key.new_key("mac")
    stored = [sealing.seal("same", key, "t", "c", 1) for _ in range(2000)]
    nonces = {base64.urlsafe_b64decode(item.split(".")[2])[:sealing.NONCE_BYTES] for item in stored}
    assert len(nonces) == 2000


def test_another_key_is_refused():
    key, other = data_key.new_key("mac"), data_key.new_key("mac")
    stored = sealing.seal("value", key, "users", "two_step_secret", 7)
    with pytest.raises(sealing.Unreadable, match="the key is wrong"):
        sealing.unseal(stored, {1: other}, "users", "two_step_secret", 7)
    with pytest.raises(sealing.Unreadable, match="needs version 1"):
        sealing.unseal(stored, {}, "users", "two_step_secret", 7)


def test_every_changed_byte_is_refused():
    key = data_key.new_key("mac")
    stored = sealing.seal("value", key, "users", "two_step_secret", 7)
    head, body = stored.rpartition(".")[0], base64.urlsafe_b64decode(stored.rpartition(".")[2])
    for position in range(len(body)):
        changed = body[:position] + bytes([body[position] ^ 1]) + body[position + 1:]
        with pytest.raises(sealing.Unreadable):
            sealing.unseal(f"{head}.{base64.urlsafe_b64encode(changed).decode()}", {1: key}, "users", "two_step_secret", 7)


@pytest.mark.parametrize("damaged", ["shd1.", "shd1.1", "shd1.1.", "shd1.x.AAAA", "shd1.1.AAAA", "shd1.1.***", "shd1.².AAAA", "shd1.waiting"])
def test_a_damaged_value_is_refused(damaged):
    with pytest.raises(sealing.Unreadable):
        sealing.unseal(damaged, {1: data_key.new_key("mac")}, "users", "two_step_secret", 7)


@pytest.mark.parametrize("place", [
    ("users", "two_step_secret", 8), ("users", "name", 7), ("devices", "two_step_secret", 7),
])
def test_a_value_moved_somewhere_else_is_refused(place):
    key = data_key.new_key("mac")
    stored = sealing.seal("value", key, "users", "two_step_secret", 7)
    with pytest.raises(sealing.Unreadable, match="changed or moved"):
        sealing.unseal(stored, {1: key}, *place)


def test_a_changed_key_version_is_refused():
    """The same key under two numbers: only the authenticated number can tell."""
    key = data_key.new_key("mac")
    stored = sealing.seal("value", key, "t", "c", 1).replace("shd1.1.", "shd1.2.")
    same_key = data_key.DataKey("mac", 2, key.material)
    with pytest.raises(sealing.Unreadable):
        sealing.unseal(stored, {1: key, 2: same_key}, "t", "c", 1)


def test_problems_never_hold_the_value_or_the_key():
    key = data_key.new_key("mac")
    stored = sealing.seal("SECRET-VALUE", key, "t", "c", 1)
    with pytest.raises(sealing.Unreadable) as error:
        sealing.unseal(stored, {1: key}, "t", "c", 2)
    assert error.value.__cause__ is None and error.value.__suppress_context__  # no original error to show either
    shown = str(error.value)
    assert shown == "t.c, record 2: the key is wrong, or the value was changed or moved"


# -----------------------------------------
# A database that names no key
# -----------------------------------------

def test_nothing_is_saved_readable_if_no_key_is_named(off):
    with pytest.raises(sealing.SealingError, match="Nothing was saved") as error:
        add_everything(off)
    assert SECRET not in str(error.value)
    off.rollback()
    assert not [hidden for hidden in HIDDEN if hidden in everything_stored(off)]
    assert off.scalar(select(models.User.id)) is None


def test_a_readable_value_is_refused_if_no_key_is_named(off):
    add_plain(off.get_bind())
    for table, (field, _) in READ.items():
        if table != "audit_events":
            model = {mapper.class_.__tablename__: mapper.class_ for mapper in models.Base.registry.mappers}[table]
            with pytest.raises(sealing.Unreadable, match="should be"):
                getattr(off.scalar(select(model)), field)
    assert off.scalar(select(models.AuditEvent)).changes == {"answers": [None, "can't be read"]}


def test_the_migration_adds_one_empty_table_and_changes_nothing_else(key):
    from alembic import command

    from tests.conftest import alembic_config

    engine = databases.blank_database()

    def go(to, up=True):
        with engine.begin() as connection:
            config = alembic_config()
            config.attributes["connection"] = connection
            (command.upgrade if up else command.downgrade)(config, to)

    def contents():
        with engine.connect() as connection:
            tables = sorted(set(inspect(connection).get_table_names()) - {"alembic_version", "encryption_keys"})
            return {name: [tuple(map(str, row)) for row in connection.execute(text(f'SELECT * FROM "{name}" ORDER BY id'))]
                    for name in tables}

    go("c41f7a9e2d63")
    add_plain(engine)
    before = contents()
    assert SECRET in str(before["users"])

    go("d6b0f3a8c251")
    with engine.connect() as connection:
        assert connection.execute(text("SELECT COUNT(*) FROM encryption_keys")).scalar() == 0
    assert contents() == before
    go("-1", up=False)
    assert contents() == before
    with engine.connect() as connection:
        assert "encryption_keys" not in inspect(connection).get_table_names()
    go("d6b0f3a8c251")
    assert contents() == before

    # Once there's something encrypted, going back would make it unreadable.
    use(engine, key)
    with pytest.raises(RuntimeError, match="Refused: encryption is on"):
        go("-1", up=False)
    with engine.connect() as connection:
        assert connection.execute(text("SELECT COUNT(*) FROM encryption_keys")).scalar() == 1
    engine.dispose()


# -----------------------------------------
# On
# -----------------------------------------

def test_everything_saved_is_encrypted_and_reads_back(on):
    items = add_everything(on)
    stored = everything_stored(on)
    assert not [hidden for hidden in HIDDEN if hidden in stored]
    for table, (field, value) in READ.items():
        assert getattr(items[table], field) == value
        assert "shd1.1." in raw(on, table, field)[0]
    on.expire_all()
    for table, (field, value) in READ.items():
        assert getattr(items[table], field) == value


@pytest.mark.skipif(databases.ON_POSTGRESQL, reason="Reads the SQLite file")
def test_the_database_file_never_held_the_plain_values(on):
    add_everything(on)
    path = on.get_bind().url.database
    on.close()
    contents = open(path, "rb").read()
    assert b"shd1.1." in contents
    assert not [hidden for hidden in HIDDEN if hidden.encode() in contents]


def test_the_plain_value_is_never_even_sent_to_the_database(on):
    """Not for a moment inside a transaction: a database's own logs could keep it."""
    from sqlalchemy import event

    sent = []
    event.listen(on.get_bind(), "before_cursor_execute", lambda c, cur, statement, parameters, *rest: sent.append(str(parameters)))
    items = add_everything(on)
    items["users"].two_step_secret = SECRET + "AA"
    on.commit()
    assert not [hidden for hidden in HIDDEN if hidden in "".join(sent)]


def test_changing_and_clearing_a_value(on):
    user = add_everything(on)["users"]
    first = raw(on, "users", "two_step_secret")
    user.two_step_secret = "NEWSECRET"
    assert user.two_step_secret == "NEWSECRET"  # before it's saved, too
    on.commit()
    assert user.two_step_secret == "NEWSECRET"
    assert raw(on, "users", "two_step_secret") != first and "NEWSECRET" not in everything_stored(on)

    stored = raw(on, "users", "two_step_secret")
    user.name = "Someone else"  # saving something else leaves it alone
    on.commit()
    assert raw(on, "users", "two_step_secret") == stored

    user.two_step_secret = None
    on.commit()
    assert user.two_step_secret is None and raw(on, "users", "two_step_secret") == [None]


def test_other_audit_entries_stay_searchable(on):
    on.add(models.AuditEvent(occurred_at=models.utc_now(), action="risk.create", summary="s",
                             changes={"title": [None, "A risk"], "answers": "shd1.looks like one"}))
    on.commit()
    event = on.scalar(select(models.AuditEvent))
    assert event.changes == {"title": [None, "A risk"], "answers": "shd1.looks like one"}
    assert "A risk" in raw(on, "audit_events", "changes")[0]


def test_a_value_copied_into_another_record_is_refused(on):
    """The attack: give someone else's account a two-step secret you know."""
    add_everything(on)
    other = models.User(email="b@example.com", name="B", password_hash="x", role="member", two_step_secret="OTHER")
    on.add(other)
    on.commit()
    copied = on.scalar(select(models.User.two_step_secret_stored).where(models.User.email == "a@example.com"))
    on.execute(update(models.User.__table__).where(models.User.id == other.id).values(two_step_secret=copied))
    on.commit()
    with pytest.raises(sealing.Unreadable, match="changed or moved"):
        _ = other.two_step_secret


def test_a_plain_value_is_refused_once_its_on(on):
    user = add_everything(on)["users"]
    on.execute(update(models.User.__table__).values(two_step_secret="PLANTED"))
    on.commit()
    with pytest.raises(sealing.Unreadable, match="should be"):
        _ = user.two_step_secret


def test_without_the_right_key_nothing_is_saved_in_plain_text(on, tmp_path, monkeypatch):
    for text_in_file in (data_key.new_key("mac").text(), None):
        path = tmp_path / "other.key"
        path.unlink(missing_ok=True)
        if text_in_file:
            path.write_text(text_in_file)
        monkeypatch.setenv(data_key.FILE_VARIABLE, str(path))
        sealing.forget_keys()
        with pytest.raises(sealing.SealingError, match="Nothing was saved") as error:
            add_everything(on)
        assert SECRET not in str(error.value)
        on.rollback()
        assert not [hidden for hidden in HIDDEN if hidden in everything_stored(on)]


# -----------------------------------------
# When a value can't be read
# -----------------------------------------

@pytest.fixture
def lost(on, monkeypatch, tmp_path):
    """Everything encrypted, and then a different key."""
    items = add_everything(on)
    (tmp_path / "different.key").write_text(data_key.new_key("mac").text())
    monkeypatch.setenv(data_key.FILE_VARIABLE, str(tmp_path / "different.key"))
    sealing.forget_keys()
    return on, items


def test_pages_say_so_instead_of_failing(lost, caplog, monkeypatch):
    from app import devices, domains_api, mobile_api, reminders

    monkeypatch.setattr(sealing.logger, "disabled", False)  # running migrations in a test turns loggers off
    db, items = lost
    user = items["users"]
    with caplog.at_level(logging.WARNING, logger="security_hub"):
        for page, part in (
            (devices._read(db, db.scalar(select(models.Device))), "latest_report"),
            (mobile_api._read(db, db.scalar(select(models.MobileDevice)), user), "latest_check"),
            (domains_api._read(db, db.scalar(select(models.Domain))), "latest_scan"),
        ):
            assert page[part]["unreadable"] is True
        assert reminders._failing_devices(db, user) == []
        assert items["audit_events"].changes == {"answers": [None, "can't be read"]}
        exported = deletion.export_workspace(db, tenancy.workspace_id(db))["tables"]
    assert exported["device_reports"][0]["checks"] == exported["domain_scans"][0]["results"] == "can't be read"
    assert exported["mobile_checks"][0]["answers"] == "can't be read"
    assert "device_reports.checks, record" in caplog.text
    assert "shd1." not in json.dumps(exported) + caplog.text


def test_the_download_is_readable_and_leaves_the_two_step_secret_out(on):
    add_everything(on)
    exported = deletion.export_workspace(on, tenancy.workspace_id(on))["tables"]
    for table, (field, value) in READ.items():
        if table != "users":
            assert exported[table][0][field] == value
    assert "two_step_secret" not in exported["users"][0]


def test_an_unreadable_secret_leaves_two_step_on_and_recovery_codes_working(lost):
    db, items = lost
    user = items["users"]
    user.two_step_enabled_at = models.utc_now()
    code = two_step.new_recovery_codes(db, user)[0]
    db.commit()
    assert two_step.enabled(user)  # never just off
    assert two_step.check_code(db, user, two_step.code_at(SECRET, two_step.current_step())) is None
    assert "Use a recovery code" in two_step.wrong_code(user)
    assert two_step.check_code(db, user, code) == "recovery"
    two_step.turn_off(db, user)
    db.commit()
    assert not two_step.enabled(user)


def test_an_ordinary_wrong_code_says_what_it_always_did(on):
    user = add_everything(on)["users"]
    assert two_step.wrong_code(user) == two_step.WRONG_CODE


# -----------------------------------------
# Starting the site
# -----------------------------------------

def test_the_site_starts_only_with_a_key_named_and_the_right_one_here(off, key, monkeypatch, tmp_path):
    assert "should be encrypted" in sealing.why_not_ready(off)
    monkeypatch.setenv(data_key.FILE_VARIABLE, str(tmp_path / "none.key"))
    assert "should be encrypted" in sealing.why_not_ready(off)
    monkeypatch.setenv(data_key.FILE_VARIABLE, str(tmp_path / "data.key"))
    use(off.get_bind(), key)
    assert sealing.why_not_ready(off) is None


def test_the_site_wont_start_with_a_wrong_or_missing_key(on, key, monkeypatch, tmp_path, capsys):
    import socket

    import uvicorn

    from app import backup, database

    monkeypatch.setattr(uvicorn, "run", lambda *args, **kwargs: pytest.fail("started"))
    monkeypatch.setattr(backup, "prepare_database", lambda: [])
    monkeypatch.setattr(database, "SessionLocal", lambda: Session(on.get_bind()))
    (tmp_path / "index.html").write_text("x")
    monkeypatch.setenv("FRONTEND_DIST", str(tmp_path))
    path, wrong = tmp_path / "another.key", data_key.new_key("mac")
    monkeypatch.setenv(data_key.FILE_VARIABLE, str(path))

    for contents, says in ((None, "no data key"), (wrong.text(), wrong.fingerprint), ("SHKEY-oops", "can't be used")):
        path.unlink(missing_ok=True)
        if contents:
            path.write_text(contents)
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = str(probe.getsockname()[1])
        assert serve.main(["--port", port, "--no-browser", "--no-auto-backup"]) == 1
        shown = capsys.readouterr().err
        assert "Can't start" in shown and key.fingerprint in shown and says in shown
        assert "Put your saved copy" in shown
        assert path.exists() == bool(contents)  # a new key is never made over encrypted data
        for secret in (key.text(), wrong.text()):
            assert secret.split("-")[3] not in shown


# -----------------------------------------
# Nothing forgotten
# -----------------------------------------

# Every text column has to be listed, so a new one can't be added without
# deciding: encrypt it (sealing.py), hash it, or leave it readable (docs/decisions.md, 3).
ENCRYPTED = {"users.two_step_secret", "device_reports.checks", "mobile_checks.answers", "domain_scans.results",
             "bad_days.answers", "online_accounts.details", "breach_watches.details", "guide_progress.details", "device_apps.apps", "leavings.details", "audit_events.changes"}  # of changes, only phone answers
HASHED = {"users.password_hash", "recovery_codes.code_hash", "user_sessions.id", "invites.token_hash",
          "signup_links.token_hash", "devices.token_hash", "device_pairing_codes.code_hash",
          "email_preferences.unsubscribe_hashes", "email_codes.code_hash", "email_codes.browser_hash",
          "helper_links.code_hash"}
ENCRYPTED |= {"network_devices.seen", "network_people.name", "network_door_checks.results", "server_door_checks.results"}
READABLE = {
    "assets": "name asset_type manufacturer model operating_system os_version owner criticality status notes",
    "control_assessments": "control_key title status evidence_status notes",
    "risks": "title description likelihood impact status action",
    "remediation_actions": "title description owner priority status control_key",
    "users": "email name role",
    "network_homes": "answers",  # the router's brand, how many devices and of which types
    "network_macs": "state checker_version",
    "network_scans": "state problem",
    "network_door_checks": "state problem",
    "network_devices": "kind answer steps",
    "audit_events": "actor_email action entity_type entity_id summary ip_address user_agent",
    "login_events": "outcome ip_address browser os device_type city country",
    "workspace_settings": "profile name country",
    "reminder_states": "key",
    "guide_progress": "guide",
    "calendar_items": "key",
    "certificate_watches": "problem",
    "devices": "name platform model os_name os_version",
    "device_reports": "checker_version os_version",
    "invites": "role label",
    "domains": "name verification_code",
    "domain_scans": "kind",
    "mobile_devices": "name kind",
    "mobile_checks": "os_version",
    "email_preferences": "time_zone last_week last_error",
    "signup_links": "label",
    "feedback": "account_type page message status",
    "usage_events": "event",
    "page_counts": "name",  # a page's, from a fixed list
    "deleted_workspaces": "method",
    "encryption_keys": "label fingerprint",
    "email_codes": "purpose new_address",
}


def test_every_text_column_has_been_decided():
    from sqlalchemy import JSON, String

    found = {
        f"{table.name}.{column.name}" for table in models.Base.metadata.sorted_tables for column in table.columns
        if isinstance(column.type, (String, JSON))
    }
    readable = {f"{table}.{name}" for table, names in READABLE.items() for name in names.split()}
    assert not (ENCRYPTED & HASHED or ENCRYPTED & readable or HASHED & readable)
    assert found == ENCRYPTED | HASHED | readable
