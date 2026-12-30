"""What a run tests: the commit, the release candidate it is where it is one, the machine, and the specs (#1224).

**A release candidate** is a commit tagged `0.5.1-RC1` (`CONTRIBUTING.md`, "Release candidates"). GitHub must have the
same tag on the same commit: a clone keeps a tag that was deleted there and made again elsewhere. Nothing in the
checkout may be changed.

**So is a commit after it that changed no more than the tests,** `ONLY_TESTS`: what fails for a fault of this tool is run
again with the tool put right, while `main` holds still, and the bot is still the tagged one. Once the release is
out, its candidates are over, and no commit counts as one.
"""
from __future__ import annotations

import os
import platform
import re
import subprocess
from importlib import metadata
from pathlib import Path
from typing import Any

from .run_folder import ROOT

_TAG = re.compile(r"(\d+\.\d+\.\d+)-RC(\d+)")
_SPEC = re.compile(r"\d\d-[a-z0-9-]+")

#: What a commit after the tag may have changed and still be the candidate: nothing of the bot is in it.
ONLY_TESTS = ("tools/e2e/", "tests/e2e/", ".claude/")

SECONDS_TO_ASK = 60


def about(scripts: set[str], asked: list[str], critical_fix: str | None, root: Path = ROOT) -> dict[str, Any]:
    """What a run of the specs *asked* for, or of all, tests in the checkout *root*. *scripts* names those that can be
    run. A *critical_fix* released on its own needs the spec of what it fixes, and `00-base`.

    Raises `ValueError` where a spec is asked for that there is none of.
    """
    specs = sorted(path.stem for path in (root / "tests" / "e2e").glob("*.md") if _SPEC.fullmatch(path.stem))
    asked = [critical_fix] if critical_fix else asked or specs
    if unknown := sorted({*asked} - {*specs}):
        raise ValueError(f"There is no spec {' or '.join(unknown)} in tests/e2e/: there are {', '.join(specs)}")
    # Every other spec starts from the base, and a report's runs start with none.
    wanted = {"00-base", *asked}
    return {
        "commit": _git(root, "rev-parse", "HEAD"),
        "described": _git(root, "describe", "--tags", "--always", "--match", "v[0-9]*"),
        "candidate": _candidate(root), "critical_fix": critical_fix,
        "specs": [{"name": name, "asked": name in wanted, "script": name in scripts} for name in specs],
        "machine": _machine(),
    }


def _candidate(root: Path) -> dict[str, Any] | None:
    """The candidate that the checkout *root* is, or None. One that cannot be relied on has its `doubt`."""
    here = [tag for tag in _git(root, "tag", "--points-at", "HEAD").splitlines() if _TAG.fullmatch(tag)]
    if not here:
        # The nearest before it.
        before = _git(root, "tag", "--merged", "HEAD", "--sort=-creatordate").splitlines()
        near = next((tag for tag in before if _TAG.fullmatch(tag)), None)
        if near is None:
            return None
        changed = _git(root, "diff", "--name-only", "--no-renames", near, "HEAD").splitlines()
        if not all(path.startswith(ONLY_TESTS) for path in changed):
            return None
        here = [tag for tag in _git(root, "tag", "--points-at", f"{near}^{{commit}}").splitlines() if _TAG.fullmatch(tag)]
    # A commit can be tagged again as the next candidate, and is then that one.
    tag = max(here, key=_order)
    release, stage = _TAG.fullmatch(tag).groups()  # type: ignore[union-attr]
    if _git(root, "tag", "--list", f"v{release}"):
        return None
    commit = _git(root, "rev-parse", f"{tag}^{{commit}}")
    return {
        "tag": tag, "commit": commit, "release": release, "stage": int(stage),
        "doubt": _doubt(root, tag, commit),
    }


def _order(tag: str) -> tuple[int, ...]:
    return tuple(int(part) for part in re.findall(r"\d+", tag))


def _doubt(root: Path, tag: str, commit: str) -> str | None:
    """Why the checkout may not be the candidate *tag* on *commit*, or None where it is."""
    if changed := _git(root, "status", "--porcelain").splitlines():
        return f"The checkout has changes that are not committed: {', '.join(line[3:] for line in changed[:5])}"
    try:
        asked = subprocess.run(
            ["git", "ls-remote", "origin", f"refs/tags/{tag}", f"refs/tags/{tag}^{{}}"], cwd=root, capture_output=True,
            text=True, check=True, timeout=SECONDS_TO_ASK, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
        ).stdout
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
        return f"GitHub could not be asked whether it has the tag {tag} on this commit"
    there = dict(reversed(line.split("\t")) for line in asked.splitlines())
    # An annotated tag is an object of its own, and the line ending in ^{} gives the commit it is on.
    if not there:
        return f"GitHub has no tag {tag}"
    if there.get(f"refs/tags/{tag}^{{}}", there.get(f"refs/tags/{tag}")) != commit:
        return f"GitHub has the tag {tag} on another commit"
    return None


def _machine() -> dict[str, str]:
    """What the machine is, without anything that names it or whoever uses it."""
    try:
        system = platform.freedesktop_os_release()["PRETTY_NAME"]
    except (OSError, KeyError):
        system = platform.system()
    if "microsoft" in platform.release().lower():
        system += " on WSL"
    memory = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1024 ** 3
    return {
        "system": system, "processor": f"{platform.machine()}, {os.cpu_count()} cores", "memory": f"{memory:.0f} GB",
        "python": platform.python_version(), "discord.py": metadata.version("discord.py"), "inkscape": _inkscape(),
    }


def _inkscape() -> str:
    """The version of the Inkscape on the path. The bot may find another."""
    try:
        said = subprocess.run(["inkscape", "--version"], capture_output=True, text=True, timeout=SECONDS_TO_ASK).stdout
    except (OSError, subprocess.TimeoutExpired):
        return "not on the path"
    found = re.search(r"Inkscape (\S+)", said)
    return found[1] if found else "unknown"


def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=True).stdout.strip("\n")
