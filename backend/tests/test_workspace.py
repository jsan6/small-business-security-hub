import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app import backup, models, score, tenancy
from app.database import SessionLocal, get_db
from app.main import app
from tests.conftest import CSRF_HEADERS, in_new_workspace, make_client, owner_db
from tests.test_score import TODAY, assess


@pytest.fixture
def fresh_client(tmp_path):
    """A client on its own empty database, so the first-run setup can be tested."""
    path = tmp_path / "fresh.db"
    backup.upgrade_file(path)
    engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})
    FreshSession = sessionmaker(bind=engine, autoflush=False)

    def fresh_db():
        db = FreshSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = fresh_db
    try:
        with TestClient(app, headers=CSRF_HEADERS) as client:
            yield client
    finally:
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()


def setup_payload(**extra):
    return {"name": "Robin", "email": "robin@example.com", "password": "a long home passphrase", **extra}


def test_setup_for_personal_use(fresh_client):
    response = fresh_client.post("/auth/setup", json=setup_payload(profile="personal"))
    assert response.status_code == 201, response.text
    assert fresh_client.get("/workspace").json() == {"profile": "personal", "name": None}

    event = fresh_client.get("/audit", params={"category": "auth"}).json()["items"][0]
    assert event["action"] == "auth.setup"
    assert "personal use" in event["summary"]


def test_setup_defaults_to_business_and_rejects_unknown_profiles(fresh_client):
    assert fresh_client.post("/auth/setup", json=setup_payload(profile="school")).status_code == 422
    assert fresh_client.post("/auth/setup", json=setup_payload()).status_code == 201
    assert fresh_client.get("/workspace").json()["profile"] == "business"


def test_installs_from_before_the_setting_are_business(fresh_client):
    """A database migrated from before this setting has no row: it reads as business."""
    fresh_client.post("/auth/setup", json=setup_payload())
    # Remove the row setup created, as if the install predates the setting.
    override = app.dependency_overrides[get_db]
    db = next(override())
    with tenancy.unscoped(db):  # this test's database has only this one workspace
        db.query(models.WorkspaceSettings).delete()
    db.commit()
    db.close()
    assert fresh_client.get("/workspace").json() == {"profile": "business", "name": None}


def test_owner_updates_workspace(client):
    try:
        response = client.patch("/workspace", json={"profile": "personal", "name": "  Rivera household  "})
        assert response.status_code == 200, response.text
        assert response.json() == {"profile": "personal", "name": "Rivera household"}

        event = client.get("/audit", params={"q": "workspace settings"}).json()["items"][0]
        assert event["action"] == "workspace.update"
        assert event["changes"]["profile"] == ["business", "personal"]
        assert event["changes"]["name"] == [None, "Rivera household"]

        # An empty name goes back to the default label.
        assert client.patch("/workspace", json={"name": "   "}).json()["name"] is None

        assert client.patch("/workspace", json={"profile": "school"}).status_code == 422
        assert client.patch("/workspace", json={"colour": "blue"}).status_code == 422
    finally:
        client.patch("/workspace", json={"profile": "business", "name": None})


def test_members_can_read_but_not_change_workspace(client):
    client.post("/users", json={
        "name": "Household Member", "email": "household.member@example.com",
        "temporary_password": "temporary pass 123",
    })
    with make_client() as member:
        member.post("/auth/login", json={"email": "household.member@example.com", "password": "temporary pass 123"})
        member.post("/auth/change-password", json={
            "current_password": "temporary pass 123", "new_password": "member own passphrase",
        })
        assert member.get("/workspace").status_code == 200
        assert member.patch("/workspace", json={"profile": "personal"}).status_code == 403

    with make_client() as anonymous:
        assert anonymous.get("/workspace").status_code == 401


def test_score_uses_the_workspace_checklist(tmp_path):
    path = tmp_path / "profiles.db"
    backup.upgrade_file(path)
    engine = create_engine(f"sqlite:///{path}")
    try:
        with Session(engine) as db:
            in_new_workspace(db)
            assess(db, "AC-01", "in_place")   # business checklist
            assess(db, "PA-01", "in_place")   # personal checklist
            assess(db, "PB-01", "not_in_place")
            assess(db, "ZZ-01", "in_place", title="Our own control")

            business = score.compute(db, TODAY)
            # The personal answers are kept but don't count on the business checklist.
            assert business.controls_counted == 21 + 1
            assert business.controls_in_place == 2
            assert business.controls_not_in_place == 0

            db.add(models.WorkspaceSettings(profile="personal"))
            db.flush()
            personal = score.compute(db, TODAY)
            assert personal.controls_counted == 19 + 1
            assert personal.controls_in_place == 2  # PA-01 and the custom control
            assert personal.controls_not_in_place == 1
    finally:
        engine.dispose()


def test_switching_checklists_records_a_new_score(client):
    client.post("/assessments", json={"control_key": "PA-01", "title": "Email 2SV", "status": "in_place"})
    client.post("/assessments", json={"control_key": "DV-02", "title": "Disk encryption", "status": "in_place"})

    def latest():
        with owner_db() as db:
            return db.scalars(
                select(models.ScoreSnapshot)
                .order_by(models.ScoreSnapshot.recorded_at.desc(), models.ScoreSnapshot.id.desc())
                .limit(1)
            ).first()

    before = client.get("/overview").json()["score"]
    try:
        client.patch("/workspace", json={"profile": "personal"})
        after = client.get("/overview").json()["score"]
        # 21 business controls vs 19 personal ones, plus the same custom controls.
        assert before["controls_counted"] - after["controls_counted"] == 2
        assert latest().controls_points == after["controls_points"]
    finally:
        client.patch("/workspace", json={"profile": "business"})
