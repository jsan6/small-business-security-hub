"""Check this Mac's security settings, read-only, and print a report.

    python3 agent/check.py                  # JSON report
    python3 agent/check.py --pretty         # readable summary
    python3 agent/check.py --check-updates  # also ask Apple for waiting updates (slow, needs internet)

    python3 agent/check.py --pair CODE --server URL   # pair with Security Hub (see the Devices page)
    python3 agent/check.py --send                     # check, then send the report to Security Hub
    python3 agent/check.py --unpair                   # forget the pairing on this Mac (and any schedule)
    python3 agent/check.py --schedule [HH:MM]         # send a report every day (default 12:30)
    python3 agent/check.py --unschedule               # stop sending every day

    python3 agent/check.py --network-on     # let Security Hub's Network page ask this Mac to scan your home network
    python3 agent/check.py --network-off    # stop, and forget which network is home
    python3 agent/check.py --network-scan   # scan now and print what would be sent (only on a network you said is home)

Checking writes nothing to disk and sends nothing. Pairing saves one Keychain
item (the device's token); --pair and --send send exactly the JSON report this
prints without --pretty. --schedule writes a LaunchAgent and an errors-only
log (see checker/schedule.py). Scanning your home network is off until you turn
it on (see checker/network_run.py and network_find.py).
"""

import sys

# Python normally caches compiled code in __pycache__ folders next to the
# source. The checker promises not to write anything, so turn that off before
# importing it.
sys.dont_write_bytecode = True

import argparse  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import subprocess  # noqa: E402
from datetime import datetime, timezone  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from checker import CHECKER_VERSION, client, network_run, network_scan, schedule  # noqa: E402
from checker.macos import UPDATES_TIMEOUT  # noqa: E402
from checker.network_here import NotAllowed  # noqa: E402
from checker.network_home import Memory  # noqa: E402
from checker.report import build_report, format_pretty  # noqa: E402


def _run_again() -> str:
    """How to run this checker again, wherever it is (the project folder, or installed)."""
    return f'python3 "{os.path.abspath(__file__)}"'


def _stamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _network(args) -> int:
    if args.network_off:
        print("Scanning your home network is off." if network_run.turn_off() else "It wasn't on.")
        return 0

    if args.network_scan:
        def show(stage, devices):
            if stage == "done":
                print(json.dumps(devices, indent=2, ensure_ascii=False))
        try:
            network_scan.scan(Memory(), show)
        except NotAllowed as refused:
            print(f"Not scanned: {network_scan.EXPLAINED[refused.reason]}", file=sys.stderr)
            return 1
        return 0

    try:
        pairing = client.load_pairing()
        unpaired = pairing is None and client.is_unpaired()
    except subprocess.TimeoutExpired:  # the Keychain is busy, or waiting for someone to unlock it
        pairing, unpaired = None, False
    if args.network_on:
        if pairing is None and not unpaired:
            print("Not turned on: your Keychain couldn't be read just now. Unlock this Mac and try again.", file=sys.stderr)
            return 1
        if pairing is None:
            print("Not turned on: pair this Mac first. On the Devices page, click Add a device and run the command it "
                  "shows.", file=sys.stderr)
            return 1
        try:
            schedule.install_network(__file__, schedule.python_for_schedule(sys.executable))
        except client.ClientError as error:
            print(f"Not turned on: {error}", file=sys.stderr)
            return 1
        print("This Mac now asks Security Hub every 2 minutes whether you want a scan. Go back to the Network page.")
        print('During the first scan, macOS asks whether "Python" may find devices on your local network. Click Allow.')
        print(f"To stop: {_run_again()} --network-off")
        return 0

    # --network-check-in, every 2 minutes
    if pairing is None:
        if unpaired:
            network_run.turn_off()  # nothing to ask, so stop asking
        return 1  # otherwise the Keychain couldn't be read just now: the next try is in 2 minutes
    try:
        done = network_run.check_in(pairing, Memory(), stop=network_run.turn_off)
    except client.ClientError as error:
        if "(401)" in str(error):  # removed on the Devices page
            print(f"{_stamp()} Network scanning stopped: Security Hub doesn't recognize this Mac any more.", file=sys.stderr)
            network_run.turn_off()
        elif not args.quiet:  # quiet: the next one is in 2 minutes, and a line every time would fill the log
            print(f"Not sent: {error}", file=sys.stderr)
        return 1
    if not args.quiet:
        print(done)
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Check this Mac's security settings (read-only) and print a report."
    )
    parser.add_argument("--pretty", action="store_true", help="print a readable summary instead of JSON")
    parser.add_argument(
        "--check-updates",
        action="store_true",
        help="also check for updates waiting to install (asks Apple's servers; can take a minute)",
    )
    parser.add_argument(
        "--updates-timeout",
        type=float,
        default=UPDATES_TIMEOUT,
        metavar="SECONDS",
        help=f"how long to wait for the update check (default {UPDATES_TIMEOUT})",
    )
    sending = parser.add_argument_group("sending reports to Security Hub")
    actions = sending.add_mutually_exclusive_group()
    actions.add_argument("--pair", metavar="CODE", help="pair this Mac using a code from the Devices page (needs --server)")
    actions.add_argument("--send", action="store_true", help="send the report to the Security Hub this Mac is paired with")
    actions.add_argument("--unpair", action="store_true", help="delete this Mac's pairing (its Keychain item) and any schedule")
    actions.add_argument(
        "--schedule", nargs="?", const=schedule.DEFAULT_TIME, metavar="HH:MM",
        help=f"send a report every day at this time (default {schedule.DEFAULT_TIME}); needs pairing first",
    )
    actions.add_argument("--unschedule", action="store_true", help="stop sending a report every day")
    actions.add_argument("--network-on", action="store_true",
                         help="let Security Hub ask this Mac to scan your home network; needs pairing first")
    actions.add_argument("--network-off", action="store_true", help="stop scanning, and forget which network is home")
    actions.add_argument("--network-scan", action="store_true", help="scan your home network now and print what was found; sends nothing")
    actions.add_argument("--network-check-in", action="store_true", help=argparse.SUPPRESS)  # what the job runs
    sending.add_argument("--server", metavar="URL", help="Security Hub's address, as shown on the Devices page")
    sending.add_argument("--quiet", action="store_true", help="with --send: print nothing unless something goes wrong")
    parser.add_argument("--version", action="version", version=f"%(prog)s {CHECKER_VERSION}")
    args = parser.parse_args(argv)

    if args.server and not args.pair:
        parser.error("--server is only used with --pair")
    if args.pair and not args.server:
        parser.error("--pair needs --server, e.g. --server https://hub.example.com")
    if args.quiet and not (args.send or args.network_check_in):
        parser.error("--quiet is only used with --send")

    if sys.platform != "darwin":
        print("This checker only supports macOS for now.", file=sys.stderr)
        return 2

    if args.unpair:
        unscheduled = schedule.uninstall()
        network_was_on = network_run.turn_off()
        if client.forget_pairing():
            print("This Mac's pairing was deleted. To stop it showing in Security Hub, remove it on the Devices page.")
        else:
            print("This Mac wasn't paired.")
        if unscheduled:
            print("The daily schedule was removed too.")
        if network_was_on:
            print("Scanning your home network was turned off too.")
        return 0

    if args.network_on or args.network_off or args.network_scan or args.network_check_in:
        return _network(args)

    if args.unschedule:
        print("The daily schedule was removed." if schedule.uninstall() else "There was no daily schedule.")
        return 0

    if args.schedule:
        try:
            if client.load_pairing() is None:
                raise client.ClientError(
                    "Pair this Mac first: on the Devices page, click Add a device and run the command it shows."
                )
            done = schedule.install(__file__, schedule.python_for_schedule(sys.executable), args.schedule)
        except client.ClientError as error:
            print(f"Not scheduled: {error}", file=sys.stderr)
            return 1
        print(f"This Mac will send a report every day at {done['time']} (or when it next wakes, if it was asleep).")
        print(f"Schedule: {done['plist']}")
        print(f"Errors, if any, are written to: {done['log']}")
        print(f"To stop: {_run_again()} --unschedule")
        return 0

    if args.pair:
        try:  # check the address before spending time on the checks
            client.normalize_server(args.server)
        except client.ClientError as error:
            print(f"Not paired: {error}", file=sys.stderr)
            return 1

    report = build_report(check_updates=args.check_updates, updates_timeout=args.updates_timeout)
    if not args.quiet:
        print(format_pretty(report) if args.pretty else json.dumps(report, indent=2, ensure_ascii=False))

    try:
        if args.pair:
            paired = client.pair(args.server, args.pair, report)
            print(f'\nPaired as "{paired["name"]}" and sent this report to {paired["server"]}.', file=sys.stderr)
            print(f"To send a report every day: {_run_again()} --schedule", file=sys.stderr)
        elif args.send:
            server = client.send(report)
            if not args.quiet:
                print(f"\nSent this report to {server}.", file=sys.stderr)
    except client.ClientError as error:
        if args.quiet:  # one line in the schedule's log, with the time
            print(f"{_stamp()} Not sent: {error}", file=sys.stderr)
        else:
            print(f"\nNot sent: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
