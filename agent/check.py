"""Check this Mac's security settings, read-only, and print a report.

    python3 agent/check.py                  # JSON report
    python3 agent/check.py --pretty         # readable summary
    python3 agent/check.py --check-updates  # also ask Apple for waiting updates (slow, needs internet)

Nothing is written to disk and nothing is sent anywhere.
"""

import sys

# Python normally caches compiled code in __pycache__ folders next to the
# source. The checker promises not to write anything, so turn that off before
# importing it.
sys.dont_write_bytecode = True

import argparse  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from checker import CHECKER_VERSION  # noqa: E402
from checker.macos import UPDATES_TIMEOUT  # noqa: E402
from checker.report import build_report, format_pretty  # noqa: E402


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
    parser.add_argument("--version", action="version", version=f"%(prog)s {CHECKER_VERSION}")
    args = parser.parse_args(argv)

    if sys.platform != "darwin":
        print("This checker only supports macOS for now.", file=sys.stderr)
        return 2

    report = build_report(check_updates=args.check_updates, updates_timeout=args.updates_timeout)
    print(format_pretty(report) if args.pretty else json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
