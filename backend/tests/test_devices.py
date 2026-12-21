import copy
import json
import sys
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from app import devices, models
from app.database import SessionLocal
from tests.conftest import BACKEND_DIR, make_client, owner_db

AGENT_DIR = BACKEND_DIR.parent / "agent"

REPORT = {
    "checker_version": "0.1.0",
    "collected_at": "2026-12-19T09:18:27Z",
    "platform": "macos",
    "device": {"model": "MacBook Air", "os_name": "macOS", "os_version": "27.2.1"},
    "summary": {"pass": 1, "fail": 1, "unknown": 1},
    "checks": [
        {"id": "disk_encryption", "title": "Disk encryption (FileVault)", "status": "pass",
         "evidence": "FileVault is On.", "fix": None},
        {"id": "firewall", "title": "Firewall", "status": "fail",
         "evidence": "Firewall is disabled. (State = 0)", "fix": "Open System Settings → Network → Firewall."},
        {"id": "pending_updates", "title": "Updates waiting to install", "status": "unknown",
         "evidence": "Not checked.", "fix": "Couldn't check automatically."},
    ],
}


@pytest.fixture(autouse=True)
def fresh_limiter():
    devices.pairing_limiter.reset()
    yield
    devices.pairing_limiter.reset()


def new_code(client):
    response = client.post("/devices/pairing-codes")
    assert response.status_code == 201, response.text
    return response.json()["code"]


def pair(client, report=REPORT, code=None):
    """Pair a device with a fresh code; returns (device_id, token)."""
    with make_client() as device:
        response = device.post("/devices/pair", json={"code": code or new_code(client), "report": report})
    assert response.status_code == 201, response.text
    body = response.json()
    return body["device_id"], body["token"]


def upload(token, report=REPORT):
    with make_client() as device:
        return device.post("/devices/reports", json=report, headers={"Authorization": f"Bearer {token}"})


def listed(client, device_id):
    return next(item for item in client.get("/devices").json() if item["id"] == device_id)


def test_pair_then_report(client):
    code = new_code(client)
    assert len(code) == 9 and code[4] == "-"

    device_id, token = pair(client, code=code.lower().replace("-", " "))  # forgiving about case and spaces
    assert token.startswith("shd_")

    device = listed(client, device_id)
    assert device["name"] == "MacBook Air"
    assert device["os_version"] == "27.2.1"
    latest = device["latest_report"]
    assert (latest["passed"], latest["failed"], latest["unknown"]) == (1, 1, 1)
    assert [check["id"] for check in latest["checks"]] == ["disk_encryption", "firewall", "pending_updates"]

    newer = copy.deepcopy(REPORT)
    newer["device"]["os_version"] = "27.3"
    newer["checks"][1].update(status="pass", evidence="Firewall is enabled. (State = 1)", fix=None)
    assert upload(token, newer).status_code == 201
    device = listed(client, device_id)
    assert device["os_version"] == "27.3"
    assert device["latest_report"]["failed"] == 0


def test_only_hashes_are_stored(client):
    code = new_code(client)
    device_id, token = pair(client, code=code)
    with owner_db() as db:
        device = db.get(models.Device, device_id)
        assert device.token_hash != token and token not in device.token_hash
        assert db.scalar(select(func.count()).select_from(models.DevicePairingCode)
                         .where(models.DevicePairingCode.code_hash == code)) == 0


def test_codes_work_once(client):
    code = new_code(client)
    pair(client, code=code)
    with make_client() as device:
        again = device.post("/devices/pair", json={"code": code, "report": REPORT})
    assert again.status_code == 400
    assert "isn't valid" in again.json()["detail"]


def test_codes_expire(client):
    code = new_code(client)
    with owner_db() as db:
        row = db.scalar(select(models.DevicePairingCode)
                        .where(models.DevicePairingCode.code_hash == devices._hash(devices.normalize_code(code))))
        row.expires_at = models.utc_now() - timedelta(seconds=1)
        db.commit()
    with make_client() as device:
        assert device.post("/devices/pair", json={"code": code, "report": REPORT}).status_code == 400


def test_guessing_codes_is_rate_limited(client):
    with make_client() as device:
        for _ in range(10):
            assert device.post("/devices/pair", json={"code": "AAAA-AAAA", "report": REPORT}).status_code == 400
        blocked = device.post("/devices/pair", json={"code": new_code(client), "report": REPORT})
    assert blocked.status_code == 429
    assert "Retry-After" in blocked.headers


@pytest.mark.parametrize("change", [
    lambda r: r["device"].__setitem__("serial_number", "C02XYZ"),     # more than the checker promises
    lambda r: r.__setitem__("user_name", "sam"),
    lambda r: r["checks"][0].__setitem__("raw_output", "…"),
    lambda r: r["checks"].append(dict(r["checks"][0])),                # the same check twice
    lambda r: r["checks"][0].__setitem__("status", "maybe"),
    lambda r: r["checks"][0].__setitem__("evidence", "x" * 301),
    lambda r: r.__setitem__("platform", "linux"),
    lambda r: r.__setitem__("checks", []),
])
def test_reports_must_match_the_checkers_format(client, change):
    _, token = pair(client)
    bad = copy.deepcopy(REPORT)
    change(bad)
    assert upload(token, bad).status_code == 422


def test_reports_need_a_valid_token(client):
    assert upload("shd_not-a-real-token").status_code == 401
    assert upload("").status_code == 401
    with make_client() as device:
        assert device.post("/devices/reports", json=REPORT).status_code == 401
    # A person's session doesn't count as a device.
    assert client.post("/devices/reports", json=REPORT).status_code == 401


def test_removing_a_device_stops_its_token(client):
    device_id, token = pair(client)
    assert client.delete(f"/devices/{device_id}").status_code == 204
    assert upload(token).status_code == 401
    assert all(item["id"] != device_id for item in client.get("/devices").json())
    with owner_db() as db:
        assert db.scalar(select(func.count()).select_from(models.DeviceReport)
                         .where(models.DeviceReport.device_id == device_id)) == 0


def test_rename(client):
    device_id, _ = pair(client)
    renamed = client.patch(f"/devices/{device_id}", json={"name": "Sam's laptop"})
    assert renamed.status_code == 200
    assert renamed.json()["name"] == "Sam's laptop"
    assert client.patch(f"/devices/{device_id}", json={"name": ""}).status_code == 422
    assert client.patch("/devices/999999", json={"name": "x"}).status_code == 404


def test_only_the_newest_reports_are_kept(client, monkeypatch):
    monkeypatch.setattr(devices, "REPORTS_KEPT_PER_DEVICE", 3)
    device_id, token = pair(client)
    for _ in range(5):
        assert upload(token).status_code == 201
    with owner_db() as db:
        assert db.scalar(select(func.count()).select_from(models.DeviceReport)
                         .where(models.DeviceReport.device_id == device_id)) == 3


def test_pairing_and_changes_are_audited(client):
    device_id, _ = pair(client)
    client.patch(f"/devices/{device_id}", json={"name": "Audited Mac"})
    client.delete(f"/devices/{device_id}")
    actions = [event["action"] for event in client.get("/audit", params={"category": "device", "limit": 20}).json()["items"]
               if event["entity_id"] in (str(device_id), None)]
    assert {"device.pairing_code", "device.pair", "device.update", "device.delete"} <= set(actions)


def test_members_can_see_devices_but_not_manage_them(client):
    device_id, _ = pair(client)
    client.post("/users", json={
        "name": "Device Member", "email": "device.member@example.com", "temporary_password": "temporary pass 123",
    })
    with make_client() as member:
        member.post("/auth/login", json={"email": "device.member@example.com", "password": "temporary pass 123"})
        member.post("/auth/change-password", json={
            "current_password": "temporary pass 123", "new_password": "member own passphrase",
        })
        assert any(item["id"] == device_id for item in member.get("/devices").json())
        assert member.post("/devices/pairing-codes").status_code == 403
        assert member.patch(f"/devices/{device_id}", json={"name": "x"}).status_code == 403
        assert member.delete(f"/devices/{device_id}").status_code == 403


def test_signed_out_people_see_nothing():
    with make_client() as anonymous:
        assert anonymous.get("/devices").status_code == 401
        assert anonymous.post("/devices/pairing-codes").status_code == 401


def test_the_real_checkers_report_is_accepted(client):
    """Drift check: a report built by agent/checker must pass the server's schema."""
    sys.path.insert(0, str(AGENT_DIR))
    try:
        from checker.macos import CommandResult
        from checker.report import build_report
    finally:
        sys.path.remove(str(AGENT_DIR))

    outputs = {
        "fdesetup": "FileVault is On.\n",
        "socketfilterfw": "Firewall is disabled. (State = 0)\n",
        "spctl": "assessments enabled\n",
        "csrutil": "System Integrity Protection status: enabled.\n",
        "sw_vers": "27.2.1\n",
        "softwareupdate": "Automatic checking for updates is turned on\n",
        "defaults": "1\n",
        "tmutil": "tmutil: No destinations configured.\n",
        "system_profiler": '{"SPHardwareDataType": [{"machine_name": "MacBook Neo"}]}',
    }

    def run(args, timeout):
        name = args[0].rsplit("/", 1)[-1]
        if name == "sysadminctl":
            return CommandResult(stderr="sysadminctl[1:2] screenLock delay is 300 seconds\n", returncode=0)
        return CommandResult(stdout=outputs[name], returncode=0)

    report = build_report(run=run)
    device_id, _ = pair(client, report=report)
    assert listed(client, device_id)["latest_report"]["failed"] == 2


WINDOWS_SAMPLE = AGENT_DIR / "windows" / "tests" / "sample-report.json"


def test_the_windows_checkers_report_is_accepted(client):
    """Drift check: agent/windows/tests/run-tests.ps1 writes this sample (and CI
    checks it's up to date), so a Windows report must pass the server's schema."""
    report = json.loads(WINDOWS_SAMPLE.read_text(encoding="utf-8"))
    assert report["platform"] == "windows"
    device_id, token = pair(client, report=report)
    device = listed(client, device_id)
    assert (device["platform"], device["os_name"]) == ("windows", "Windows 11")
    assert device["latest_report"]["failed"] == report["summary"]["fail"]
    assert upload(token, report).status_code == 201


def test_a_device_keeps_the_platform_it_paired_with(client):
    _, token = pair(client)  # a Mac
    windows = copy.deepcopy(REPORT)
    windows["platform"] = "windows"
    response = upload(token, windows)
    assert response.status_code == 422
    assert "paired as macos" in response.text
