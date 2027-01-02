"""The demo: off unless it's switched on, and its recording still looks like the real answers."""

import json
import re

import pytest
from fastapi.testclient import TestClient

from app.web import create_app
from tests import demo_data


@pytest.mark.parametrize(("setting", "on"), [(None, False), ("", False), ("0", False), ("off", False), ("nonsense", False), ("1", True), ("true", True)])
def test_off_unless_switched_on(tmp_path, monkeypatch, setting, on):
    (tmp_path / "index.html").write_text("<title>Security Hub</title>")
    monkeypatch.delenv("SECURITY_HUB_DEMO", raising=False)
    if setting is not None:
        monkeypatch.setenv("SECURITY_HUB_DEMO", setting)
    visitor = TestClient(create_app(tmp_path, auto_backup=False))
    assert visitor.get("/demo").status_code == (200 if on else 404)
    assert visitor.get("/api/auth/status").json()["demo"] is on


def shape(one, path=""):
    """Every name in an answer and the kind of its value, whatever the values are."""
    if isinstance(one, dict):
        return {found for key, value in one.items() for found in {f"{path}.{key}", *shape(value, f"{path}.{key}")}}
    if isinstance(one, list):
        return {found for value in one for found in shape(value, f"{path}[]")}
    return set()


@pytest.mark.parametrize(("name", "profile"), [("home", "personal"), ("business", "business")])
def test_the_recording_has_the_shape_of_todays_answers(monkeypatch, name, profile):
    monkeypatch.setenv("SECURITY_HUB_HOSTED", "1")
    monkeypatch.setenv("SIGNUP_MODE", "open")
    recorded = json.loads((demo_data.FOLDER / f"{name}.json").read_text())
    now = demo_data.make(profile)
    assert recorded.keys() == now.keys()
    for path, answer in now.items():
        assert shape(recorded[path]) == shape(answer), f"{path} changed. Run: python -m tests.demo_data"


@pytest.mark.parametrize("name", ["home", "business"])
def test_nothing_real_or_secret_is_in_it(name):
    text = (demo_data.FOLDER / f"{name}.json").read_text()
    assert set(re.findall(r"[\w.+-]+@([\w.-]+)", text)) <= {"rivera.example", "cornerbakery.example"}
    assert set(re.findall(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", text)) <= {
        "203.0.113.7", "203.0.113.8", "143.0.0.0", *(f"192.168.7.{number}" for number in (1, 20, 21, 22, 23, 24, 31))}
    assert demo_data.PASSWORD not in text
    assert not re.search(r'"(?:token|secret|password_hash|code)"', text)
