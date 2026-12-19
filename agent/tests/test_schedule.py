"""The daily schedule, with a temporary home folder and a fake launchctl. Nothing is installed."""

import plistlib
import subprocess

import pytest

from checker import schedule
from checker.client import ClientError


class FakeLaunchctl:
    def __init__(self, bootstrap_rc=0):
        self.calls = []
        self.loaded = False
        self.bootstrap_rc = bootstrap_rc

    def __call__(self, args, **kwargs):
        assert args[0] == "/bin/launchctl" and kwargs["shell"] is False
        self.calls.append(args[1:])
        command = args[1]
        if command == "bootout":
            rc = 0 if self.loaded else 3          # recorded: "Boot-out failed: 3: No such process"
            self.loaded = False
            return subprocess.CompletedProcess(args, rc, "", "")
        if command == "bootstrap":
            self.loaded = self.bootstrap_rc == 0
            return subprocess.CompletedProcess(args, self.bootstrap_rc, "", "Bootstrap failed: 5: Input/output error")
        if command == "print":
            return subprocess.CompletedProcess(args, 0 if self.loaded else 113, "", "")  # recorded: 113 when missing
        raise AssertionError(args)


@pytest.mark.parametrize("text, expected", [("12:30", (12, 30)), ("9:05", (9, 5)), ("00:00", (0, 0)), (" 23:59 ", (23, 59))])
def test_times(text, expected):
    assert schedule.parse_time(text) == expected


@pytest.mark.parametrize("text", ["24:00", "12:60", "noon", "12", "-1:30", "12:30:00"])
def test_bad_times(text):
    with pytest.raises(ClientError):
        schedule.parse_time(text)


def test_install_writes_the_launch_agent_and_loads_it(tmp_path):
    launchctl = FakeLaunchctl()
    done = schedule.install("/opt/hub/agent/check.py", "/usr/bin/python3", "08:15", home=tmp_path, run=launchctl)

    path = tmp_path / "Library/LaunchAgents/com.securityhub.checker.plist"
    assert done == {"time": "08:15", "plist": str(path), "log": str(tmp_path / "Library/Logs/SecurityHub/checker.log")}
    settings = plistlib.loads(path.read_bytes())
    assert settings["Label"] == "com.securityhub.checker"
    assert settings["ProgramArguments"] == [
        "/usr/bin/python3", "-B", "/opt/hub/agent/check.py", "--send", "--quiet", "--check-updates",
    ]
    assert settings["StartCalendarInterval"] == {"Hour": 8, "Minute": 15}
    assert settings["StandardOutPath"] == "/dev/null"        # the report is never logged
    assert settings["StandardErrorPath"].endswith("Library/Logs/SecurityHub/checker.log")
    assert "RunAtLoad" not in settings and "KeepAlive" not in settings
    assert (tmp_path / "Library/Logs/SecurityHub").is_dir()
    assert [call[0] for call in launchctl.calls] == ["bootout", "bootstrap"]
    assert launchctl.calls[1][2] == str(path)
    assert schedule.is_scheduled(launchctl)
    assert not list(path.parent.glob(".com.securityhub.checker.*"))   # no temporary file left behind


def test_scheduling_again_replaces_the_old_one(tmp_path):
    launchctl = FakeLaunchctl()
    schedule.install("/a/check.py", "/usr/bin/python3", "08:00", home=tmp_path, run=launchctl)
    schedule.install("/a/check.py", "/usr/bin/python3", "18:45", home=tmp_path, run=launchctl)
    settings = plistlib.loads((tmp_path / "Library/LaunchAgents/com.securityhub.checker.plist").read_bytes())
    assert settings["StartCalendarInterval"] == {"Hour": 18, "Minute": 45}


def test_a_refused_schedule_is_reported(tmp_path):
    with pytest.raises(ClientError, match="didn't accept the schedule"):
        schedule.install("/a/check.py", "/usr/bin/python3", home=tmp_path, run=FakeLaunchctl(bootstrap_rc=5))


def test_uninstall(tmp_path):
    launchctl = FakeLaunchctl()
    assert schedule.uninstall(home=tmp_path, run=launchctl) is False
    schedule.install("/a/check.py", "/usr/bin/python3", home=tmp_path, run=launchctl)
    assert schedule.uninstall(home=tmp_path, run=launchctl) is True
    assert not (tmp_path / "Library/LaunchAgents/com.securityhub.checker.plist").exists()
    assert not schedule.is_scheduled(launchctl)


def test_the_system_python_is_preferred(monkeypatch):
    monkeypatch.setattr(schedule.os.path, "exists", lambda path: path == "/usr/bin/python3")
    assert schedule.python_for_schedule("/Users/x/project/.venv/bin/python3") == "/usr/bin/python3"
    monkeypatch.setattr(schedule.os.path, "exists", lambda path: False)
    assert schedule.python_for_schedule("/opt/homebrew/bin/python3") == "/opt/homebrew/bin/python3"
