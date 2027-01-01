"""The network score: what counts, what's left out, and what each fix is worth."""

from datetime import timedelta

import pytest
from sqlalchemy import select

from app import models, network, network_score, network_steps
from tests.test_network import ROUTER, THIS_MAC, by_name, home, places, thing  # noqa: F401

ALL_YES = {key: "yes" for key in network_score.SETUP}


def device(number=1, answer="mine", steps=(), checklist=("update", "password"), called="Den TV"):
    return {"id": number, "answer": answer, "steps": list(steps), "checklist": checklist, "called": called}


def part(result, key):
    return next(item for item in result["parts"] if item["key"] == key)


def test_the_four_parts_and_their_weights():
    assert network_score.PARTS == {"setup": 30, "checks": 30, "actions": 20, "weaknesses": 20}
    assert sum(network_score.SETUP.values()) == 30 and sum(network_score.ACTIONS.values()) == 20


def test_everything_done_and_nothing_done():
    done = network_score.work_out(ALL_YES, [device(steps=["update", "password"]), device(2, "not_mine", network_steps.NOT_MINE)])
    assert done["score"] == 100 and done["fixes"] == []
    nothing = network_score.work_out({key: "no" for key in ALL_YES}, [device(answer=None), device(2, "not_mine")])
    assert part(nothing, "setup")["points"] == 0 and nothing["score"] == round(100 * 4 / 43)  # one of two looked at


def test_what_isnt_checked_yet_changes_nothing():
    tv = device(steps=["update"])
    known = {"admin_password": "yes", "updates": "no", "wifi_security": "yes"}
    before = network_score.work_out(known, [tv])
    # 13 of 20 for the setup, 8 of 8 looked at, 3.5 of 7 for the checklist.
    assert before["score"] == round(100 * 24.5 / 35)
    assert (before["checked"], before["of"]) == (5, 11)
    unknown = network_score.work_out({**known, "guest": "unknown"}, [tv])
    assert unknown == before
    for key in ("checks", "weaknesses"):
        assert part(before, key)["points"] is None and part(before, key)["of"] == 0


def test_turned_off_is_the_good_answer_and_everyone_had_to_say_it():
    off = {"wps": "yes", "upnp": "yes", "file_sharing": "yes"}
    setup = lambda answers: part(network_score.work_out(answers, []), "setup")  # noqa: E731
    assert (setup(off)["points"], setup(off)["of"]) == (7, 7)
    assert (setup({**off, "upnp": "no"})["points"], setup({**off, "upnp": "no"})["of"]) == (4, 7)
    assert (setup({**off, "upnp": "unknown"})["points"], setup({**off, "upnp": "unknown"})["of"]) == (4, 4)


def test_no_number_from_too_little():
    one = network_score.work_out({}, [device(checklist=())])
    assert one["score"] is None and one["needed"] == 2 and one["fixes"] == []
    assert network_score.work_out({"guest": "yes"}, [device(checklist=())])["needed"] == 1
    assert network_score.work_out({"guest": "yes", "updates": "no"}, [device(checklist=())])["score"] is not None


def test_only_what_applies_is_counted():
    keys = lambda devices: [check["key"] for check in part(network_score.work_out({}, devices), "actions")["checks"]]  # noqa: E731
    assert keys([device(checklist=())]) == ["looked"]
    assert keys([device(answer="not_mine")]) == ["looked", "not_mine"]
    assert keys([device(answer="not_sure")]) == ["looked"]
    assert keys([device()]) == ["looked", "checklists"]
    assert keys([]) == []


@pytest.mark.parametrize("answers, devices", [
    ({"admin_password": "no", "updates": "no", "wifi_security": "no", "guest": "no"}, [device()]),
    ({"admin_password": "yes", "updates": "no", "guest": "yes"}, [device(), device(2, None), device(3, "not_mine", ["block"], called="Unknown device")]),
    ({"admin_password": "no", "updates": "yes"}, [device(1), device(2, checklist=("update", "password", "two_step", "guest"), called="Camera")]),
    (ALL_YES, [device(steps=["update", "password"]), device(2, None), device(3, None)]),
])
def test_each_fix_is_worth_exactly_what_it_says(answers, devices):
    before = network_score.work_out(answers, devices)
    assert 1 <= len(before["fixes"]) <= 3
    gains = [fix["gain"] for fix in before["fixes"]]
    assert gains == sorted(gains, reverse=True) and gains[-1] > 0
    for fix in before["fixes"]:
        after_answers, after = dict(answers), [dict(item) for item in devices]
        if fix["key"] in network_score.SETUP:
            after_answers[fix["key"]] = "yes"
        elif fix["key"] == "looked":
            after = [{**item, "answer": "mine", "checklist": ()} if item["answer"] is None else item for item in after]
        else:
            fixed = next(item for item in after if item["id"] == fix["device"]["id"])
            assert fixed["called"] == fix["device"]["name"]
            fixed["steps"] = [*network_steps.NOT_MINE, *fixed["checklist"]]
        assert network_score.work_out(after_answers, after)["score"] - before["score"] == fix["gain"], fix


def test_the_score_after_all_of_them_is_the_real_one():
    answers = {"admin_password": "no", "updates": "yes", "guest": "yes"}
    camera, other = device(2, checklist=("update", "password", "two_step", "guest"), called="Camera"), device(3, "not_mine", ["block"], called="Other")
    before = network_score.work_out(answers, [device(1, steps=["update", "password"]), camera, other])
    assert [fix["key"] for fix in before["fixes"]] and before["score"] < before["after"]
    done = {fix["key"] for fix in before["fixes"]}
    after = network_score.work_out({**answers, **({"admin_password": "yes"} if "admin_password" in done else {})}, [
        device(1, steps=["update", "password"]), {**camera, "steps": list(camera["checklist"])} if "checklists" in done else camera,
        {**other, "steps": list(network_steps.NOT_MINE)} if "not_mine" in done else other])
    assert after["score"] == before["after"]
    assert network_score.work_out({}, [])["after"] is None


def test_only_finished_things_count():
    devices = [device(1), device(2, "not_sure"), device(3, None), device(4, "not_mine", ["block"]), device(5, "not_mine", network_steps.NOT_MINE)]
    checks = {check["key"]: (check["done"], check["of"]) for check in part(network_score.work_out({}, devices), "actions")["checks"]}
    assert checks == {"looked": (3, 5), "not_mine": (1, 2), "checklists": (0, 2)}


def test_with_many_devices_the_one_with_most_to_do_comes_first():
    speakers = [device(n, called=f"Speaker {n}") for n in range(1, 40)]
    camera = device(50, checklist=("update", "password", "two_step", "guest"), called="Camera")
    fixes = network_score.work_out({"guest": "yes", "updates": "yes"}, [*speakers, camera, device(60)])["fixes"]
    assert [fix["device"]["name"] for fix in fixes] == ["Camera"]


def test_steps_for_a_device_that_is_away_arent_suggested():
    away = {**device(1, called="Beach camera"), "here": False}
    result = network_score.work_out({"guest": "yes", "updates": "yes"}, [away, {**device(2), "here": True}])
    assert [fix["device"]["name"] for fix in result["fixes"]] == ["Den TV"]
    assert part(result, "actions")["checks"][1]["of"] == 4  # it still counts


def test_on_the_page(home):  # noqa: F811
    assert home.page()["score"] is None
    assert home.agree()["score"] is None
    page = home.scan(ROUTER, THIS_MAC, thing(30, names=["Den TV"]))
    assert page["score"]["score"] is None and page["score"]["needed"] == 2
    page = home.owner.patch("/network", json={"answers": {"admin_password": "no", "updates": "yes", "wifi_security": "unknown"}}).json()
    # Setup 7 of 15, two of three devices looked at.
    assert page["score"]["score"] == round(100 * (7 + 8 * 2 / 3) / 23)
    assert page["score"]["fixes"][0]["key"] == "admin_password"
    home.owner.post("/network/devices/answers", json={"ids": [by_name(page, "Den TV")["id"]], "answer": "mine"})
    assert part(home.page()["score"], "actions")["checks"][1] == {"key": "checklists", "worth": 7, "points": 0.0, "done": 0, "of": 3}
    for wrong in ({"admin_password": "maybe"}, {"score": 100}):
        assert home.owner.patch("/network", json={"answers": wrong}).status_code == 422


def test_since_last_week(home):  # noqa: F811
    home.scan(ROUTER, THIS_MAC)
    answers = {"admin_password": "no", "updates": "no", "guest": "yes"}
    first = home.owner.patch("/network", json={"answers": answers}).json()["score"]
    assert first["trend"] is None
    for _ in range(3):
        home.page()
    with home.db() as db:
        rows = list(db.scalars(select(models.NetworkScore)))
        assert [(row.score, row.checked) for row in rows] == [(first["score"], 4)]  # only when it changes
        rows[0].recorded_at -= timedelta(days=8)
        db.commit()
    page = home.owner.patch("/network", json={"answers": {"admin_password": "yes"}}).json()
    assert page["score"]["trend"] == {"change": page["score"]["score"] - first["score"], "same_checks": True}
    page = home.owner.patch("/network", json={"answers": {"wifi_security": "yes"}}).json()
    assert page["score"]["trend"]["same_checks"] is False
    # A change in between isn't last week.
    with home.db() as db:
        db.scalars(select(models.NetworkScore).order_by(models.NetworkScore.id.desc())).first().recorded_at -= timedelta(days=3)
        db.commit()
    assert home.page()["score"]["trend"]["change"] == page["score"]["score"] - first["score"]
    # Too little is known again: no number, and no trend.
    page = home.owner.patch("/network", json={"answers": dict.fromkeys([*answers, "wifi_security"])}).json()
    assert page["score"]["score"] is None and page["score"]["trend"] is None


def test_another_workspace_doesnt_change_yours(places):  # noqa: F811
    a, b = places("a"), places("b")
    for place, answer in ((a, "yes"), (b, "no")):
        place.scan(ROUTER, THIS_MAC)
        place.owner.patch("/network", json={"answers": dict.fromkeys(network_score.SETUP, answer)})
    assert a.page()["score"]["score"] == 100
    assert b.page()["score"]["score"] == round(100 * 8 / 38)
    b.scan(ROUTER, *(thing(n) for n in range(40, 60)))
    assert a.page()["score"]["score"] == 100
    with a.db() as db:
        assert {row.score for row in db.scalars(select(models.NetworkScore))} == {100}
    a.owner.delete("/network")
    with a.db() as db:
        assert db.scalars(select(models.NetworkScore)).all() == []
    with b.db() as db:
        assert db.scalars(select(models.NetworkScore)).all()


def test_a_new_router_starts_over(home):  # noqa: F811
    home.scan(ROUTER, THIS_MAC)
    said = {**ALL_YES, "router": "netgear", "count": 9, "extenders": "yes", "asked": True}
    home.owner.patch("/network", json={"answers": said})
    assert home.scan(ROUTER, THIS_MAC)["answers"] == said
    page = home.scan(thing(1, router=True, hardware="00:00:5e:00:53:99", names=["New router"]), THIS_MAC)
    assert page["answers"] == {"count": 9, "extenders": "yes", "asked": True}
    assert page["score"]["score"] is None
    assert network.ABOUT_ROUTER == {*network_score.SETUP, "router"}
