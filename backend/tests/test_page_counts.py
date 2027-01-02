"""How often pages are used: for this workspace's owners, without who, and off when they say so."""

import re
from datetime import timedelta
from pathlib import Path

import pytest

from app import models, usage
from app.tenancy import unscoped, use_workspace
from tests.test_network import places  # noqa: F401

ROOT = Path(__file__).parents[2]


@pytest.fixture(autouse=True)
def fresh_limits():
    usage.page_limiter.reset()


@pytest.fixture
def home(places):  # noqa: F811
    return places("a")


def use(client, name="reports", times=1):
    for _ in range(times):
        assert client.post("/usage/pages", json={"name": name}).status_code == 204


def rows(home):
    with home.Session() as db, unscoped(db):
        return [(row.name, row.week, row.times) for row in db.query(models.PageCount)]


def test_owners_see_how_often_and_nobody_sees_who(home, places):  # noqa: F811
    member = home.member()
    use(home.owner, "reports", 2)
    use(member, "reports")
    use(member, "button:help")
    answer = home.owner.get("/usage/pages").json()
    assert answer == {"counting": True, "pages": [
        {"name": "reports", "this_week": 3, "last_4_weeks": 3}, {"name": "button:help", "this_week": 1, "last_4_weeks": 1}]}
    assert member.get("/usage/pages").status_code == 403
    assert places("b").owner.get("/usage/pages").json()["pages"] == []
    # What's kept has no place for a person, or for a time more exact than the week.
    assert {column.name for column in models.PageCount.__table__.columns} == {"id", "workspace_id", "week", "name", "times"}
    assert {week.weekday() for _, week, _ in rows(home)} == {0}


@pytest.mark.parametrize("name", ["guides", "hacked", "I think I got hacked", "bad_day", "Kim's laptop", "", "admin"])
def test_only_names_from_the_list_and_no_private_pages(home, name):
    assert home.owner.post("/usage/pages", json={"name": name}).status_code == 422
    assert home.owner.post("/usage/pages", json={"name": "reports", "who": name}).status_code == 422
    assert rows(home) == []


def test_switching_it_off_deletes_the_counts_and_counts_no_more(home, places):  # noqa: F811
    neighbour = places("b").owner
    use(home.owner), use(neighbour)
    assert home.member().patch("/workspace", json={"count_pages": False}).status_code == 403
    assert home.owner.patch("/workspace", json={"count_pages": False}).json()["count_pages"] is False
    assert len(rows(home)) == 1, "only the neighbour's are left"
    use(home.owner)
    assert home.owner.get("/usage/pages").json() == {"counting": False, "pages": []}
    # Another setting doesn't switch it on again.
    assert home.owner.patch("/workspace", json={"name": "Us"}).json()["count_pages"] is False
    assert home.owner.patch("/workspace", json={"count_pages": True}).json()["count_pages"] is True
    use(home.owner)
    assert home.owner.get("/usage/pages").json()["pages"][0]["last_4_weeks"] == 1


def test_weeks_and_when_old_ones_go(home, monkeypatch):
    now = models.utc_now()
    for weeks, times in ((20, 5), (5, 4), (3, 2), (0, 1)):
        monkeypatch.setattr(models, "utc_now", lambda weeks=weeks: now - timedelta(weeks=weeks))
        with home.Session() as db:
            use_workspace(db, home.workspace)
            for _ in range(times):
                usage.count_page(db, "reports")
            db.commit()
    assert home.owner.get("/usage/pages").json()["pages"] == [{"name": "reports", "this_week": 1, "last_4_weeks": 3}]
    assert sorted(times for _, _, times in rows(home)) == [1, 2, 4], "20 weeks ago is gone"


def test_a_page_stuck_in_a_loop_is_stopped(home):
    usage.page_limiter.max_per_email, kept = 3, usage.page_limiter.max_per_email
    try:
        use(home.owner, times=3)
        assert home.owner.post("/usage/pages", json={"name": "reports"}).status_code == 429
    finally:
        usage.page_limiter.max_per_email = kept


def test_the_admin_sees_none_of_it(home):
    use(home.owner)
    assert "reports" not in usage.EVENTS
    with home.Session() as db:
        assert "reports" not in str(usage.summary(db))


def test_the_browser_has_the_same_list():
    names = re.findall(r"^  '?([\w:]+)'?: ", (ROOT / "frontend/src/utils/pageCounts.ts").read_text().split("export type")[0], re.M)
    assert sorted(names) == sorted(usage.PAGE_USES)
