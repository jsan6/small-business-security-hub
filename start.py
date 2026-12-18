#!/usr/bin/env python3
"""Install (the first time) and run Security Hub with one command.

    python3 start.py            # macOS and Linux
    py start.py                 # Windows

It sets up a private Python environment in backend/.venv, installs what the
app needs, builds the web interface if it is missing or out of date (this
needs Node.js), then starts Security Hub and opens it in your browser.
Running it again skips anything already done. Options after start.py are
passed to the app; see `python3 start.py --help`.
"""

import hashlib
import os
import shutil
import subprocess
import sys
import venv
from pathlib import Path
from typing import NoReturn

ROOT = Path(__file__).resolve().parent
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"
VENV = BACKEND / ".venv"
DIST = FRONTEND / "dist"

MIN_PYTHON = (3, 11)
MIN_NODE = (20, 19)

# Files whose changes mean the web interface must be rebuilt.
FRONTEND_INPUTS = ["src", "public", "index.html", "package.json", "package-lock.json", "vite.config.ts"]


def say(message: str) -> None:
    print(f"==> {message}", flush=True)


def fail(message: str) -> NoReturn:
    print(f"\n{message}", file=sys.stderr)
    sys.exit(1)


def run(command: list[str], cwd: Path) -> None:
    try:
        subprocess.run(command, cwd=cwd, check=True)
    except subprocess.CalledProcessError:
        fail(f"This step failed: {' '.join(command)}\nThe messages above say why.")


def venv_python() -> Path:
    if os.name == "nt":
        return VENV / "Scripts" / "python.exe"
    return VENV / "bin" / "python"


def ensure_python_environment() -> Path:
    python = venv_python()
    if not python.exists():
        say("Setting up Python environment (first run only)")
        venv.EnvBuilder(with_pip=True).create(VENV)

    requirements = BACKEND / "requirements.txt"
    wanted = hashlib.sha256(requirements.read_bytes()).hexdigest()
    stamp = VENV / ".requirements.sha256"
    if not stamp.exists() or stamp.read_text().strip() != wanted:
        say("Installing Python packages")
        run([str(python), "-m", "pip", "install", "--disable-pip-version-check", "-q", "-r", str(requirements)], BACKEND)
        stamp.write_text(wanted)

    return python


def newest_change(paths: list[Path]) -> float:
    newest = 0.0
    for path in paths:
        if path.is_file():
            newest = max(newest, path.stat().st_mtime)
        elif path.is_dir():
            for child in path.rglob("*"):
                if child.is_file():
                    newest = max(newest, child.stat().st_mtime)
    return newest


def node_version(node: str) -> tuple[int, ...]:
    output = subprocess.run([node, "--version"], capture_output=True, text=True).stdout.strip()
    try:
        return tuple(int(part) for part in output.lstrip("v").split(".")[:2])
    except ValueError:
        return (0,)


def ensure_frontend_built() -> None:
    index = DIST / "index.html"
    built_at = index.stat().st_mtime if index.exists() else 0.0
    if built_at and newest_change([FRONTEND / name for name in FRONTEND_INPUTS]) <= built_at:
        return

    npm = shutil.which("npm")
    node = shutil.which("node")
    if not npm or not node:
        if built_at:
            say("Node.js isn't installed, so using the web interface that's already built")
            return
        fail(
            "The web interface needs to be built once, which needs Node.js.\n"
            f"Install Node.js {MIN_NODE[0]}.{MIN_NODE[1]} or newer (the LTS version) from https://nodejs.org,\n"
            "then run this command again."
        )

    if node_version(node) < MIN_NODE:
        fail(f"Node.js {MIN_NODE[0]}.{MIN_NODE[1]} or newer is needed. Update it from https://nodejs.org")

    lock = FRONTEND / "package-lock.json"
    installed = FRONTEND / "node_modules" / ".package-lock.json"
    if not installed.exists() or lock.stat().st_mtime > installed.stat().st_mtime:
        say("Installing web interface packages (first run only)")
        run([npm, "ci", "--no-audit", "--no-fund"], FRONTEND)

    say("Building the web interface")
    run([npm, "run", "build"], FRONTEND)


def main() -> int:
    if sys.version_info < MIN_PYTHON:
        fail(
            f"Security Hub needs Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]} or newer; this is "
            f"{sys.version_info.major}.{sys.version_info.minor}. Get it from https://www.python.org/downloads/"
        )

    arguments = sys.argv[1:]
    if "-h" in arguments or "--help" in arguments:
        print(__doc__, flush=True)
        if venv_python().exists():
            return subprocess.call([str(venv_python()), "-m", "app.serve", "--help"], cwd=BACKEND)
        print("Run it once without --help to install, then --help lists the app's options.")
        return 0

    python = ensure_python_environment()
    ensure_frontend_built()

    say("Starting Security Hub")
    process = subprocess.Popen([str(python), "-m", "app.serve", *arguments], cwd=BACKEND)
    while True:
        try:
            return process.wait()
        except KeyboardInterrupt:
            # Ctrl+C reaches the app too; wait for it to shut down cleanly.
            continue


if __name__ == "__main__":
    sys.exit(main())
