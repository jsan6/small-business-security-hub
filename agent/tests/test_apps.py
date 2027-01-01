"""The app versions the checker sends: a fixed few, and only which and what version."""

import plistlib

import pytest

from checker import apps, report
from checker.macos import CommandResult


def there(**versions):
    names = {name: versions[key] for key, name in apps.APPS if key in versions}
    return lambda path: {"CFBundleShortVersionString": names[path.split("Applications/", 1)[1]], "CFBundleName": "PRIVATE"} \
        if path.startswith("/Applications/") and path.split("Applications/", 1)[1] in names else None


def test_only_which_and_what_version():
    assert apps.installed(there(chrome="143.0.7499.41", firefox="146.0")) == [
        {"key": "chrome", "version": "143.0.7499.41"}, {"key": "firefox", "version": "146.0"}]
    assert apps.installed(lambda _path: None) == []


def test_it_only_looks_for_the_apps_on_the_list():
    asked = []
    apps.installed(lambda path: asked.append(path))
    assert sorted(asked) == sorted(f"{folder}/{name}" for folder in ("/Applications", "~/Applications") for _key, name in apps.APPS)


@pytest.mark.parametrize("version", [None, 5, "", "x" * 50, "1" * 60, "1.0; rm", "<b>", "1.0\n2"])
def test_a_strange_version_is_left_out(version):
    assert apps.installed(lambda path: {"CFBundleShortVersionString": version}) == []


def test_an_app_in_your_own_folder_counts_once():
    assert apps.installed(lambda path: {"CFBundleShortVersionString": "2.0"} if path.startswith("~") else None)[0] == {"key": "chrome", "version": "2.0"}
    assert len(apps.installed(lambda path: {"CFBundleShortVersionString": "2.0"})) == len(apps.APPS)


def test_real_files_broken_ones_and_big_ones(tmp_path):
    contents = tmp_path / "Made Up.app" / "Contents"
    contents.mkdir(parents=True)
    info = contents / "Info.plist"
    assert apps._read_info(str(tmp_path / "Made Up.app")) is None
    info.write_bytes(plistlib.dumps({"CFBundleShortVersionString": "1.2"}))
    assert apps._read_info(str(tmp_path / "Made Up.app")) == {"CFBundleShortVersionString": "1.2"}
    for broken in (b"not a plist", b"", plistlib.dumps(["a", "list"]), b" " * (apps.LARGEST + 5)):
        info.write_bytes(broken)
        assert apps._read_info(str(tmp_path / "Made Up.app")) == {}


def test_a_problem_there_never_stops_the_report(monkeypatch):
    def broken():
        raise RuntimeError("made up")

    monkeypatch.setattr(apps, "installed", broken)
    built = report.build_report(run=lambda args, timeout=0: CommandResult(error="made up"))
    assert "apps" not in built and len(built["checks"]) > 10


def test_its_in_the_report_and_in_what_you_can_read(monkeypatch):
    monkeypatch.setattr(apps, "installed", lambda: [{"key": "chrome", "version": "143.0"}])
    built = report.build_report(run=lambda args, timeout=0: CommandResult(error="made up"))
    assert built["apps"] == [{"key": "chrome", "version": "143.0"}]
    assert "Google Chrome 143.0" in report.format_pretty(built)
