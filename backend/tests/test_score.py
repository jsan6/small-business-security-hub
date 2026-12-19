import re
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app import backup, models, score
from app.database import BACKEND_DIR, SessionLocal
from tests.conftest import make_client

TODAY = date(2026, 12, 18)


@pytest.fixture
def db(tmp_path):
    """An empty, fully migrated database of its own, so scores are predictable."""
    path = tmp_path / "score.db"
    backup.upgrade_file(path)
    engine = create_engine(f"sqlite:///{path}")
    with Session(engine) as session:
        yield session
    engine.dispose()


def assess(db, key, status, when=datetime(2026, 12, 1, tzinfo=timezone.utc), title="Control"):
    db.add(models.ControlAssessment(control_key=key, title=title, status=status,
                                    evidence_status="not_provided", assessed_at=when))
    db.flush()


def risk(db, likelihood, impact, status="open"):
    db.add(models.Risk(title="Risk", description="d", likelihood=likelihood, impact=impact, status=status))
    db.flush()


def action(db, due, status="todo"):
    db.add(models.RemediationAction(title="Fix", due_date=due, status=status, priority="medium"))
    db.flush()


def test_checklists_match_the_frontend_catalog():
    source = (BACKEND_DIR.parent / "frontend" / "src" / "data" / "controls.ts").read_text()
    business, personal = source.split("export const PERSONAL_CONTROLS")
    assert tuple(re.findall(r"key: '([A-Z]{2}-\d{2})'", business)) == score.BUSINESS_CONTROL_KEYS
    assert tuple(re.findall(r"key: '([A-Z]{2}-\d{2})'", personal)) == score.PERSONAL_CONTROL_KEYS
    assert not set(score.BUSINESS_CONTROL_KEYS) & set(score.PERSONAL_CONTROL_KEYS)


def test_no_score_until_a_control_is_assessed(db):
    assert score.compute(db, TODAY) is None
    risk(db, "high", "high")
    assert score.compute(db, TODAY) is None
    assess(db, "AC-01", "not_assessed")
    assert score.compute(db, TODAY) is None


def test_controls_part(db):
    assess(db, "AC-01", "in_place")
    result = score.compute(db, TODAY)
    # 1 of 21 controls in place; no risks or overdue actions.
    assert (result.controls_points, result.risks_points, result.actions_points) == (3, 25, 15)
    assert result.score == 43
    assert result.controls_counted == 21 and result.controls_not_assessed == 20

    assess(db, "AC-02", "needs_improvement")   # half credit
    assess(db, "AC-03", "not_applicable")      # left out of the count
    result = score.compute(db, TODAY)
    assert result.controls_counted == 20
    assert result.controls_points == round(60 * 1.5 / 20)
    assert result.controls_not_applicable == 1


def test_latest_assessment_wins_and_custom_controls_count(db):
    assess(db, "ac-01", "not_in_place", when=datetime(2026, 11, 1, tzinfo=timezone.utc))
    assess(db, "AC-01", "in_place", when=datetime(2026, 12, 1, tzinfo=timezone.utc))
    assess(db, "ZZ-01", "in_place", title="Our own control")
    result = score.compute(db, TODAY)
    assert result.controls_counted == 22
    assert result.controls_in_place == 2
    assert result.controls_not_in_place == 0


def test_every_control_in_place_with_nothing_open_scores_100(db):
    for key in score.BUSINESS_CONTROL_KEYS:
        assess(db, key, "in_place")
    assert score.compute(db, TODAY).score == 100


def test_open_risks_cost_points_by_level(db):
    assess(db, "AC-01", "in_place")
    risk(db, "high", "medium")                     # 6: high, costs 10
    risk(db, "medium", "medium", "in_progress")    # 4: medium, costs 5
    risk(db, "low", "low")                         # 1: low, costs 2
    risk(db, "high", "high", "mitigated")          # closed: free
    risk(db, "high", "high", "accepted")           # a decision was made: free
    result = score.compute(db, TODAY)
    assert result.open_risks == {"critical": 0, "high": 1, "medium": 1, "low": 1}
    assert result.risks_points == 25 - 17

    risk(db, "high", "high")                       # 9: critical, costs 10 like high
    result = score.compute(db, TODAY)
    assert result.open_risks == {"critical": 1, "high": 1, "medium": 1, "low": 1}
    assert result.risks_points == 0  # 27 points of open risks, never below zero

    for _ in range(3):
        risk(db, "high", "high")
    assert score.compute(db, TODAY).risks_points == 0  # never below zero


@pytest.mark.parametrize(
    "likelihood, impact, level",
    [
        ("high", "high", "critical"),
        ("high", "medium", "high"),
        ("medium", "high", "high"),
        ("medium", "medium", "medium"),
        ("high", "low", "medium"),
        ("low", "high", "medium"),
        ("low", "medium", "low"),
        ("low", "low", "low"),
    ],
)
def test_risk_levels(likelihood, impact, level):
    assert score.risk_level(likelihood, impact) == level


def test_overdue_actions_cost_points(db):
    assess(db, "AC-01", "in_place")
    action(db, TODAY - timedelta(days=1))              # overdue
    action(db, TODAY)                                  # due today: not overdue yet
    action(db, TODAY - timedelta(days=9), "done")      # finished
    action(db, None)                                   # no due date
    result = score.compute(db, TODAY)
    assert result.overdue_actions == 1
    assert result.actions_points == 10

    # The same data scores lower once more due dates pass.
    assert score.compute(db, TODAY + timedelta(days=1)).actions_points == 5
    for _ in range(3):
        action(db, TODAY - timedelta(days=1))
    assert score.compute(db, TODAY).actions_points == 0


def test_record_only_saves_changes(db):
    def snapshots():
        return db.scalar(select(func.count()).select_from(models.ScoreSnapshot))

    assert score.record(db, TODAY) is None and snapshots() == 0
    assess(db, "AC-01", "in_place")
    score.record(db, TODAY)
    db.flush()
    assert snapshots() == 1
    score.record(db, TODAY)
    db.flush()
    assert snapshots() == 1  # unchanged
    risk(db, "high", "high")
    score.record(db, TODAY)
    db.flush()
    assert snapshots() == 2


def latest_snapshot():
    with SessionLocal() as session:
        return session.scalars(
            select(models.ScoreSnapshot).order_by(models.ScoreSnapshot.id.desc()).limit(1)
        ).first()


def test_changes_through_the_api_are_recorded_automatically(client):
    client.post("/assessments", json={"control_key": "DV-01", "title": "Updates", "status": "in_place"})
    before = latest_snapshot()
    assert before is not None

    created = client.post("/risks", json={
        "title": "Score test risk", "description": "d", "likelihood": "high", "impact": "high",
    }).json()
    after = latest_snapshot()
    assert after.id > before.id
    assert after.risks_points < before.risks_points

    # Closing the risk gives the points back, without anyone opening the Overview.
    client.patch(f"/risks/{created['id']}", json={"status": "mitigated"})
    assert latest_snapshot().risks_points == before.risks_points

    # Editing something that doesn't affect the score adds nothing.
    count = latest_snapshot().id
    client.post("/assets", json={"name": "Score test laptop", "asset_type": "Laptop", "criticality": "low"})
    assert latest_snapshot().id == count


def test_overview_returns_score_and_history(client):
    body = client.get("/overview").json()
    current = body["score"]
    assert current["controls_max"] + current["risks_max"] + current["actions_max"] == 100
    assert current["score"] == current["controls_points"] + current["risks_points"] + current["actions_points"]
    assert body["history"][-1]["score"] == current["score"]
    assert body["history"][-1]["recorded_at"].endswith("Z")

    # Members can see it too; signed-out visitors can't.
    with make_client() as anonymous:
        assert anonymous.get("/overview").status_code == 401


def test_history_window_keeps_the_value_in_force_at_its_start(client):
    now = datetime.now(timezone.utc)
    with SessionLocal() as session:
        for days_ago, value in [(400, 11), (100, 22), (10, 33)]:
            session.add(models.ScoreSnapshot(
                recorded_at=now - timedelta(days=days_ago), score=value,
                controls_points=0, risks_points=0, actions_points=0,
            ))
        session.commit()

    history = client.get("/overview", params={"days": 30}).json()["history"]
    scores = [point["score"] for point in history]
    # 22 was in force 30 days ago; 11 is older than that and left out.
    assert 22 in scores and 11 not in scores
    times = [point["recorded_at"] for point in history]
    assert times == sorted(times)

    assert client.get("/overview", params={"days": 0}).status_code == 422
