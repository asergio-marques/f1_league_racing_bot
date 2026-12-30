"""What a machine needs before a run, checked before anything is made (#1224).

The runs happen on other machines than the one the tool is built on, so each names everything it lacks at
once and stops, rather than failing somewhere in the middle of a spec. This file uses nothing but Python's
own library, or a missing package would stop it before it could say so.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import zoneinfo
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

#: What `00-base` is known to need, several times over: a run that fails keeps its copy of the bot.
FREE_BYTES = 1024 ** 3


def missing(runs: Path, root: Path = ROOT) -> list[str]:
    """Everything this machine lacks to test the checkout *root* and keep its runs in *runs*."""
    if sys.platform != "linux":
        return [f"Linux, or WSL: this machine is {sys.platform}, where the bot cannot be stopped as a run stops it"]
    found = _programs() + _time_zones() + _space(runs)
    packages = _packages(root / "requirements.txt")
    # Without its packages the bot cannot be asked what it finds.
    return found + packages if packages else found + _drawing(root)


def _programs() -> list[str]:
    return [] if shutil.which("git") else ["git: it says which files make up the bot, and which commit is tested"]


def _packages(requirements: Path) -> list[str]:
    found = []
    for name, wanted in re.findall(r"^([\w.-]+)==(\S+)", requirements.read_text(encoding="utf-8"), re.MULTILINE):
        try:
            installed = metadata.version(name)
        except metadata.PackageNotFoundError:
            found.append(f"The Python package {name} {wanted}: it is not installed for {sys.executable}")
        else:
            if installed != wanted:
                found.append(f"The Python package {name} {wanted}: {sys.executable} has {installed}")
    if found:
        found.append(f"To install them: {sys.executable} -m pip install -r {requirements}")
    return found


def _time_zones() -> list[str]:
    try:
        zoneinfo.ZoneInfo("Europe/London")
    except zoneinfo.ZoneInfoNotFoundError:
        return ["Time zone data (on Debian and Ubuntu: sudo apt install tzdata)"]
    return []


def _space(runs: Path) -> list[str]:
    there = runs.resolve()
    while not there.exists():
        there = there.parent
    if not os.access(there, os.W_OK):
        return [f"A folder that can be written to: {there} cannot"]
    free = shutil.disk_usage(there).free
    if free >= FREE_BYTES:
        return []
    return [f"Disk space: 1 GB is wanted under {there}, and {free // 1024 ** 2} MB is free"]


def _drawing(root: Path) -> list[str]:
    probe = subprocess.run(
        [sys.executable, "-P", str(Path(__file__).with_name("host_probe.py")),
         str(root / "resources" / "defaults" / "templates")],
        env={**os.environ, "PYTHONPATH": str(root / "src")}, capture_output=True, text=True,
    )
    if probe.returncode:
        return [f"The bot's own code does not load here:\n{probe.stderr.strip()}"]
    return probe.stdout.splitlines()
