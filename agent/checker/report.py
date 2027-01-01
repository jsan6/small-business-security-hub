"""Builds the checker's JSON report, and a readable summary for the terminal."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Callable, List, Optional

from . import CHECKER_VERSION, apps, macos

STATUS_ICONS = {"pass": "✅", "fail": "❌", "unknown": "❔"}


def _safely(check_id: str, title: str, check: Callable[[], dict]) -> dict:
    """Run one check; a bug in it becomes an "unknown" result, not a crash."""
    try:
        return check()
    except Exception as error:  # noqa: BLE001 - deliberately broad: one check must not stop the rest
        return {
            "id": check_id,
            "title": title,
            "status": "unknown",
            "evidence": f"The checker hit an error: {type(error).__name__}: {error}"[: macos.MAX_EVIDENCE],
            "fix": "This is a bug in the checker, not a problem with your Mac.",
        }


def build_report(
    run: macos.Runner = macos.run_command,
    check_updates: bool = False,
    updates_timeout: float = macos.UPDATES_TIMEOUT,
    now: Optional[datetime] = None,
) -> dict:
    collected_at = now or datetime.now(timezone.utc)

    if check_updates:
        def pending():
            return macos.check_pending_updates(run, updates_timeout)
    else:
        pending = macos.skipped_pending_updates

    checks: List[dict] = [
        _safely("disk_encryption", macos.FILEVAULT.title, lambda: macos.check_disk_encryption(run)),
        _safely("firewall", macos.FIREWALL.title, lambda: macos.check_firewall(run)),
        _safely("gatekeeper", macos.GATEKEEPER.title, lambda: macos.check_gatekeeper(run)),
        _safely("system_integrity_protection", macos.SIP.title, lambda: macos.check_system_integrity_protection(run)),
        _safely("os_supported", macos.OS_SUPPORTED.title, lambda: macos.check_os_supported(run)),
        _safely("automatic_updates", macos.AUTO_UPDATES.title, lambda: macos.check_automatic_updates(run)),
        _safely("pending_updates", macos.PENDING_UPDATES.title, pending),
        # Time Machine names backups in local time, so compare with local time.
        _safely("time_machine", macos.TIME_MACHINE.title,
                lambda: macos.check_time_machine(run, collected_at.astimezone().replace(tzinfo=None))),
        _safely("screen_lock", macos.SCREEN_LOCK.title, lambda: macos.check_screen_lock(run)),
        _safely("automatic_login", macos.AUTO_LOGIN.title, lambda: macos.check_automatic_login(run)),
        _safely("guest_account", macos.GUEST.title, lambda: macos.check_guest_account(run)),
        _safely("sharing_services", macos.SHARING.title, lambda: macos.check_sharing_services(run)),
        _safely("find_my_mac", macos.FIND_MY.title, lambda: macos.check_find_my_mac(run)),
        _safely("xprotect", macos.XPROTECT_CHECK.title, lambda: macos.check_xprotect(run, collected_at)),
    ]

    def identity(read: Callable[[], str]) -> str:
        try:
            return read()
        except Exception:  # noqa: BLE001
            return "unknown"

    summary = {status: sum(1 for check in checks if check["status"] == status) for status in ("pass", "fail", "unknown")}

    built = {
        "checker_version": CHECKER_VERSION,
        "collected_at": collected_at.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "platform": "macos",
        "device": {
            "model": identity(lambda: macos.device_model(run)),
            "os_name": "macOS",
            "os_version": identity(lambda: macos.os_version(run)),
        },
        "summary": summary,
        "checks": checks,
    }
    try:
        built["apps"] = apps.installed()
    except Exception:  # noqa: BLE001 - left out means "not looked", never "none"
        pass
    return built


def format_pretty(report: dict) -> str:
    device = report["device"]
    summary = report["summary"]
    lines = [
        f"Security Hub device check {report['checker_version']}",
        f"{device['model']} · {device['os_name']} {device['os_version']} · {report['collected_at']}",
        "",
    ]
    for check in report["checks"]:
        lines.append(f"{STATUS_ICONS.get(check['status'], '?')} {check['title']}")
        lines.append(f"     {check['evidence']}")
    lines += [
        "",
        f"{summary['pass']} passed · {summary['fail']} need fixing · {summary['unknown']} couldn't be checked",
    ]

    to_fix = [check for check in report["checks"] if check["status"] == "fail"]
    if to_fix:
        lines += ["", "How to fix:"]
        for check in to_fix:
            lines += [f"❌ {check['title']}", f"     {check['fix']}"]

    unsure = [check for check in report["checks"] if check["status"] == "unknown"]
    if unsure:
        lines += ["", "Couldn't check:"]
        for check in unsure:
            lines += [f"❔ {check['title']}", f"     {check['fix']}"]

    if report.get("apps"):
        names = {key: name.split("/")[-1][: -len(".app")] for key, name in apps.APPS}
        lines += ["", "Apps whose version is sent too, to compare with a public list of known weaknesses:"]
        lines += [f"     {names[app['key']]} {app['version']}" for app in report["apps"]]

    return "\n".join(lines)
