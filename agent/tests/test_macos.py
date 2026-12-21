"""Parser tests with recorded command output. No real commands are run.

Samples marked "recorded" were captured on a Mac running macOS 27.2.1. The
others follow the documented formats of the same tools.
"""

import json
from datetime import datetime, timezone

import pytest

from checker import CHECKER_VERSION, macos, report
from checker.macos import CommandResult

TIMEOUT = CommandResult(error="fdesetup didn't answer within 15 seconds")
MISSING = CommandResult(error="/usr/bin/fdesetup isn't on this Mac")


def out(stdout="", stderr="", returncode=0):
    return CommandResult(stdout=stdout, stderr=stderr, returncode=returncode)


def status(result):
    return result["status"]


def assert_shape(result):
    assert set(result) == {"id", "title", "status", "evidence", "fix"}
    assert result["status"] in ("pass", "fail", "unknown")
    assert result["evidence"]
    if result["status"] == "pass":
        assert result["fix"] is None
    else:
        assert result["fix"]


# -----------------------------------------
# Disk encryption
# -----------------------------------------

@pytest.mark.parametrize("result, expected", [
    (out("FileVault is On.\n"), "pass"),                                        # recorded
    (out("FileVault is Off.\n"), "fail"),
    (out("FileVault is Off, but will be enabled after the next restart.\n"), "fail"),
    (out("Encryption in progress: Percent completed = 42\nFileVault is On.\n"), "unknown"),
    (out("Decryption in progress: Percent completed = 10\n"), "fail"),
    (out("Something new\n"), "unknown"),
    (out("", "Error: unable to get status", 1), "unknown"),
    (TIMEOUT, "unknown"),
    (MISSING, "unknown"),
])
def test_disk_encryption(result, expected):
    checked = macos.parse_disk_encryption(result)
    assert_shape(checked)
    assert status(checked) == expected


def test_deferred_filevault_says_to_restart():
    checked = macos.parse_disk_encryption(out("FileVault is Off, but will be enabled after the next restart.\n"))
    assert "restart" in checked["fix"].lower()


def test_unknown_explains_why():
    checked = macos.parse_disk_encryption(TIMEOUT)
    assert "didn't answer" in checked["evidence"]
    assert checked["fix"].startswith("Couldn't check automatically")


# -----------------------------------------
# Firewall
# -----------------------------------------

@pytest.mark.parametrize("stdout, expected", [
    ("Firewall is enabled. (State = 1)\n", "pass"),
    ("Firewall is blocking all non-essential incoming connections. (State = 2)\n", "pass"),
    ("Firewall is disabled. (State = 0)\n", "fail"),                            # recorded
    ("Firewall is confused. (State = 7)\n", "unknown"),
    ("Firewall is enabled.\n", "unknown"),                                      # no state: don't guess
    ("", "unknown"),
])
def test_firewall(stdout, expected):
    checked = macos.parse_firewall(out(stdout))
    assert_shape(checked)
    assert status(checked) == expected


def test_firewall_timeout():
    assert status(macos.parse_firewall(TIMEOUT)) == "unknown"


# -----------------------------------------
# Gatekeeper
# -----------------------------------------

@pytest.mark.parametrize("result, expected", [
    (out("assessments enabled\n"), "pass"),                                     # recorded
    (out("assessments disabled\n"), "fail"),
    (out("", "assessments enabled\n"), "pass"),                                 # some versions use stderr
    (out("assessments sort of enabled\n"), "unknown"),
    (out("", "spctl: unexpected error", 1), "unknown"),
    (TIMEOUT, "unknown"),
])
def test_gatekeeper(result, expected):
    checked = macos.parse_gatekeeper(result)
    assert_shape(checked)
    assert status(checked) == expected


# -----------------------------------------
# System Integrity Protection
# -----------------------------------------

CUSTOM_SIP = """System Integrity Protection status: unknown (Custom Configuration).

Configuration:
\tApple Internal: disabled
\tKext Signing: disabled
\tFilesystem Protections: enabled
"""


@pytest.mark.parametrize("result, expected", [
    (out("System Integrity Protection status: enabled.\n"), "pass"),           # recorded
    (out("System Integrity Protection status: disabled.\n"), "fail"),
    (out(CUSTOM_SIP), "fail"),
    (out("System Integrity Protection status: unknown.\n"), "unknown"),
    (out("csrutil: failed to read\n", returncode=1), "unknown"),
    (TIMEOUT, "unknown"),
])
def test_system_integrity_protection(result, expected):
    checked = macos.parse_system_integrity_protection(result)
    assert_shape(checked)
    assert status(checked) == expected


# -----------------------------------------
# macOS version
# -----------------------------------------

@pytest.mark.parametrize("stdout, expected", [
    ("27.2.1\n", "pass"),                                                       # recorded
    ("26.4\n", "pass"),
    ("15.7.3\n", "pass"),
    ("14.8\n", "fail"),
    ("10.15.7\n", "fail"),
    ("99.0\n", "unknown"),                                                      # newer than the list
    ("not a version\n", "unknown"),
    ("", "unknown"),
])
def test_os_supported(stdout, expected):
    checked = macos.parse_os_supported(out(stdout))
    assert_shape(checked)
    assert status(checked) == expected


def test_os_version_for_the_device():
    assert macos.parse_os_version(out("27.2.1\n")) == "27.2.1"
    assert macos.parse_os_version(out("oops")) is None
    assert macos.parse_os_version(TIMEOUT) is None


# -----------------------------------------
# Automatic updates
# -----------------------------------------

SCHEDULE_ON = out("Automatic checking for updates is turned on\n")              # recorded
SCHEDULE_OFF = out("Automatic checking for updates is turned off\n")
ALL_ON = {key: True for key, _ in macos.UPDATE_SWITCHES}


def test_bool_prefs():
    assert macos.parse_bool_pref(out("1\n")) is True                           # recorded
    assert macos.parse_bool_pref(out("0\n")) is False
    # recorded: a key that was never set
    missing = out("", "The domain/default pair of (/Library/Preferences/com.apple.SoftwareUpdate, "
                      "AutomaticCheckEnabled) does not exist", 1)
    assert macos.parse_bool_pref(missing) is None
    assert macos.parse_bool_pref(out("maybe\n")) is None
    assert macos.parse_bool_pref(TIMEOUT) is None


def test_automatic_updates_all_on():
    checked = macos.parse_automatic_updates(SCHEDULE_ON, ALL_ON)
    assert_shape(checked)
    assert status(checked) == "pass"
    assert "Check for updates: on" in checked["evidence"]


def test_automatic_updates_any_off_fails():
    assert status(macos.parse_automatic_updates(SCHEDULE_OFF, ALL_ON)) == "fail"
    prefs = dict(ALL_ON, AutomaticallyInstallMacOSUpdates=False)
    checked = macos.parse_automatic_updates(SCHEDULE_ON, prefs)
    assert status(checked) == "fail"
    assert "Install macOS updates: off" in checked["evidence"]


def test_automatic_updates_not_set_is_unknown_not_pass():
    prefs = dict(ALL_ON, AutomaticDownload=None)
    checked = macos.parse_automatic_updates(SCHEDULE_ON, prefs)
    assert status(checked) == "unknown"
    assert "Download new updates: not set" in checked["evidence"]
    assert status(macos.parse_automatic_updates(TIMEOUT, ALL_ON)) == "unknown"
    assert status(macos.parse_automatic_updates(out("Something else"), ALL_ON)) == "unknown"


def test_managed_settings_win_over_the_persons_own():
    def fake_run(args, timeout):
        if args[1] == "--schedule":
            return SCHEDULE_ON
        domain, key = args[2], args[3]
        if domain == macos.MANAGED_UPDATE_PREFS:
            return out("0\n") if key == "AutomaticDownload" else out("", "does not exist", 1)
        return out("1\n")

    checked = macos.check_automatic_updates(fake_run)
    assert status(checked) == "fail"
    assert "Download new updates: off" in checked["evidence"]


# -----------------------------------------
# Pending updates
# -----------------------------------------

UPDATES_FOUND = """Software Update Tool

Finding available software
Software Update found the following new or updated software:
* Label: macOS 27.3-26C62
\tTitle: macOS 27.3, Version: 27.3, Size: 6294149KiB, Recommended: YES, Action: restart,
"""  # recorded


@pytest.mark.parametrize("result, expected", [
    (out(UPDATES_FOUND), "fail"),
    (out("Software Update Tool\n\nFinding available software\n", "No new software available.\n"), "pass"),
    (out("", "Can't connect to the Apple Software Update server.\n", 1), "unknown"),
    (CommandResult(error="softwareupdate didn't answer within 180 seconds"), "unknown"),
])
def test_pending_updates(result, expected):
    checked = macos.parse_pending_updates(result)
    assert_shape(checked)
    assert status(checked) == expected


def test_pending_updates_lists_titles():
    assert macos.parse_pending_updates(out(UPDATES_FOUND))["evidence"] == "1 waiting: macOS 27.3"


def test_pending_updates_skipped_by_default():
    checked = report.build_report(run=lambda args, timeout: out(""))["checks"]
    pending = next(check for check in checked if check["id"] == "pending_updates")
    assert pending["status"] == "unknown"
    assert "--check-updates" in pending["evidence"]


# -----------------------------------------
# Time Machine
# -----------------------------------------

NOW = datetime(2026, 12, 19, 12, 0, 0)
CONFIGURED = out("""====================================================
Name          : Backups
Kind          : Local
Mount Point   : /Volumes/Backups
ID            : 6F1B2C3D-0000-0000-0000-000000000000
""")


@pytest.mark.parametrize("destinations, latest, expected", [
    (out("tmutil: No destinations configured.\n"), None, "fail"),             # recorded
    (CONFIGURED, out("/Volumes/Backups/Backups.backupdb/Mac/2026-12-18-093015\n"), "pass"),
    (CONFIGURED, out("/Volumes/.timemachine/ABC/2026-12-18-093015.backup/2026-12-18-093015.backup\n"), "pass"),
    (CONFIGURED, out("/Volumes/Backups/2026-11-01-093015.backup\n"), "fail"),  # 48 days old
    # recorded (as printed with no disk connected): exit code 0, error on stderr
    (CONFIGURED, out("", 'Failed to mount backup destination, error: Error Domain=com.apple.backupd.ErrorDomain '
                         'Code=17 "Failed to mount destination."'), "unknown"),
    (CONFIGURED, out("", "tmutil: latestbackup requires Full Disk Access privileges.\n", 1), "unknown"),
    (out("", "Operation not permitted\n", 1), None, "unknown"),
    (CONFIGURED, CommandResult(error="tmutil didn't answer within 30 seconds"), "unknown"),
    (out("something else\n"), None, "unknown"),
    (TIMEOUT, None, "unknown"),
])
def test_time_machine(destinations, latest, expected):
    checked = macos.parse_time_machine(destinations, latest, NOW)
    assert_shape(checked)
    assert status(checked) == expected


def test_time_machine_never_reports_the_backup_path():
    checked = macos.parse_time_machine(
        CONFIGURED, out("/Volumes/Sam's Backups/Sam's MacBook/2026-12-18-093015\n"), NOW,
    )
    assert checked["evidence"] == "Last backup 2026-12-18 09:30 (1 days ago)"
    assert "Sam" not in json.dumps(checked)


def test_denied_access_says_why():
    checked = macos.parse_time_machine(out("", "Operation not permitted\n", 1), None, NOW)
    assert "Full Disk Access" in checked["evidence"]


# -----------------------------------------
# Screen lock
# -----------------------------------------

@pytest.mark.parametrize("result, expected", [
    (out("", "2026-12-19 04:13:28.851 sysadminctl[5188:71370] screenLock delay is 300 seconds\n"), "pass"),  # recorded
    (out("", "2026-12-19 04:13:28.851 sysadminctl[1:2] screenLock delay is 5 seconds\n"), "pass"),
    (out("", "2026-12-19 04:13:28.851 sysadminctl[1:2] screenLock delay is 3600 seconds\n"), "fail"),
    (out("", "2026-12-19 04:13:28.851 sysadminctl[1:2] screenLock delay is immediate\n"), "pass"),
    (out("", "2026-12-19 04:13:28.851 sysadminctl[1:2] screenLock is off\n"), "fail"),
    (out("", "2026-12-19 04:13:28.851 sysadminctl[1:2] Operation is not permitted\n", 1), "unknown"),
    (out(""), "unknown"),
    (TIMEOUT, "unknown"),
])
def test_screen_lock(result, expected):
    checked = macos.parse_screen_lock(result)
    assert_shape(checked)
    assert status(checked) == expected


# -----------------------------------------
# Device identity
# -----------------------------------------

HARDWARE = json.dumps({"SPHardwareDataType": [{
    "_name": "hardware_overview",
    "machine_name": "MacBook Neo",
    "machine_model": "Mac17,5",
    "chip_type": "Apple A18 Pro",
    "serial_number": "SERIAL-SHOULD-NOT-APPEAR",
    "platform_UUID": "UUID-SHOULD-NOT-APPEAR",
    "provisioning_UDID": "UDID-SHOULD-NOT-APPEAR",
}]})  # the keys recorded on this Mac; identifying values replaced


def test_device_model_only():
    assert macos.parse_device_model(out(HARDWARE)) == "MacBook Neo"
    assert macos.parse_device_model(out("not json")) == "unknown"
    assert macos.parse_device_model(out('{"SPHardwareDataType": []}')) == "unknown"
    assert macos.parse_device_model(TIMEOUT) == "unknown"


# -----------------------------------------
# The whole report
# -----------------------------------------

RECORDED = {
    "fdesetup": out("FileVault is On.\n"),
    "socketfilterfw": out("Firewall is disabled. (State = 0)\n"),
    "spctl": out("assessments enabled\n"),
    "csrutil": out("System Integrity Protection status: enabled.\n"),
    "sw_vers": out("27.2.1\n"),
    "sysadminctl": out("", "2026-12-19 04:13:28.851 sysadminctl[5188:71370] screenLock delay is 300 seconds\n"),
    "system_profiler": out(HARDWARE),
}


def recorded_run(args, timeout):
    name = args[0].rsplit("/", 1)[-1]
    if name == "softwareupdate":
        return SCHEDULE_ON
    if name == "defaults":
        return out("1\n")
    if name == "tmutil":
        return out("tmutil: No destinations configured.\n")
    return RECORDED[name]


def test_report_shape_and_summary():
    built = report.build_report(run=recorded_run, now=datetime(2026, 12, 19, 9, 0, tzinfo=timezone.utc))
    assert built["checker_version"] == CHECKER_VERSION
    assert built["collected_at"] == "2026-12-19T09:00:00Z"
    assert built["platform"] == "macos"
    assert built["device"] == {"model": "MacBook Neo", "os_name": "macOS", "os_version": "27.2.1"}
    assert [check["id"] for check in built["checks"]] == [
        "disk_encryption", "firewall", "gatekeeper", "system_integrity_protection", "os_supported",
        "automatic_updates", "pending_updates", "time_machine", "screen_lock",
    ]
    assert built["summary"] == {"pass": 6, "fail": 2, "unknown": 1}
    text = json.dumps(built)
    assert "SHOULD-NOT-APPEAR" not in text


def test_one_broken_check_does_not_stop_the_others(monkeypatch):
    def broken(run):
        raise RuntimeError("boom")

    monkeypatch.setattr(macos, "check_firewall", broken)
    built = report.build_report(run=recorded_run)
    firewall = next(check for check in built["checks"] if check["id"] == "firewall")
    assert firewall["status"] == "unknown"
    assert "RuntimeError: boom" in firewall["evidence"]
    assert len(built["checks"]) == 9


def test_every_command_failing_gives_unknown_never_pass():
    built = report.build_report(run=lambda args, timeout: CommandResult(error="not allowed"))
    assert built["summary"]["pass"] == 0
    assert built["device"]["model"] == "unknown"


def test_pretty_output_lists_fixes():
    text = report.format_pretty(report.build_report(run=recorded_run))
    assert "❌ Firewall" in text
    assert "How to fix:" in text
    assert "System Settings → Network → Firewall" in text
    assert "✅ Disk encryption (FileVault)" in text


def test_real_runner_never_raises(tmp_path):
    assert macos.run_command([str(tmp_path / "missing-command")]).error
