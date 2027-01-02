"""The country a workspace is in: asked at setup, changed by an owner, and nobody has to say."""

import pytest
from fastapi.testclient import TestClient

from app.main import app
from tests.test_network import CSRF_HEADERS, PASSWORD, places  # noqa: F401


@pytest.fixture
def home(places):  # noqa: F811
    return places("a")


def test_an_owner_changes_it_and_a_member_only_sees_it(home):
    member = home.member()
    assert home.owner.get("/workspace").json()["country"] is None
    assert member.patch("/workspace", json={"country": "CA"}).status_code == 403
    assert home.owner.patch("/workspace", json={"country": "CA"}).json()["country"] == "CA"
    assert member.get("/workspace").json()["country"] == "CA"
    # Another setting leaves it alone; "I'd rather not say" takes it away.
    assert home.owner.patch("/workspace", json={"name": "Us"}).json()["country"] == "CA"
    assert home.owner.patch("/workspace", json={"country": None}).json()["country"] is None
    assert any("workspace settings" in entry["summary"] for entry in home.owner.get("/audit").json()["items"])


def test_only_two_letters(home, places):  # noqa: F811
    for wrong in ("Canada", "ca", "", "1A", "<b"):
        assert home.owner.patch("/workspace", json={"country": wrong}).status_code == 422
    home.owner.patch("/workspace", json={"country": "CA"})
    assert places("b").owner.get("/workspace").json()["country"] is None


def test_asked_when_signing_up(places):  # noqa: F811
    place = places("a")
    browser = TestClient(app, headers=CSRF_HEADERS)
    answer = browser.post("/auth/signup", json={
        "name": "Kim", "email": "kim@abroad.example", "password": PASSWORD, "profile": "personal", "country": "NZ",
    })
    assert answer.status_code in (200, 201), answer.text
    assert browser.get("/workspace").json() == {"profile": "personal", "name": None, "country": "NZ", "count_pages": True}
    assert place.owner.get("/workspace").json()["country"] is None
