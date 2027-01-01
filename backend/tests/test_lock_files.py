"""The lock files name one exact version of everything the ranges in requirements*.txt ask for.

If this fails after changing a requirements*.txt file, make the lock files again: docs/GUIDE.md, "Changing a package".
"""

import re

import pytest
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

from tests.conftest import BACKEND_DIR

NAMES = ["requirements", "requirements-dev", "requirements-postgres"]


def wanted(name):
    """What a requirements file asks for, with what it includes from another."""
    found = []
    for line in (BACKEND_DIR / f"{name}.txt").read_text().splitlines():
        if line.startswith("-r "):
            found += wanted(line.removeprefix("-r ").strip().removesuffix(".txt"))
        elif line.strip() and not line.startswith("#"):
            found.append(Requirement(line))
    return found


def locked(name):
    """Package -> (version, how many fingerprints)."""
    text = (BACKEND_DIR / f"{name}.lock").read_text().replace("\\\n", " ")
    lines = [line for line in text.splitlines() if line and not line.lstrip().startswith("#")]
    found = {}
    for line in lines:
        exact = re.match(r"([A-Za-z0-9._-]+)==(\S+)", line)
        assert exact, f"{name}.lock: not one exact version: {line[:80]}"
        found[canonicalize_name(exact[1])] = (exact[2], line.count("--hash=sha256:"))
    return found


@pytest.mark.parametrize("name", NAMES)
def test_every_range_has_one_exact_version_inside_it(name):
    versions = locked(name)
    assert wanted(name)
    for asked in wanted(name):
        package = canonicalize_name(asked.name)
        assert package in versions, f"{asked.name} is in {name}.txt but not in {name}.lock"
        assert asked.specifier.contains(versions[package][0]), f"{name}.lock has {asked.name} {versions[package][0]}, not {asked.specifier}"


@pytest.mark.parametrize("name", NAMES)
def test_every_package_has_a_fingerprint(name):
    assert all(count for _, count in locked(name).values())


def test_the_lock_files_agree():
    """The tests run on the versions the app runs on."""
    app, dev, postgres = map(locked, NAMES)
    assert app.items() <= dev.items()
    assert all(dev[package] == postgres[package] for package in dev.keys() & postgres.keys())


def test_ci_installs_the_exact_versions():
    text = (BACKEND_DIR.parent / ".github/workflows/ci.yml").read_text()
    installs = [line.strip() for line in text.splitlines() if "pip install" in line and "backend/" in line]
    assert len(installs) == 3
    for line in installs:
        assert "--require-hashes" in line and ".lock" in line and ".txt" not in line, line
