import ast
import csv
import io
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import get_args

from sqlalchemy import select

from app import audit_api, models
from app.database import SessionLocal
from app.tenancy import unscoped
from tests.conftest import TEST_OWNER, make_client


def events(client, **params):
    response = client.get("/audit", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def latest(client, action):
    items = events(client, limit=200)["items"]
    return next(event for event in items if event["action"] == action)


def test_record_changes_are_logged_with_diffs(client):
    asset = client.post("/assets", json={
        "name": "Front desk PC", "asset_type": "desktop", "criticality": "medium",
    }).json()

    created = latest(client, "asset.create")
    assert created["entity_type"] == "asset"
    assert created["entity_id"] == str(asset["id"])
    assert created["actor_email"] == TEST_OWNER["email"]
    assert created["summary"] == 'Created asset "Front desk PC"'
    assert created["changes"]["name"] == [None, "Front desk PC"]
    assert created["occurred_at"].endswith("Z")

    client.patch(f"/assets/{asset['id']}", json={"criticality": "high", "name": "Front desk PC"})
    updated = latest(client, "asset.update")
    # Only fields whose value actually changed are recorded.
    assert updated["changes"] == {"criticality": ["medium", "high"]}
    assert updated["summary"].endswith(": criticality")

    before = len(events(client, limit=200)["items"])
    client.patch(f"/assets/{asset['id']}", json={"criticality": "high"})
    assert len(events(client, limit=200)["items"]) == before, "no-op update should not log"

    client.delete(f"/assets/{asset['id']}")
    deleted = latest(client, "asset.delete")
    assert deleted["changes"]["criticality"] == ["high", None]


def test_every_record_type_is_logged(client):
    risk = client.post("/risks", json={"title": "Audit risk", "description": "d"}).json()
    action = client.post("/remediation", json={"title": "Audit fix", "risk_id": risk["id"]}).json()
    assessment = client.post("/assessments", json={"control_key": "IR-02", "title": "Plan"}).json()

    client.patch(f"/remediation/{action['id']}", json={"status": "done"})
    client.patch(f"/assessments/{assessment['id']}", json={"status": "in_place"})
    client.delete(f"/risks/{risk['id']}")

    actions = {event["action"] for event in events(client, limit=200)["items"]}
    assert {
        "risk.create", "remediation.create", "assessment.create",
        "remediation.update", "assessment.update", "risk.delete",
    } <= actions

    risk_delete = latest(client, "risk.delete")
    assert "1 linked action kept, unlinked" in risk_delete["summary"]

    done = latest(client, "remediation.update")
    assert done["changes"]["status"] == ["todo", "done"]


def test_sign_in_events_and_no_passwords_logged(client):
    with make_client() as other:
        other.post("/auth/login", json={"email": "Nobody@Example.com", "password": "guess guess 123"})
        other.post("/auth/login", json={"email": TEST_OWNER["email"].upper(), "password": "guess guess 123"})
        other.post("/auth/login", json={"email": TEST_OWNER["email"], "password": TEST_OWNER["password"]})
        other.post("/auth/change-password", json={
            "current_password": TEST_OWNER["password"],
            "new_password": "temporary new passphrase",
        })
        other.post("/auth/change-password", json={
            "current_password": "temporary new passphrase",
            "new_password": TEST_OWNER["password"],
        })
        other.post("/auth/logout")

    # The changes above ended this client's session; sign back in.
    client.post("/auth/login", json={"email": TEST_OWNER["email"], "password": TEST_OWNER["password"]})

    failed = latest(client, "auth.login_failed")
    assert failed["actor_user_id"] is None
    assert failed["actor_email"] == TEST_OWNER["email"]
    assert failed["ip_address"]
    # An email with no account belongs to no workspace, so no one is shown it.
    shown = [event["actor_email"] for event in events(client, limit=200)["items"]]
    assert "nobody@example.com" not in shown

    auth_actions = [event["action"] for event in events(client, category="auth", limit=200)["items"]]
    for name in ["auth.login", "auth.login_failed", "auth.password_change", "auth.logout"]:
        assert name in auth_actions

    with SessionLocal() as db, unscoped(db):  # every event, in every workspace
        for event in db.scalars(select(models.AuditEvent)):
            text = f"{event.summary} {event.changes}"
            assert TEST_OWNER["password"] not in text
            assert "temporary new passphrase" not in text
            assert "$argon2" not in text


def test_people_events_and_history_survives_deletion(client):
    member = client.post("/users", json={
        "name": "Audit Member", "email": "audit.member@example.com",
        "temporary_password": "temporary pass 123",
    }).json()
    client.patch(f"/users/{member['id']}", json={"role": "owner"})
    client.post(f"/users/{member['id']}/reset-password", json={"temporary_password": "another temp 123"})

    with make_client() as member_client:
        member_client.post("/auth/login", json={
            "email": "audit.member@example.com", "password": "another temp 123",
        })

    created = latest(client, "user.create")
    assert created["changes"]["email"] == [None, "audit.member@example.com"]
    assert "password_hash" not in created["changes"]
    assert latest(client, "user.update")["changes"] == {"role": ["member", "owner"]}
    assert latest(client, "user.password_reset")["entity_id"] == str(member["id"])

    client.patch(f"/users/{member['id']}", json={"role": "member"})
    assert client.delete(f"/users/{member['id']}").status_code == 204

    their_login = next(
        event for event in events(client, category="auth", limit=200)["items"]
        if event["actor_email"] == "audit.member@example.com" and event["action"] == "auth.login"
    )
    assert their_login["actor_user_id"] is None  # account gone, history kept
    assert latest(client, "user.delete")["summary"] == 'Deleted user "audit.member@example.com"'


def test_filters_and_paging(client):
    for i in range(5):
        client.post("/risks", json={"title": f"Paging risk {i}", "description": "d"})

    first = events(client, category="risk", limit=2)
    assert len(first["items"]) == 2
    assert first["next_before_id"] is not None
    second = events(client, category="risk", limit=2, before_id=first["next_before_id"])
    assert all(b["id"] < a["id"] for a in first["items"] for b in second["items"])

    assert all(e["action"].startswith("risk.") for e in first["items"])
    searched = events(client, q="Paging risk 3")["items"]
    assert [e["summary"] for e in searched] == ['Created risk "Paging risk 3"']

    future = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
    assert events(client, since=future)["items"] == []
    past = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    assert len(events(client, since=past, q="Paging risk")["items"]) == 5

    assert client.get("/audit", params={"category": "nonsense"}).status_code == 422


def test_everything_thats_logged_can_be_found_with_the_filter():
    """A kind that isn't on the list can't be filtered for, on the page or in a download."""
    logged = set()
    for file in Path(audit_api.__file__).parent.glob("*.py"):
        for call in ast.walk(ast.parse(file.read_text())):
            if isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute) and call.func.attr == "log":
                logged |= {word.value.split(".")[0] for word in ast.walk(call.args[0]) if isinstance(word, ast.Constant)
                           and isinstance(word.value, str) and "." in word.value.strip(".")} if call.args else set()
    assert {"auth", "network", "workspace", "leaving"} <= logged  # it does find them
    assert logged <= set(get_args(audit_api.Category))


def test_csv_export_is_safe_and_audited(client):
    client.post("/risks", json={"title": "=HYPERLINK(\"http://evil\")", "description": "d"})

    response = client.post("/audit/export.csv", params={"category": "risk"}, json={"password": TEST_OWNER["password"]})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert "attachment" in response.headers["content-disposition"]

    rows = list(csv.reader(io.StringIO(response.text)))
    assert rows[0][:3] == ["occurred_at_utc", "actor_email", "action"]
    assert all(row[2].startswith("risk.") for row in rows[1:])
    # Formula text is neutralized; summary starts with "Created", so check the changes column.
    assert not any(cell.startswith("=") for row in rows[1:] for cell in row)

    exported = latest(client, "audit.export")
    assert exported["changes"] == {"filters": [None, {"category": "risk"}]}


def test_audit_log_is_owner_only_and_read_only(client):
    client.post("/users", json={
        "name": "Reader", "email": "reader@example.com", "temporary_password": "temporary pass 123",
    })

    with make_client() as member:
        member.post("/auth/login", json={"email": "reader@example.com", "password": "temporary pass 123"})
        member.post("/auth/change-password", json={
            "current_password": "temporary pass 123", "new_password": "reader own password",
        })
        assert member.get("/audit").status_code == 403
        assert member.post("/audit/export.csv", json={"password": "reader own password"}).status_code == 403

    with make_client() as anonymous:
        assert anonymous.get("/audit").status_code == 401

    some_id = events(client, limit=1)["items"][0]["id"]
    assert client.delete(f"/audit/{some_id}").status_code in (404, 405)
    assert client.patch(f"/audit/{some_id}", json={"summary": "x"}).status_code in (404, 405)


def test_cli_reset_is_logged(client, monkeypatch):
    from app import manage

    passwords = iter([TEST_OWNER["password"], TEST_OWNER["password"]])
    monkeypatch.setattr(manage.getpass, "getpass", lambda prompt="": next(passwords))
    assert manage.main(["reset-password", TEST_OWNER["email"]]) == 0

    client.post("/auth/login", json={"email": TEST_OWNER["email"], "password": TEST_OWNER["password"]})
    event = latest(client, "user.password_reset")
    assert event["actor_email"] is None
    assert event["user_agent"] == "command line (app.manage)"
    assert "from the command line" in event["summary"]
