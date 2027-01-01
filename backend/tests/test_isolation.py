"""Workspace isolation: one customer must never see or change another's data.

Two workspaces, A and B, are created through the real sign-up route on a
database of their own, each with data in every feature. A's people then try
to list, read, change and delete B's records, and A's device tries to report
into B. Everything must behave as if B's records didn't exist (404).
"""

import re
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app import app_watch, auth, devices, domains_api, invites, models, tenancy
from app.database import get_db
from app.main import app
from app.security import login_limiter
from tests.conftest import BACKEND_DIR, CSRF_HEADERS
from tests.databases import new_database
from tests.test_devices import REPORT

PASSWORD = "a long and unusual passphrase"


class NoNetwork:
    """Domain checks must never get as far as the network in these tests."""

    def __getattr__(self, name):
        raise AssertionError(f"domain network used: {name}")


def account(letter: str) -> dict:
    return {"name": f"Owner {letter}", "email": f"owner.{letter.lower()}@example.com", "password": PASSWORD}


@pytest.fixture(scope="module")
def world():
    """Workspaces A and B on their own database, with sign-up open."""
    engine = new_database()
    IsolatedSession = sessionmaker(bind=engine, autoflush=False)

    def isolated_db():
        db = IsolatedSession()
        try:
            yield db
        finally:
            db.close()

    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("SECURITY_HUB_HOSTED", "1")
        patch.setenv("SIGNUP_MODE", "open")  # these tests sign up freely
        app.dependency_overrides[get_db] = isolated_db
        app.dependency_overrides[domains_api.get_domain_network] = NoNetwork
        for limiter in (login_limiter, auth.signup_limiter, devices.pairing_limiter, invites.invite_limiter):
            limiter.reset()
        try:
            with TestClient(app, headers=CSRF_HEADERS) as a, TestClient(app, headers=CSRF_HEADERS) as b, \
                    TestClient(app, headers=CSRF_HEADERS) as a_member:
                data = {"A": _fill(a, "A"), "B": _fill(b, "B")}
                member = data["A"]["member_email"]
                assert a_member.post("/auth/login", json={"email": member, "password": "temporary pass 123"}).status_code == 200
                a_member.post("/auth/change-password", json={
                    "current_password": "temporary pass 123", "new_password": PASSWORD,
                })
                yield {"a": a, "b": b, "a_member": a_member, "data": data, "Session": IsolatedSession}
        finally:
            app.dependency_overrides.pop(get_db, None)
            app.dependency_overrides.pop(domains_api.get_domain_network, None)
            for limiter in (login_limiter, auth.signup_limiter, devices.pairing_limiter, invites.invite_limiter):
                limiter.reset()
            engine.dispose()


def _fill(client: TestClient, letter: str) -> dict:
    """Sign up and add one of everything. Every title carries a marker like "secret-B"."""
    mark = f"secret-{letter}"
    assert client.post("/auth/signup", json=account(letter)).status_code == 201
    client.patch("/workspace", json={"name": f"{mark} workspace"})

    asset = client.post("/assets", json={"name": f"{mark} laptop", "asset_type": "Laptop"}).json()
    assessment = client.post("/assessments", json={
        "control_key": "AC-01", "title": f"{mark} MFA", "status": "in_place",
    }).json()
    risk = client.post("/risks", json={
        "title": f"{mark} risk", "description": f"{mark} details", "likelihood": "high", "impact": "high",
    }).json()
    action = client.post("/remediation", json={
        "title": f"{mark} fix", "risk_id": risk["id"], "due_date": str(date.today() - timedelta(days=3)),
    }).json()
    member_email = f"member.{letter.lower()}@example.com"
    member = client.post("/users", json={
        "name": f"{mark} member", "email": member_email, "temporary_password": "temporary pass 123",
    }).json()

    code = client.post("/devices/pairing-codes").json()["code"]
    report = {**REPORT, "device": {**REPORT["device"], "model": f"{mark} MacBook"}, "apps": [{"key": "chrome", "version": f"1-{mark}"}]}
    paired = TestClient(app, headers=CSRF_HEADERS).post("/devices/pair", json={"code": code, "report": report}).json()
    unused_code = client.post("/devices/pairing-codes").json()["code"]
    invite = client.post("/invites", json={"label": f"{mark} invite"}).json()
    domain = client.post("/domains", json={"name": f"{mark}.example-shop.com"}).json()
    phone = client.post("/mobile-devices", json={"name": f"{mark} iPhone", "kind": "iphone"}).json()
    online = client.post("/online-accounts", json={"kind": "bank", "name": f"{mark} bank"}).json()

    for item in (asset, assessment, risk, action, member, paired):
        assert "id" in item or "device_id" in item, item
    return {
        "asset": asset["id"], "assessment": assessment["id"], "risk": risk["id"], "action": action["id"],
        "user": member["id"], "member_email": member_email, "device": paired["device_id"],
        "token": paired["token"], "unused_code": unused_code, "mark": mark,
        "invite": invite["id"], "invite_token": invite["token"], "domain": domain["id"],
        "phone": phone["id"], "online": online["id"],
    }


LISTS = [
    "/assets", "/assessments", "/risks", "/remediation", "/devices", "/users", "/audit",
    "POST /audit/export.csv", "/reminders", "/overview", "/dashboard", "/workspace", "/auth/me", "/invites",
    "/domains", "/mobile-devices", "/network", "/online-accounts",
]


# -----------------------------------------
# Listing
# -----------------------------------------

@pytest.mark.parametrize("path", LISTS)
def test_lists_show_only_your_own_workspace(world, path):
    def ask(client):
        if path.startswith("POST "):  # a download, which asks for the password again
            return client.post(path[5:], json={"password": PASSWORD})
        return client.get(path)

    a = ask(world["a"])
    assert a.status_code == 200, a.text
    # Case-insensitive: domain names are stored in lower case.
    assert "secret-b" not in a.text.lower()
    b = ask(world["b"])
    assert "secret-a" not in b.text.lower()

    # Not vacuous: each side does see its own data where the page shows text.
    if path not in ("/overview", "/dashboard", "/auth/me", "/reminders"):
        assert "secret-a" in a.text.lower() and "secret-b" in b.text.lower()


def test_members_see_only_their_own_workspace(world):
    for path in ("/assets", "/risks", "/remediation", "/devices", "/overview", "/workspace"):
        response = world["a_member"].get(path)
        assert response.status_code == 200
        assert "secret-B" not in response.text


def test_dashboard_counts_only_your_own_records(world):
    world["b"].post("/assets", json={"name": "secret-B extra", "asset_type": "Phone", "criticality": "high"})
    a = world["a"].get("/dashboard").json()
    assert a["assets_tracked"] == 1
    assert a["high_criticality_assets"] == 0
    assert a["open_risks"] == 1


def test_score_and_history_are_per_workspace(world):
    # Make B's score very different from A's.
    for key in ("AC-02", "AC-03", "AC-04", "DV-01", "DV-02", "DV-03", "DV-04"):
        world["b"].post("/assessments", json={"control_key": key, "title": "secret-B", "status": "in_place"})
    a = world["a"].get("/overview").json()
    b = world["b"].get("/overview").json()
    assert a["score"]["controls_in_place"] == 1
    assert b["score"]["controls_in_place"] == 8

    # A's history is exactly A's own snapshots.
    with world["Session"]() as db, tenancy.unscoped(db):
        a_ws = db.scalar(select(models.User.workspace_id).where(models.User.email == "owner.a@example.com"))
        a_scores = db.scalars(
            select(models.ScoreSnapshot.score).where(models.ScoreSnapshot.workspace_id == a_ws)
            .order_by(models.ScoreSnapshot.recorded_at, models.ScoreSnapshot.id)
        ).all()
        all_snapshots = db.scalar(select(func.count()).select_from(models.ScoreSnapshot))
    assert [point["score"] for point in a["history"]] == a_scores
    assert all_snapshots > len(a_scores)


# -----------------------------------------
# Reading, changing and deleting by id
# -----------------------------------------

def _attempts(b: dict) -> list[tuple[str, str, dict | None]]:
    return [
        ("GET", f"/assets/{b['asset']}", None),
        ("PATCH", f"/assets/{b['asset']}", {"name": "taken over"}),
        ("DELETE", f"/assets/{b['asset']}", None),
        ("PATCH", f"/assessments/{b['assessment']}", {"status": "not_in_place"}),
        ("DELETE", f"/assessments/{b['assessment']}", None),
        ("PATCH", f"/risks/{b['risk']}", {"status": "mitigated"}),
        ("DELETE", f"/risks/{b['risk']}", None),
        ("PATCH", f"/remediation/{b['action']}", {"status": "done"}),
        ("DELETE", f"/remediation/{b['action']}", None),
        ("PATCH", f"/devices/{b['device']}", {"name": "taken over"}),
        ("DELETE", f"/devices/{b['device']}", None),
        ("PATCH", f"/users/{b['user']}", {"name": "taken over"}),
        ("POST", f"/users/{b['user']}/reset-password", {"temporary_password": "temporary pass 456"}),
        ("DELETE", f"/users/{b['user']}", None),
        ("DELETE", f"/invites/{b['invite']}", None),
        ("POST", f"/domains/{b['domain']}/verify", None),
        ("POST", f"/domains/{b['domain']}/scans", {"kind": "basic"}),
        ("DELETE", f"/domains/{b['domain']}", None),
        ("PATCH", f"/mobile-devices/{b['phone']}", {"name": "taken over"}),
        ("POST", f"/mobile-devices/{b['phone']}/checks", {"answers": {"passcode": "done"}}),
        ("DELETE", f"/mobile-devices/{b['phone']}", None),
        ("PATCH", f"/online-accounts/{b['online']}", {"name": "taken over"}),
        ("DELETE", f"/online-accounts/{b['online']}", None),
    ]


@pytest.mark.parametrize("index", range(21))
def test_another_workspaces_records_are_not_found(world, index):
    method, path, body = _attempts(world["data"]["B"])[index]
    response = world["a"].request(method, path, json=body)
    assert response.status_code == 404, (method, path, response.text)

    # Exactly the answer for an id that doesn't exist, so ids can't be probed.
    missing = path.replace(f"/{path.split('/')[2]}", "/999999", 1)
    assert world["a"].request(method, missing, json=body).json() == response.json()


def test_nothing_of_b_changed(world):
    b = world["data"]["B"]
    client = world["b"]
    assert client.get(f"/assets/{b['asset']}").json()["name"] == "secret-B laptop"
    assert {r["id"]: r["status"] for r in client.get("/risks").json()}[b["risk"]] == "open"
    assert {r["id"]: r["status"] for r in client.get("/remediation").json()}[b["action"]] == "todo"
    assert {a["id"]: a["status"] for a in client.get("/assessments").json()}[b["assessment"]] == "in_place"
    assert any(d["id"] == b["device"] and d["name"] == "secret-B MacBook" for d in client.get("/devices").json())
    assert any(u["id"] == b["user"] and u["name"] == "secret-B member" for u in client.get("/users").json())
    assert [d["id"] for d in client.get("/domains").json()] == [b["domain"]]
    phones = client.get("/mobile-devices").json()
    assert [(d["id"], d["name"], d["latest_check"]) for d in phones] == [(b["phone"], "secret-B iPhone", None)]
    assert client.get("/domains").json()[0]["latest_scan"] is None
    # B's member still has their own password (A's reset was refused).
    with TestClient(app, headers=CSRF_HEADERS) as member:
        signed_in = member.post("/auth/login", json={"email": b["member_email"], "password": "temporary pass 123"})
        assert signed_in.status_code == 200


def test_remediation_cannot_link_to_another_workspaces_risk(world):
    b_risk = world["data"]["B"]["risk"]
    a_action = world["data"]["A"]["action"]
    created = world["a"].post("/remediation", json={"title": "link", "risk_id": b_risk})
    changed = world["a"].patch(f"/remediation/{a_action}", json={"risk_id": b_risk})
    missing = world["a"].post("/remediation", json={"title": "link", "risk_id": 999999})
    assert created.status_code == changed.status_code == missing.status_code == 422
    assert created.json()["detail"] == f"Risk {b_risk} does not exist"


def test_audit_log_filters_cannot_reach_another_workspace(world):
    b = world["data"]["B"]
    for params in (
        {"entity_type": "asset", "entity_id": str(b["asset"])},
        {"actor_user_id": b["user"]},
        {"q": "secret-B"},
        {"category": "device"},
    ):
        items = world["a"].get("/audit", params=params).json()["items"]
        assert all("secret-B" not in str(event) for event in items), params
        assert all(event["entity_id"] != str(b["asset"]) or event["entity_type"] != "asset" for event in items)


def test_failed_sign_in_shows_only_in_that_accounts_workspace(world):
    with TestClient(app, headers=CSRF_HEADERS) as stranger:
        stranger.post("/auth/login", json={"email": "owner.b@example.com", "password": "wrong password here"})
    login_limiter.reset()
    b_events = world["b"].get("/audit", params={"category": "auth"}).json()["items"]
    a_events = world["a"].get("/audit", params={"category": "auth"}).json()["items"]
    assert any(e["action"] == "auth.login_failed" and e["actor_email"] == "owner.b@example.com" for e in b_events)
    assert not any(e["actor_email"] == "owner.b@example.com" for e in a_events)


def test_the_app_bell_is_only_about_your_own_macs(world, monkeypatch):
    listed = {"id": "CVE-2026-20001", "name": "Made up", "added": date.today() - timedelta(days=5)}
    monkeypatch.setattr(app_watch, "_newest_since", lambda *_: listed)
    for mine, theirs in (("a", "b"), ("b", "a")):
        apps = [item for item in world[mine].get("/reminders").json()["items"] if item["kind"] == "app_weakness"]
        assert len(apps) == 1 and f"secret-{mine}" in apps[0]["title"].lower() and f"secret-{theirs}" not in str(apps).lower()


def test_reminders_are_per_workspace(world):
    a = world["a"].get("/reminders").json()["items"]
    titles = " ".join(item["title"] for item in a)
    assert "secret-A fix" in titles
    assert "secret-B" not in titles
    # Dismissing B's reminder key from A changes nothing for B.
    b_items = world["b"].get("/reminders").json()["items"]
    key = next(item["key"] for item in b_items if "secret-B fix" in item["title"])
    world["a"].post("/reminders/dismiss", json={"key": key})
    assert any(item["key"] == key for item in world["b"].get("/reminders").json()["items"])


# -----------------------------------------
# Devices
# -----------------------------------------

def _report_counts(world) -> dict[int, int]:
    with world["Session"]() as db, tenancy.unscoped(db):
        return dict(db.execute(
            select(models.DeviceReport.device_id, func.count()).group_by(models.DeviceReport.device_id)
        ).all())


def test_a_device_token_reports_only_into_its_own_workspace(world):
    a, b = world["data"]["A"], world["data"]["B"]
    before = _report_counts(world)
    with TestClient(app, headers=CSRF_HEADERS) as checker:
        sent = checker.post("/devices/reports", json=REPORT, headers={"Authorization": f"Bearer {a['token']}"})
        assert sent.status_code == 201
        assert sent.json()["device_id"] == a["device"]

        # The report format has no way to name another device or workspace.
        for extra in ({"device_id": b["device"]}, {"workspace_id": 2}):
            sneaky = checker.post("/devices/reports", json={**REPORT, **extra},
                                  headers={"Authorization": f"Bearer {a['token']}"})
            assert sneaky.status_code == 422
    after = _report_counts(world)
    assert after[a["device"]] == before[a["device"]] + 1
    assert after[b["device"]] == before[b["device"]]


def test_device_rows_carry_their_workspace(world):
    with world["Session"]() as db, tenancy.unscoped(db):
        owners = dict(db.execute(select(models.User.email, models.User.workspace_id)).all())
        a_ws, b_ws = owners["owner.a@example.com"], owners["owner.b@example.com"]
        assert a_ws != b_ws
        for model in (models.Device, models.DeviceReport, models.DevicePairingCode):
            by_ws = dict(db.execute(select(model.workspace_id, func.count()).group_by(model.workspace_id)).all())
            assert set(by_ws) == {a_ws, b_ws}, model.__name__


def test_a_pairing_code_pairs_into_the_workspace_that_made_it(world):
    b = world["data"]["B"]
    with TestClient(app, headers=CSRF_HEADERS) as checker:
        report = {**REPORT, "device": {**REPORT["device"], "model": "secret-B second Mac"}}
        paired = checker.post("/devices/pair", json={"code": b["unused_code"], "report": report})
    assert paired.status_code == 201
    assert "secret-B second Mac" in world["b"].get("/devices").text
    assert "secret-B second Mac" not in world["a"].get("/devices").text


def test_an_invite_link_joins_the_workspace_that_made_it(world):
    b = world["data"]["B"]
    assert "secret-B invite" in world["b"].get("/invites").text
    with TestClient(app, headers=CSRF_HEADERS) as newcomer:
        preview = newcomer.post("/invites/check", json={"token": b["invite_token"]})
        assert preview.json()["workspace_name"] == "secret-B workspace"
        joined = newcomer.post("/invites/accept", json={
            "token": b["invite_token"], "name": "Joined B", "email": "joined.b@example.com", "password": PASSWORD,
        })
        assert joined.status_code == 201, joined.text
        assert "secret-B laptop" in newcomer.get("/assets").text
        assert "secret-A" not in newcomer.get("/assets").text
    assert "joined.b@example.com" in world["b"].get("/users").text
    assert "joined.b@example.com" not in world["a"].get("/users").text


def test_sign_in_history_stays_in_its_workspace(world):
    a, b, a_member = world["a"], world["b"], world["a_member"]
    a_view = a.get("/sign-ins").json()
    emails = {item["user_email"] for item in a_view["items"]}
    assert "owner.a@example.com" in emails and world["data"]["A"]["member_email"] in emails
    assert not any("owner.b" in (e or "") or ".b@" in (e or "") for e in emails)
    assert "owner.b@example.com" not in a.get("/sign-ins").text
    assert "owner.a@example.com" not in b.get("/sign-ins").text

    # A member sees only their own, and not the workspace view.
    assert a_member.get("/sign-ins").status_code == 403
    member_ids = {e["id"] for e in a_member.get("/auth/sign-ins").json()}
    owner_ids = {e["id"] for e in a.get("/auth/sign-ins").json()}
    assert member_ids and owner_ids and not member_ids & owner_ids
    b_ids = {e["id"] for e in b.get("/sign-ins").json()["items"]}
    assert not (member_ids | owner_ids) & b_ids

    # A failed attempt on an email with no account is shown to no workspace.
    with TestClient(app, headers=CSRF_HEADERS) as stranger:
        assert stranger.post("/auth/login", json={"email": "nobody@example.com", "password": PASSWORD}).status_code == 401
    for client in (a, b):
        assert "unknown_account" not in client.get("/sign-ins").text


# -----------------------------------------
# Sign-up, backups, and the safety nets
# -----------------------------------------

def test_signup_makes_a_separate_workspace_and_emails_stay_unique(world):
    with TestClient(app, headers=CSRF_HEADERS) as c:
        again = c.post("/auth/signup", json={**account("A"), "name": "Impostor"})
        assert again.status_code == 409
        new = c.post("/auth/signup", json=account("C"))
        assert new.status_code == 201 and new.json()["role"] == "owner"
        assert c.get("/assets").json()["total"] == 0
        assert c.get("/users").json()[0]["email"] == "owner.c@example.com"
        assert len(c.get("/users").json()) == 1


def test_signup_is_closed_on_a_personal_copy_by_default(world, monkeypatch):
    monkeypatch.delenv("SECURITY_HUB_HOSTED")
    monkeypatch.delenv("SIGNUP_MODE")
    with TestClient(app, headers=CSRF_HEADERS) as c:
        assert c.post("/auth/signup", json=account("D")).status_code == 403
        assert c.get("/auth/status").json()["signup_open"] is False


def test_signup_is_rate_limited(world):
    auth.signup_limiter.reset()
    try:
        with TestClient(app, headers=CSRF_HEADERS) as c:
            codes = [c.post("/auth/signup", json=account(f"R{n}")).status_code for n in range(6)]
        assert codes[:5] == [201] * 5 and codes[5] == 429
    finally:
        auth.signup_limiter.reset()


def test_backups_are_not_offered_to_customers(world, monkeypatch):
    assert world["a"].get("/backups").status_code == 404
    assert world["a"].post("/backups").status_code == 404
    assert all(item["kind"] != "backup" for item in world["a"].get("/reminders").json()["items"])
    # Even without hosted mode, a database with several workspaces can't be
    # downloaded or restored from inside the app.
    monkeypatch.delenv("SECURITY_HUB_HOSTED")
    assert world["a"].get("/backups").status_code == 409


def test_queries_without_a_workspace_fail_closed(world):
    with world["Session"]() as db:
        for model in (models.Asset, models.Risk, models.Device, models.AuditEvent, models.User):
            with pytest.raises(tenancy.IsolationError):
                db.scalars(select(model)).all()
        with pytest.raises(tenancy.IsolationError):
            db.get(models.Risk, world["data"]["B"]["risk"])
        db.add(models.Asset(name="orphan", asset_type="Laptop"))
        with pytest.raises(tenancy.IsolationError):
            db.flush()


def test_a_session_cannot_reach_or_write_into_another_workspace(world):
    b = world["data"]["B"]
    with world["Session"]() as db:
        with tenancy.unscoped(db):
            a_ws = db.scalar(select(models.User.workspace_id).where(models.User.email == "owner.a@example.com"))
            b_ws = db.scalar(select(models.User.workspace_id).where(models.User.email == "owner.b@example.com"))
        tenancy.use_workspace(db, a_ws)
        assert db.get(models.Risk, b["risk"]) is None
        assert db.get(models.Device, b["device"]) is None
        with pytest.raises(tenancy.IsolationError):
            tenancy.use_workspace(db, b_ws)
        db.add(models.Asset(name="planted", asset_type="Laptop", workspace_id=b_ws))
        with pytest.raises(tenancy.IsolationError):
            db.flush()


def test_every_table_is_scoped_or_deliberately_global():
    """A new model must either belong to a workspace or be added here on purpose."""
    global_models = {models.Workspace, models.UserSession, models.SignupLink, models.Feedback, models.DeletedWorkspace,
                     models.RecoveryCode, models.EmailCode, models.EncryptionKey}
    every_model = {mapper.class_ for mapper in models.Base.registry.mappers}
    assert every_model - set(tenancy.SCOPED_MODELS) == global_models
    for model in tenancy.SCOPED_MODELS:
        column = model.__table__.c.workspace_id
        # Only rows that may belong to no workspace (a sign-in with an unknown email).
        assert column.nullable == (model in (models.AuditEvent, models.LoginEvent)), model.__name__
        assert [fk.column.table.name for fk in column.foreign_keys] == ["workspaces"]


def test_tenancy_loads_after_every_model():
    """tenancy lists the WorkspaceScoped models when it's imported, so models.py
    must import it after its last model. Otherwise a model defined below the
    import isn't kept to its workspace, depending on which module loads first."""
    source = (BACKEND_DIR / "app" / "models.py").read_text(encoding="utf-8")
    import_line = source.index("from . import tenancy")
    last_model = max(match.start() for match in re.finditer(r"^class \w+\(", source, re.MULTILINE))
    assert import_line > last_model


def test_a_new_session_is_unscoped_by_default(world):
    with Session(bind=world["Session"].kw["bind"]) as db:
        assert tenancy.workspace_id(db) is None


def test_a_phone_cannot_be_given_to_someone_in_another_workspace(world):
    b_member = world["data"]["B"]["user"]
    response = world["a"].post("/mobile-devices", json={"name": "x", "kind": "iphone", "owner_user_id": b_member})
    missing = world["a"].post("/mobile-devices", json={"name": "x", "kind": "iphone", "owner_user_id": 999999})
    assert response.status_code == missing.status_code == 422
    a_phone = world["data"]["A"]["phone"]
    moved = world["a"].patch(f"/mobile-devices/{a_phone}", json={"owner_user_id": b_member})
    assert moved.status_code == 422


def test_weekly_emails_tell_each_workspace_only_its_own(world, monkeypatch):
    from app import email_sender, email_summaries
    from tests.test_email_summaries import SMTP

    sent = []

    class Fake:
        def send(self, message):
            sent.append(message)

    for name, value in SMTP.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(email_sender, "current_sender", lambda: (email_sender.settings(), Fake()))
    monkeypatch.setattr(email_summaries, "SessionLocal", world["Session"])
    with world["Session"]() as db, tenancy.unscoped(db):
        db.query(models.User).update({"email_confirmed_at": models.utc_now(), "email_confirmed_locally": False})
        db.commit()
    for client in (world["a"], world["b"]):
        assert client.put("/email/settings", json={"weekly_summary": True, "time_zone": "UTC"}).status_code == 200

    # The previews, and the real emails, each carry only their own workspace.
    a_preview = world["a"].post("/email/preview").json()
    assert "secret-a" in a_preview["html"].lower() and "secret-b" not in str(a_preview).lower()
    monday = date.today() - timedelta(days=date.today().weekday())
    email_summaries.send_due(datetime.combine(monday, datetime.min.time(), tzinfo=timezone.utc) + timedelta(hours=9))
    by_address = {message["To"]: message for message in sent}
    assert set(by_address) == {"owner.a@example.com", "owner.b@example.com"}
    for mine, theirs in (("a", "b"), ("b", "a")):
        message = by_address[f"owner.{mine}@example.com"]
        everything = str(message.get_body(("plain",)).get_content()) + message.get_body(("html",)).get_content()
        assert f"secret-{theirs}" not in everything.lower() and f"owner.{theirs}@" not in everything

    # A's unsubscribe link changes A's setting only.
    token = by_address["owner.a@example.com"]["List-Unsubscribe"].split("#unsubscribe=")[1].rstrip(">")
    assert world["b"].post("/email/unsubscribe", json={"token": token}).status_code == 204
    assert world["a"].get("/email/settings").json()["weekly_summary"] is False
    assert world["b"].get("/email/settings").json()["weekly_summary"] is True
