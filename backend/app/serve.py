"""Run Security Hub as one app on one port.

    python -m app.serve                 # http://localhost:8000, opens your browser
    python -m app.serve --port 8080
    python -m app.serve --host 0.0.0.0 --certfile cert.pem --keyfile key.pem

The first start creates the database. After that it never changes its
structure: it refuses to start on one that's older or newer than this code,
and says what to do (`manage apply-migrations`, or docs/deploy.md for
PostgreSQL). It also refuses if its data isn't encrypted, or the key isn't here. While it runs it backs up a SQLite database every day. The
frontend must already be built (frontend/dist); start.py in the project folder
does that for you.
"""

import argparse
import ipaddress
import os
import socket
import sys
import threading
import time
import webbrowser
from contextlib import nullcontext
from pathlib import Path

from .database import BACKEND_DIR

DEFAULT_FRONTEND_DIR = BACKEND_DIR.parent / "frontend" / "dist"


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m app.serve",
        description="Run Security Hub (web interface and API) on one port.",
    )
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Address to listen on. The default only accepts connections from this computer; "
        "use 0.0.0.0 to let other devices on your network connect.",
    )
    parser.add_argument("--port", type=int, default=8000, help="Port to listen on (default 8000)")
    parser.add_argument("--no-browser", action="store_true", help="Don't open a browser window")
    parser.add_argument("--certfile", help="TLS certificate (PEM) to serve over HTTPS")
    parser.add_argument("--keyfile", help="TLS private key (PEM) for --certfile")
    parser.add_argument(
        "--forwarded-allow-ips",
        metavar="IPS",
        help="Only behind a reverse proxy: comma-separated proxy addresses whose "
        "X-Forwarded-For header is trusted",
    )
    parser.add_argument("--no-auto-backup", action="store_true", help="Turn off daily backups")
    parser.add_argument("--api-docs", action="store_true", help="Serve the API docs at /api/docs")
    parser.add_argument("--verbose", action="store_true", help="Log every request")

    args = parser.parse_args(argv)
    if bool(args.certfile) != bool(args.keyfile):
        parser.error("--certfile and --keyfile must be used together")
    return args


def _is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _port_free(host: str, port: int) -> bool:
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    with socket.socket(family, socket.SOCK_STREAM) as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind((host, port))
        except OSError:
            return False
    return True


def _open_browser_when_ready(url: str, host: str, port: int) -> None:
    def wait_then_open():
        target = "127.0.0.1" if host in ("0.0.0.0", "::", "localhost") else host
        for _ in range(100):
            try:
                with socket.create_connection((target, port), timeout=0.5):
                    break
            except OSError:
                time.sleep(0.1)
        webbrowser.open(url)

    threading.Thread(target=wait_then_open, daemon=True).start()


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)

    # Settings read at import time must be in place before the app is imported.
    if args.certfile:
        os.environ["COOKIE_SECURE"] = "true"

    from . import backup, db_lock

    frontend_dir = Path(os.getenv("FRONTEND_DIST", DEFAULT_FRONTEND_DIR)).resolve()
    if not (frontend_dir / "index.html").is_file():
        print(
            f"The web interface hasn't been built yet ({frontend_dir} is missing).\n"
            "Run `python start.py` from the project folder, which builds it for you,\n"
            "or build it yourself in frontend/ with `npm install` and `npm run build`.",
            file=sys.stderr,
        )
        return 1

    if not _port_free(args.host, args.port):
        print(
            f"Port {args.port} is already in use. Is Security Hub already running?\n"
            f"To use another port: --port {args.port + 1}",
            file=sys.stderr,
        )
        return 1

    # Held until the server stops; see db_lock.py.
    lock = db_lock.hold(backup.database_path()) if backup.supported() else nullcontext()
    try:
        with lock:
            return _run(args, frontend_dir)
    except db_lock.DatabaseInUse as error:
        print(f"Can't start: {error}", file=sys.stderr)
        return 1


def _run(args: argparse.Namespace, frontend_dir: Path) -> int:
    from sqlalchemy import func, select

    import uvicorn

    from . import backup, data_key, models, sealing, security, signup_links
    from .database import SessionLocal
    from .tenancy import unscoped
    from .web import create_app

    try:
        notes = backup.prepare_database()
    except backup.BackupError as error:
        print(f"Can't start: {error}", file=sys.stderr)
        return 1

    if backup.supported() and data_key.make_private(backup.database_path()):
        notes.append("The database could be read by other accounts on this computer. Now only yours can.")
    with SessionLocal() as db:
        if problem := sealing.why_not_ready(db):
            print(f"Can't start: {problem}", file=sys.stderr)
            return 1
        notes += sealing.start_notes(db)
    notes += [note for note in data_key.prepare() if note not in notes]  # a new database has said some already

    with SessionLocal() as db, unscoped(db):
        user_count = db.scalar(select(func.count()).select_from(models.User)) or 0

    scheme = "https" if args.certfile else "http"
    shown_host = "localhost" if args.host in ("127.0.0.1", "0.0.0.0", "::") else args.host
    url = f"{scheme}://{shown_host}:{args.port}"

    print()
    print("  Security Hub is running")
    print(f"  Open {url}")
    if user_count == 0:
        print("  First time? Open the link to create your account.")
    for note in notes:
        print(f"  {note}")
    if warning := signup_links.startup_warning():
        print(f"  WARNING: {warning}")
    if backup.supported():
        print(f"  Data:    {backup.database_path()}")
        if args.no_auto_backup:
            print("  Backups: automatic backups are off")
        else:
            print(f"  Backups: daily, in {backup.backup_dir()}")
    if not _is_loopback(args.host):
        print(f"  Other devices on your network can connect to this computer on port {args.port}.")
        if not args.certfile:
            print("  WARNING: without --certfile and --keyfile, passwords and data cross the network unencrypted.")
    if args.forwarded_allow_ips and not security.COOKIE_SECURE:
        print("  WARNING: behind an HTTPS proxy, also set COOKIE_SECURE=true, or browsers may send the sign-in cookie unencrypted.")
    print("  Press Ctrl+C to stop.")
    print()
    sys.stdout.flush()  # show the banner now, even when output is piped to a file

    if not args.no_browser:
        _open_browser_when_ready(url, args.host, args.port)

    app = create_app(frontend_dir, auto_backup=not args.no_auto_backup, api_docs=args.api_docs)

    uvicorn.run(
        app,
        host=args.host,
        port=args.port,
        # Without a reverse proxy, ignore X-Forwarded-For so nobody can fake
        # their address in the audit log or around the sign-in limits.
        proxy_headers=bool(args.forwarded_allow_ips),
        forwarded_allow_ips=args.forwarded_allow_ips,
        ssl_certfile=args.certfile,
        ssl_keyfile=args.keyfile,
        log_level="info" if args.verbose else "warning",
        access_log=args.verbose,
        server_header=False,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
