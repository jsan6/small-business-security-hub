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
    assert any(item["name"] == "Demo laptop" for item in listed.json())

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
