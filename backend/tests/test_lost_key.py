"""The whole story, on a throwaway copy with a throwaway key: rehearse, switch encryption on, lose the key, carry on,
and find the key again. Only commands and web pages, as a person would (tests/test_key_change.py has the parts)."""

import os

import pytest

from app import backup, data_key, sealing, switch_on, two_step
from tests.databases import sqlite_only
from tests.test_devices import REPORT
from tests.test_key_change import PASSWORD, copy, downgrade, own_place, set_up  # noqa: F401

pytestmark = [sqlite_only, pytest.mark.skipif(os.name != "posix", reason="Needs a Mac or Linux terminal")]


def sign_in_with_app(copy, secret):  # noqa: F811
    copy.sql("UPDATE users SET two_step_last_step = NULL")  # instead of waiting 30 seconds for the next code
    assert copy.sign_in() == {"two_step_required": True}
    return copy.post("/auth/login/two-step", {"code": two_step.code_at(secret, two_step.current_step())}).status_code


def unreadable(copy) -> tuple[list, list]:  # noqa: F811
    return ([device["latest_report"]["unreadable"] for device in copy.web.get("/devices").json()],
            [phone["latest_check"]["unreadable"] for phone in copy.web.get("/mobile-devices").json()])


def test_from_the_rehearsal_to_a_lost_key_and_back(copy):  # noqa: F811
    database = copy.folder / "hub.db"
    made = set_up(copy)
    key, secret = made["key"], made["secret"]
    copy.stop()
    downgrade(copy)
    assert copy.run("key", "check", answer=key.text(), prompt="Paste")[0] == 0

    # The rehearsal, then the update itself.
    before = backup.checksum(database)
    code, said = copy.run("rehearse-encryption")
    assert code == 0 and said.rstrip().endswith("PASS"), said
    assert backup.checksum(database) == before
    code, said = copy.run("apply-migrations", answer=key.fingerprint[-4:], prompt="last 4 characters")
    assert code == 0 and "Encryption is on" in said, said
    copy.start()
    assert sign_in_with_app(copy, secret) == 200 and unreadable(copy) == ([False], [False])
    copy.stop()

    # The key is missing, then it's the wrong one. The site won't start, and changes nothing.
    before = backup.checksum(database)
    copy.key.unlink()
    said = copy.refuses_to_start()
    assert key.fingerprint in said and "key found" in said and "key lost" in said
    assert not copy.key.exists()  # it didn't quietly make another
    wrong = data_key.new_key("mac")
    copy.key.write_text(wrong.text())
    copy.key.chmod(0o600)
    said = copy.refuses_to_start()
    assert key.fingerprint in said and wrong.text() not in said
    assert backup.checksum(database) == before

    # The saved copy puts it right.
    copy.key.unlink()
    code, said = copy.run("key", "found", answer=key.text(), prompt="Paste")
    assert code == 0, said
    assert backup.checksum(database) == before
    copy.start()
    assert sign_in_with_app(copy, secret) == 200 and unreadable(copy) == ([False], [False])
    copy.stop()

    # Now there's no copy anywhere. Going on without it: a recovery code still signs in.
    for left in copy.key.parent.iterdir():
        left.unlink()
    code, said = copy.run("key", "lost", answer="LOST", prompt="Type LOST")
    assert code == 0 and "Backup saved first" in said, said
    new = data_key.parse(copy.key.read_text())
    assert new.fingerprint != key.fingerprint
    copy.start()
    assert sign_in_with_app(copy, secret) == 400
    assert copy.post("/auth/login/two-step", {"code": made["recovery"][0]}).status_code == 200
    assert unreadable(copy) == ([True], [True])

    # Two-step sign-in again, with a new secret.
    assert copy.run("disable-two-step", "olive@example.com")[0] == 0
    assert copy.sign_in()["email"] == "olive@example.com"
    again = copy.post("/auth/two-step/start", {"password": PASSWORD}).json()["key"].replace(" ", "")
    assert again != secret
    code = two_step.code_at(again, two_step.current_step())
    assert copy.post("/auth/two-step/enable", {"code": code}).status_code == 200
    assert sign_in_with_app(copy, again) == 200

    # The computer again, and the phone's check again.
    code = copy.post("/devices/pairing-codes").json()["code"]
    assert copy.post("/devices/pair", {"code": code, "report": REPORT}).status_code == 201
    phone = copy.web.get("/mobile-devices").json()[0]["id"]
    answers = {check["id"]: "done" for check in copy.web.get("/mobile-devices/checks").json()["iphone"]}
    assert copy.post(f"/mobile-devices/{phone}/checks", {"answers": answers}).status_code == 201
    devices, phones = unreadable(copy)
    assert False in devices and phones == [False]
    copy.stop()

    # The old key turns up. Everything from before can be read again, and what's new still can.
    code, said = copy.run("key", "found", answer=key.text(), prompt="Paste")
    assert code == 0 and "can be read again" in said, said
    patch = pytest.MonkeyPatch()
    patch.setenv(data_key.FILE_VARIABLE, str(copy.key))
    sealing.forget_keys()
    values = switch_on.read(database, encrypted=True).values  # raises if one can't be read
    patch.undo()
    sealing.forget_keys()
    assert len([place for place in values if place[0] == "mobile_checks"]) == 2
    copy.start()
    assert sign_in_with_app(copy, again) == 200
    assert not any(sum(unreadable(copy), []))
    shown = copy.stop()
    assert "WARNING" not in shown and not [text for text in (secret, again, "SHKEY-") if text in shown]
