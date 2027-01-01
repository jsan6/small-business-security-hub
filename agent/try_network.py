"""Try the Network page with a test copy of Security Hub, without touching your installed checker.

    python3 agent/try_network.py --server http://localhost:8010 --code ABCD-2345            # scans your home network
    python3 agent/try_network.py --server http://localhost:8010 --code ABCD-2345 --made-up  # 23 made-up devices
    python3 agent/try_network.py ... --made-up 200                                           # or more

It does what `check.py --pair` and `--network-on` do, except:

- nothing is kept: the token stays in memory, and the home network in a
  temporary folder that's deleted when you press Ctrl+C;
- there's no Keychain item and no LaunchAgent, so the real checker, its
  pairing and its schedule aren't changed;
- it checks in every 5 seconds instead of every 2 minutes.

The code comes from Devices > Add a device on the test copy. For development
only: it isn't part of the checker that Security Hub hands out.
"""

import sys

sys.dont_write_bytecode = True

import argparse  # noqa: E402
import os  # noqa: E402
import tempfile  # noqa: E402
import time  # noqa: E402
from pathlib import Path  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from checker import client, network_doors, network_run, network_scan  # noqa: E402
from checker.network_home import Memory  # noqa: E402
from checker.report import build_report  # noqa: E402

CHECK_IN_SECONDS = 5

# (name, announcements, details). Invented, and not anybody's home.
_THINGS = [
    ("Den TV", ["_googlecast._tcp"], {"model": "Example 55 TV", "maker": "Example"}),
    ("Kitchen speaker", ["_sonos._tcp"], {}),
    ("Office printer", ["_ipp._tcp"], {"model": "Example Jet 200", "maker": "Example"}),
    ("Front door", ["_hap._tcp"], {"category": "18", "maker": "Sample Home"}),
    ("Garage camera", ["_axis-video._tcp"], {"maker": "Sample Home", "model": "X100"}),
    ("Back garden camera", [], {"maker": "Sample Home"}),
    ("Kim's iPhone", ["_apple-mobdev2._tcp"], {}),
    ("Sam's iPad", ["_companion-link._tcp"], {"model": "iPad13,4"}),
    ("Living room", ["_airplay._tcp"], {"model": "AppleTV11,1"}),
    ("Sam's MacBook Pro", ["_companion-link._tcp"], {"model": "MacBookPro18,1"}),
    ("Hall lamp", ["_wled._tcp"], {}),
    ("Heater plug", ["_shelly._tcp"], {}),
    ("Games console", [], {"software": "Example OS"}),
    (None, [], {}),
    (None, ["_hap._tcp"], {}),
]


def made_up_home(count):
    """A home that nobody has: addresses from the ranges set aside for examples, plus private ones."""
    def one(number, address, name, services, details, hardware=None, **more):
        return {
            "hardware": hardware or f"{'02' if number % 4 == 0 else '00'}:00:5e:00:{number // 256:02x}:{number % 256:02x}",
            "addresses": [address], "ipv6": number % 3 == 0, "router": False, "this_mac": False,
            "names": [name] if name else [], "services": services, "details": details, "behind": [], **more,
        }

    address = "192.168.7.{}".format
    devices = [
        one(1, address(1), "HomeWiFi", [], {"maker": "Example Networks", "kind": "InternetGatewayDevice"}, router=True),
        one(2, address(2), "This Mac", ["_companion-link._tcp"], {"model": "Mac14,2"}, this_mac=True),
    ]
    hidden = [("Porch speaker", ["_sonos._tcp"], {}), ("Attic camera", [], {}), (None, [], {})]
    devices.append(one(
        3, address(3), "HomeWiFi extender", [], {},
        addresses=[address(number) for number in (3, 4, 5)],
        behind=[{"address": address(4 + n), "names": [name] if name else [], "services": services, "details": details}
                for n, (name, services, details) in enumerate(hidden)],
    ))
    for number in range(count - len(devices) - len(hidden)):
        name, services, details = _THINGS[number % len(_THINGS)]
        round_ = number // len(_THINGS)
        devices.append(one(10 + number, address(10 + number), f"{name} {round_ + 1}" if name and round_ else name, services, details))
    return devices


def made_up_scan(count):
    def scan(memory, report, this_is_home=False, run=None):
        everything = made_up_home(count)
        quiet = [{**item, "names": [], "services": [], "details": {}, "behind": [
            {**hidden, "names": [], "services": [], "details": {}} for hidden in item["behind"]]} for item in everything]
        for share in (4, 2, 1):  # a few more each time, as a real scan finds them
            time.sleep(2)
            report("found", quiet[: max(3, len(quiet) // share)])
        time.sleep(3)
        report("done", everything)
    return scan


def made_up_doors(memory, hardware, last_address, run=None):
    """Something different for each device. Connects to nothing."""
    time.sleep(3)
    number = int(str(hardware)[-2:], 16)
    return {"open": [[80, 443], [23, 80], [], [445, 554], [5900]][number % 5], "answered": number % 5 != 2}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Try the Network page with a test copy of Security Hub.")
    parser.add_argument("--server", required=True)
    parser.add_argument("--code", required=True, help="from Devices > Add a device on the test copy")
    parser.add_argument("--made-up", nargs="?", type=int, const=23, metavar="HOW MANY",
                        help="send made-up devices (10 to 250) instead of scanning")
    args = parser.parse_args(argv)
    if args.made_up is not None and not 10 <= args.made_up <= 250:
        parser.error("--made-up takes 10 to 250")

    try:
        server = client.normalize_server(args.server)
        answer = client.post_json(client.api_url(server, "/devices/pair"), {"code": args.code, "report": build_report()})
    except client.ClientError as error:
        print(error, file=sys.stderr)
        return 1
    print(f'Paired as "{answer["name"]}", in memory only. Now open the Network page. Ctrl+C to stop.')
    scan = made_up_scan(args.made_up) if args.made_up else network_scan.scan
    doors = made_up_doors if args.made_up else network_doors.check
    said = None
    with tempfile.TemporaryDirectory(prefix="try-network-") as folder:
        memory = Memory(Path(folder) / "network.json")
        try:
            while True:
                try:
                    done = network_run.check_in((server, answer["token"]), memory, scan=scan, doors=doors)
                except client.ClientError as error:
                    done = str(error)
                if done != said:
                    print(f"{time.strftime('%H:%M:%S')}  {done}")
                    said = done
                if done == "stopped":
                    return 0
                time.sleep(CHECK_IN_SECONDS)
        except KeyboardInterrupt:
            print("\nStopped. Nothing was kept on this Mac.")
            return 0


if __name__ == "__main__":
    sys.exit(main())
