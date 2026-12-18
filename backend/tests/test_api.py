from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)

def test_health():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"

def test_create_and_list_asset():
    created = client.post("/assets", json={"name": "Demo laptop", "asset_type": "laptop"})
    assert created.status_code == 201
    assert created.json()["name"] == "Demo laptop"
    listed = client.get("/assets")
    assert listed.status_code == 200
    body = listed.json()
    assert body["total"] >= 1
    assert any(item["name"] == "Demo laptop" for item in body["items"])

def test_create_assessment():
    response = client.post("/assessments", json={
        "control_key": "AC-01",
        "title": "Administrative accounts use MFA",
        "status": "needs_improvement",
        "evidence_status": "customer_reported"
    })
    assert response.status_code == 201
    assert response.json()["evidence_status"] == "customer_reported"

def test_create_risk():
    response = client.post("/risks", json={
        "title": "Unreviewed user access",
        "description": "Former staff access has not been reviewed."
    })
    assert response.status_code == 201
    assert response.json()["status"] == "open"

def test_delete_risk():
    created = client.post("/risks", json={
        "title": "Shared admin password",
        "description": "Admin credentials are shared between staff."
    })
    risk_id = created.json()["id"]

    deleted = client.delete(f"/risks/{risk_id}")
    assert deleted.status_code == 204
    assert all(r["id"] != risk_id for r in client.get("/risks").json())

    assert client.delete(f"/risks/{risk_id}").status_code == 404

def test_update_assessment():
    created = client.post("/assessments", json={
        "control_key": "DV-01",
        "title": "Operating systems update automatically",
    })
    assessment = created.json()
    assert assessment["status"] == "not_assessed"

    updated = client.patch(f"/assessments/{assessment['id']}", json={
        "status": "in_place",
        "evidence_status": "reviewed",
        "notes": "Checked update policy in device management.",
    })
    assert updated.status_code == 200
    body = updated.json()
    assert body["status"] == "in_place"
    assert body["evidence_status"] == "reviewed"
    assert body["control_key"] == "DV-01"
    assert body["assessed_at"] >= assessment["assessed_at"]

    assert client.patch(
        f"/assessments/{assessment['id']}", json={"status": "resolved"}
    ).status_code == 422
    assert client.patch(
        f"/assessments/{assessment['id']}", json={"control_key": "XX-01"}
    ).status_code == 422
    assert client.patch(
        "/assessments/999999", json={"status": "in_place"}
    ).status_code == 404


def test_delete_assessment():
    created = client.post("/assessments", json={
        "control_key": "IR-01",
        "title": "Incident response contacts are documented",
    })
    assessment_id = created.json()["id"]

    assert client.delete(f"/assessments/{assessment_id}").status_code == 204
    assert all(a["id"] != assessment_id for a in client.get("/assessments").json())
    assert client.delete(f"/assessments/{assessment_id}").status_code == 404
