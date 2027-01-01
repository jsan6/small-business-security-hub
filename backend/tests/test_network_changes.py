"""What changed between the last two scans, without keeping a diary of who was home."""

from datetime import timedelta

from sqlalchemy import select

from app import models, network_types
from tests.test_network import ROUTER, THIS_MAC, home, places, thing  # noqa: F401

PRINTER = thing(30, names=["Den printer"], services=["_ipp._tcp"])
TV = thing(31, names=["Lounge TV"], services=["_airplay._tcp"], details={"model": "AppleTV6,2"})
PHONE = thing(32, names=["Kims-iPhone"])


def scan(home, *found):  # noqa: F811
    """home.scan, with your answers moving into the past as well."""
    with home.db() as db:
        for row in db.scalars(select(models.NetworkDevice).where(models.NetworkDevice.answered_at.is_not(None))):
            row.answered_at -= timedelta(minutes=6)
        db.commit()
    return home.scan(*found)


def names(page, part):
    called = {item["id"]: item["name"] for item in page["devices"]}
    return [called[number] for number in page["changes"][part]]


def test_nothing_to_compare_after_one_scan(home):  # noqa: F811
    assert scan(home, ROUTER, THIS_MAC, PRINTER)["changes"] is None


def test_new_gone_quiet_and_newly_recognized(home):  # noqa: F811
    page = scan(home, ROUTER, THIS_MAC, PRINTER, TV)
    tv = next(item["id"] for item in page["devices"] if item["name"] == "Lounge TV")
    home.owner.post("/network/devices/answers", json={"ids": [tv], "answer": "mine"})
    page = scan(home, ROUTER, THIS_MAC, TV, thing(33, names=["Garage camera"]))
    assert names(page, "new") == ["Garage camera"]
    assert names(page, "quiet") == ["Den printer"]
    assert names(page, "recognized") == ["Lounge TV"]  # not the router or this Mac: nobody answered for those


def test_only_the_last_two_scans_count(home):  # noqa: F811
    first = scan(home, ROUTER, THIS_MAC, PRINTER, TV)
    tv = next(item["id"] for item in first["devices"] if item["name"] == "Lounge TV")
    home.owner.post("/network/devices/answers", json={"ids": [tv], "answer": "mine"})
    scan(home, ROUTER, THIS_MAC, thing(33, names=["Garage camera"]))
    changes = scan(home, ROUTER, THIS_MAC, thing(33, names=["Garage camera"]))["changes"]
    assert (changes["new"], changes["quiet"], changes["recognized"], changes["quiet_carried"]) == ([], [], [], 0)


def test_what_people_carry_is_counted_but_never_named(home):  # noqa: F811
    first = scan(home, ROUTER, THIS_MAC, PRINTER, PHONE, thing(34))
    phone = next(item for item in first["devices"] if item["name"] == "Kims-iPhone")
    assert phone["kind"] in network_types.CARRIED
    page = scan(home, ROUTER, THIS_MAC)
    assert names(page, "quiet") == ["Den printer"] and page["changes"]["quiet_carried"] == 2
    assert {"phone", "tablet", "watch", "computer", "unknown"} <= set(network_types.CARRIED) <= set(network_types.KINDS)


def test_a_scan_that_failed_is_not_one_of_the_two(home):  # noqa: F811
    scan(home, ROUTER, THIS_MAC, PRINTER)
    scan(home, ROUTER, THIS_MAC)
    home.later(minutes=6)
    home.owner.post("/network/scans", json={})
    home.send(home.check_in()["scan"]["id"], "problem", problem="not_home")
    assert names(home.page(), "quiet") == ["Den printer"]


def test_turning_it_off_leaves_nothing_to_compare(home):  # noqa: F811
    scan(home, ROUTER, THIS_MAC, PRINTER)
    scan(home, ROUTER, THIS_MAC)
    home.owner.delete("/network")
    assert home.page()["changes"] is None
    with home.db() as db:
        assert db.query(models.NetworkScan).count() == 0


def test_what_a_scan_recognized_by_itself_is_not_called_your_answer(home):  # noqa: F811
    scan(home, ROUTER, THIS_MAC, thing(35, names=["Spare box"]))
    page = scan(home, thing(35, names=["Spare box"], router=True), THIS_MAC)  # that one is the router now
    assert next(item for item in page["devices"] if item["name"] == "Spare box")["answer"] == "mine"
    assert page["changes"]["recognized"] == []
