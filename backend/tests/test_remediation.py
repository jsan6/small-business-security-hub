from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def make_risk(title="Laptops not encrypted"):
    response = client.post("/risks", json={
        "title": title,
        "description": "Two laptops have no disk encryption.",
        "impact": "high",
    })
    assert response.status_code == 201
    return response.json()


def test_create_remediation_with_links():
    risk = make_risk()

    response = client.post("/remediation", json={
        "title": "Enable FileVault on all Macs",
        "owner": "Sam (IT provider)",
        "due_date": "2027-01-15",
        "priority": "high",
        "risk_id": risk["id"],
        "control_key": " dv-02 ",
    })
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "todo"
    assert body["due_date"] == "2027-01-15"
    assert body["risk_id"] == risk["id"]
    assert body["control_key"] == "DV-02"
    assert body["completed_at"] is None

    by_risk = client.get("/remediation", params={"risk_id": risk["id"]}).json()
    assert [a["id"] for a in by_risk] == [body["id"]]

    by_control = client.get("/remediation", params={"control_key": "dv-02"}).json()
    assert body["id"] in [a["id"] for a in by_control]


def test_remediation_validation():
    assert client.post("/remediation", json={
        "title": "Unknown risk", "risk_id": 999999,
    }).status_code == 422
    assert client.post("/remediation", json={
        "title": "Bad status", "status": "finished",
    }).status_code == 422
    assert client.post("/remediation", json={"title": ""}).status_code == 422
    assert client.patch(
        "/remediation/999999", json={"status": "done"}
    ).status_code == 404


def test_completed_at_follows_status():
    action = client.post("/remediation", json={"title": "Test restore"}).json()

    done = client.patch(f"/remediation/{action['id']}", json={"status": "done"}).json()
    assert done["completed_at"] is not None

    # Editing other fields keeps the original completion time.
    renamed = client.patch(
        f"/remediation/{action['id']}", json={"title": "Test backup restore"}
    ).json()
    assert renamed["completed_at"] == done["completed_at"]

    reopened = client.patch(
        f"/remediation/{action['id']}", json={"status": "in_progress"}
    ).json()
    assert reopened["completed_at"] is None


def test_clearing_links_and_due_date():
    risk = make_risk("Shared admin account")
    action = client.post("/remediation", json={
        "title": "Create named admin accounts",
        "risk_id": risk["id"],
        "control_key": "AC-04",
        "due_date": "2027-02-01",
    }).json()

    cleared = client.patch(f"/remediation/{action['id']}", json={
        "risk_id": None, "control_key": "", "due_date": None,
    }).json()
    assert cleared["risk_id"] is None
    assert cleared["control_key"] is None
    assert cleared["due_date"] is None


def test_deleting_risk_unlinks_actions():
    risk = make_risk("No offboarding checklist")
    action = client.post("/remediation", json={
        "title": "Write offboarding checklist", "risk_id": risk["id"],
    }).json()

    assert client.delete(f"/risks/{risk['id']}").status_code == 204

    remaining = {a["id"]: a for a in client.get("/remediation").json()}
    assert action["id"] in remaining
    assert remaining[action["id"]]["risk_id"] is None


def test_delete_remediation():
    action = client.post("/remediation", json={"title": "Temporary"}).json()

    assert client.delete(f"/remediation/{action['id']}").status_code == 204
    assert all(a["id"] != action["id"] for a in client.get("/remediation").json())
    assert client.delete(f"/remediation/{action['id']}").status_code == 404
