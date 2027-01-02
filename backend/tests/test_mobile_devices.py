"""Phones and tablets: self-checks, who may change what, the score and the reminders."""

from datetime import date, timedelta

import pytest
from sqlalchemy import select, update

from app import mobile_api, mobile_checks, models, tenancy
from app.database import SessionLocal
from app.security import login_limiter
from tests.conftest import TEST_OWNER, make_client, owner_db, sign_in_owner, wipe_database

MEMBER = {"name": "Sam Member", "email": "sam@example.com", "temporary_password": "temporary pass 123"}
MEMBER_PASSWORD = "sam's own long passphrase"


@pytest.fixture
def owner(migrated_database):
    """An owner on a freshly wiped database."""
    wipe_database()
    login_limiter.reset()
    with make_client() as client:
        yield sign_in_owner(client)
    login_limiter.reset()


@pytest.fixture
def member(owner):
    created = owner.post("/users", json=MEMBER)
    assert created.status_code == 201, created.text
    with make_client() as client:
        client.post("/auth/login", json={"email": MEMBER["email"], "password": MEMBER["temporary_password"]})
        client.post("/auth/change-password", json={
            "current_password": MEMBER["temporary_password"], "new_password": MEMBER_PASSWORD,
        })
        client.user_id = created.json()["id"]
        yield client


def add(client, name="Riley's iPhone", kind="iphone", **extra):
    response = client.post("/mobile-devices", json={"name": name, "kind": kind, **extra})
    assert response.status_code == 201, response.text
    return response.json()


def answers(kind="iphone", default="done", **overrides):
    return {check.id: overrides.get(check.id, default) for check in mobile_checks.checks_for(kind)}


def check(client, device, **body):
    return client.post(f"/mobile-devices/{device['id']}/checks", json={"answers": answers(device["kind"]), **body})


def my_id(client):
    return client.get("/auth/me").json()["id"]


def reminders(client, kinds=("phone_to_fix", "phone_recheck")):
    body = client.get("/reminders", params={"today": date.today().isoformat()}).json()
    return [item for item in body["items"] if item["kind"] in kinds]


def age_checks(days):
    with owner_db() as db:
        db.execute(update(models.MobileCheck).values(checked_at=models.utc_now() - timedelta(days=days)))
        db.commit()


def assess_one_control(client):
    """A score only exists once a control is assessed."""
    response = client.post("/assessments", json={"control_key": "AC-01", "title": "MFA", "status": "in_place"})
    assert response.status_code == 201, response.text


def current_score(client):
    return client.get("/overview").json()["score"]


def audit_actions(client):
    return [item["action"] for item in client.get("/audit", params={"category": "device"}).json()["items"]]


# -----------------------------------------
# The checks
# -----------------------------------------

def test_each_kind_has_its_own_checks_with_steps(owner):
    listed = owner.get("/mobile-devices/checks").json()
    assert {kind: len(items) for kind, items in listed.items()} == {"iphone": 8, "ipad": 7, "android": 8}
    for items in listed.values():
        assert len({item["id"] for item in items}) == len(items)
        assert all(item["title"] and item["why"] and item["how"] for item in items)
    assert "stolen_device" in {item["id"] for item in listed["iphone"]}
    assert "stolen_device" not in {item["id"] for item in listed["ipad"]}
    assert {item["id"] for item in listed["android"] if item["core"]} == {"screen_lock", "up_to_date"}


@pytest.mark.parametrize("body, reason", [
    ({"answers": answers(default="done") | {"extra": "done"}}, "Unknown check"),
    ({"answers": {k: v for k, v in answers().items() if k != "find_my"}}, "Missing: find_my"),
    ({"answers": answers("android")}, "Unknown check"),
])
def test_answers_must_match_the_device_exactly(owner, body, reason):
    device = add(owner)
    response = owner.post(f"/mobile-devices/{device['id']}/checks", json=body)
    assert response.status_code == 422
    assert reason in response.json()["detail"]


@pytest.mark.parametrize("body", [
    {"answers": answers(default="yes")},
    {"answers": answers(), "verified": True},
    {"answers": answers(), "os_version": "x" * 41},
])
def test_invalid_answers_and_fields_are_refused(owner, body):
    device = add(owner)
    assert owner.post(f"/mobile-devices/{device['id']}/checks", json=body).status_code == 422
    assert owner.get("/mobile-devices").json()[0]["latest_check"] is None


def test_a_check_is_saved_and_not_sure_counts_as_not_done(owner):
    device = add(owner)
    response = owner.post(f"/mobile-devices/{device['id']}/checks", json={
        "answers": answers(find_my="not_yet", backup="not_sure"), "os_version": " 26.2 ",
    })
    assert response.status_code == 201, response.text
    latest = response.json()["latest_check"]
    assert (latest["done"], latest["not_done"]) == (6, 2)
    assert latest["os_version"] == "26.2"
    assert latest["checked_by"] == TEST_OWNER["name"]
    assert latest["answers"]["backup"] == "not_sure"


def test_only_the_newest_20_checks_are_kept(owner):
    device = add(owner)
    for _ in range(mobile_api.CHECKS_KEPT_PER_DEVICE + 3):
        assert check(owner, device).status_code == 201
    with SessionLocal() as db, tenancy.unscoped(db):
        kept = db.scalars(select(models.MobileCheck)).all()
    assert len(kept) == 20


def test_removing_a_device_removes_its_checks(owner):
    device = add(owner)
    check(owner, device)
    assert owner.delete(f"/mobile-devices/{device['id']}").status_code == 204
    assert owner.get("/mobile-devices").json() == []
    with SessionLocal() as db, tenancy.unscoped(db):
        assert db.scalars(select(models.MobileCheck)).all() == []


# -----------------------------------------
# Who may do what
# -----------------------------------------

def test_a_new_device_belongs_to_whoever_adds_it(owner, member):
    mine = add(owner)
    assert mine["owner_user_id"] == my_id(owner) and mine["owner_name"] == TEST_OWNER["name"]
    theirs = add(member, "Sam's Pixel", "android")
    assert theirs["owner_user_id"] == member.user_id and theirs["owner_name"] == MEMBER["name"]


def test_owners_can_add_a_device_for_someone_else_or_nobody(owner, member):
    for_sam = add(owner, "Sam's iPad", "ipad", owner_user_id=member.user_id)
    assert for_sam["owner_name"] == MEMBER["name"]
    shared = add(owner, "Kitchen tablet", "ipad", owner_user_id=None)
    assert shared["owner_user_id"] is None
    assert owner.post("/mobile-devices", json={"name": "x", "kind": "ipad", "owner_user_id": 999999}).status_code == 422


def test_members_can_only_add_their_own(owner, member):
    owner_id = my_id(owner)
    assert member.post("/mobile-devices", json={"name": "x", "kind": "iphone", "owner_user_id": owner_id}).status_code == 403
    assert member.post("/mobile-devices", json={"name": "x", "kind": "iphone", "owner_user_id": None}).status_code == 403
    assert add(member, owner_user_id=member.user_id)["owner_user_id"] == member.user_id


def test_members_manage_their_own_device_but_not_others(owner, member):
    owners_phone = add(owner)
    sams_phone = add(member, "Sam's Pixel", "android")

    listed = {item["id"]: item for item in member.get("/mobile-devices").json()}
    assert listed[owners_phone["id"]]["can_manage"] is False  # visible, read-only
    assert listed[sams_phone["id"]]["can_manage"] is True

    assert check(member, owners_phone).status_code == 403
    assert member.patch(f"/mobile-devices/{owners_phone['id']}", json={"name": "taken"}).status_code == 403
    assert member.delete(f"/mobile-devices/{owners_phone['id']}").status_code == 403
    assert owner.get("/mobile-devices").json()[0]["latest_check"] is None

    assert check(member, sams_phone).status_code == 201
    assert member.patch(f"/mobile-devices/{sams_phone['id']}", json={"name": "Sam's phone"}).json()["name"] == "Sam's phone"
    assert member.delete(f"/mobile-devices/{sams_phone['id']}").status_code == 204


def test_only_owners_change_whose_device_it_is(owner, member):
    sams_phone = add(member, "Sam's Pixel", "android")
    response = member.patch(f"/mobile-devices/{sams_phone['id']}", json={"owner_user_id": None})
    assert response.status_code == 403
    moved = owner.patch(f"/mobile-devices/{sams_phone['id']}", json={"owner_user_id": my_id(owner)})
    assert moved.status_code == 200 and moved.json()["owner_name"] == TEST_OWNER["name"]
    # Sam no longer manages it.
    assert check(member, sams_phone).status_code == 403


def test_owners_can_check_any_device(owner, member):
    sams_phone = add(member, "Sam's Pixel", "android")
    assert check(owner, sams_phone).status_code == 201


def test_deleting_a_person_leaves_their_device_with_nobody(owner, member):
    sams_phone = add(member, "Sam's Pixel", "android")
    assert owner.delete(f"/users/{member.user_id}").status_code == 204
    listed = owner.get("/mobile-devices").json()
    assert [(item["id"], item["owner_user_id"]) for item in listed] == [(sams_phone["id"], None)]


def test_signed_out_visitors_get_nothing(owner):
    with make_client() as visitor:
        assert visitor.get("/mobile-devices").status_code == 401
        assert visitor.get("/mobile-devices/checks").status_code == 401


def test_changes_are_audited_in_the_devices_category(owner):
    device = add(owner)
    check(owner, device)
    owner.patch(f"/mobile-devices/{device['id']}", json={"name": "Riley's phone"})
    owner.delete(f"/mobile-devices/{device['id']}")
    assert audit_actions(owner)[:4] == [
        "device.phone_remove", "device.phone_update", "device.phone_check", "device.phone_add",
    ]


# -----------------------------------------
# The score
# -----------------------------------------

def test_self_checks_alone_bring_in_the_devices_part(owner):
    assess_one_control(owner)
    assert current_score(owner)["devices_points"] is None
    device = add(owner)
    assert current_score(owner)["devices_points"] is None  # added, but not checked yet

    owner.post(f"/mobile-devices/{device['id']}/checks", json={
        "answers": answers(find_my="not_yet", backup="not_sure"),
    })
    result = current_score(owner)
    # 6 of 8 done, all at half weight: 20 * 3 / 4
    assert result["devices_points"] == 15 and result["devices_max"] == 20
    assert (result["self_checked_devices"], result["self_checks_done"], result["self_checks_not_done"]) == (1, 6, 2)


def test_a_self_check_counts_half_as_much_as_a_verified_check(owner):
    assess_one_control(owner)
    with owner_db() as db:
        device = models.Device(name="Mac", platform="macos", model="MacBook", os_name="macOS",
                               os_version="26.2", token_hash="x" * 64)
        db.add(device)
        db.flush()
        db.add(models.DeviceReport(device_id=device.id, collected_at=models.utc_now(), checker_version="1.0.0",
                                   os_version="26.2", passed=4, failed=0, unknown=0, checks=[]))
        db.commit()
    assert current_score(owner)["devices_points"] == 20

    phone = add(owner)
    owner.post(f"/mobile-devices/{phone['id']}/checks", json={"answers": answers(default="not_yet")})
    # Verified 4 of 4 (weight 4) and self-checked 0 of 8 (weight 4): 20 * 4 / 8
    assert current_score(owner)["devices_points"] == 10


def test_checks_older_than_180_days_stop_counting(owner):
    assess_one_control(owner)
    device = add(owner)
    check(owner, device)
    age_checks(mobile_checks.STALE_AFTER_DAYS - 1)
    assert current_score(owner)["devices_points"] == 20

    age_checks(mobile_checks.STALE_AFTER_DAYS + 1)
    result = current_score(owner)
    assert result["devices_points"] is None
    assert (result["self_checked_devices"], result["self_checks_stale"]) == (0, 1)
    listed = owner.get("/mobile-devices").json()[0]
    assert listed["stale"] is True and listed["recheck_due"] is True


def test_the_score_uses_each_devices_latest_check(owner):
    assess_one_control(owner)
    device = add(owner)
    owner.post(f"/mobile-devices/{device['id']}/checks", json={"answers": answers(default="not_yet")})
    check(owner, device)
    assert current_score(owner)["devices_points"] == 20


# -----------------------------------------
# Reminders
# -----------------------------------------

def test_a_device_never_checked_gets_a_gentle_reminder(owner):
    device = add(owner)
    found = reminders(owner)
    assert [(item["key"], item["severity"]) for item in found] == [(f"phone:{device['id']}:unchecked", "info")]
    check(owner, device)
    assert reminders(owner) == []


def test_things_to_fix_are_urgent_when_the_lock_or_updates_are_missing(owner):
    device = add(owner)
    owner.post(f"/mobile-devices/{device['id']}/checks", json={"answers": answers(find_my="not_yet")})
    [found] = reminders(owner)
    assert found["kind"] == "phone_to_fix" and found["severity"] == "warning"
    assert "1 thing to fix (Find My)" in found["title"]

    owner.post(f"/mobile-devices/{device['id']}/checks", json={"answers": answers(passcode="not_sure")})
    [found] = reminders(owner)
    assert found["severity"] == "urgent"


def test_a_device_checked_long_ago_is_due_a_recheck(owner):
    device = add(owner)
    check(owner, device)
    age_checks(mobile_checks.RECHECK_AFTER_DAYS - 1)
    assert reminders(owner) == []
    age_checks(mobile_checks.RECHECK_AFTER_DAYS + 1)
    [found] = reminders(owner)
    assert found["kind"] == "phone_recheck" and found["severity"] == "warning"
    assert found["key"].startswith(f"phone:{device['id']}:recheck:")


def test_members_are_reminded_only_about_their_own_devices(owner, member):
    add(owner)
    sams = add(member, "Sam's Pixel", "android")
    assert [item["key"] for item in reminders(member)] == [f"phone:{sams['id']}:unchecked"]
    assert len(reminders(owner)) == 2  # owners see every device


def test_every_check_has_a_short_name_that_doesnt_say_its_on():
    """"2 things to fix (Backup is on)" would read as if it's fine."""
    for checks in mobile_checks.CHECKS.values():
        for check in checks:
            assert check.short and len(check.short) < 30
            assert not {"on", "is", "are", "says"} & set(check.short.split()), check.short
    assert set(mobile_checks.SHORT) == {check.id for checks in mobile_checks.CHECKS.values() for check in checks}
