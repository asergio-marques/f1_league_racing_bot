"""The folder of one run, holding everything the run makes and the copy of the bot it tests.

**The bot is copied, not run from the checkout.** It takes its folder from where its code lies: its databases,
the portraits it saves and the artwork it draws are all found from there. So a run on a copy can neither touch
the checkout's databases nor be changed by an edit made to the checkout while it runs, and runs side by side
share nothing.
"""
from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

#: The checkout this tool lies in, which is the one it tests.
ROOT = Path(__file__).resolve().parents[2]

#: Beside the logs of the runs on real Discord, and outside the checkout, so that removing a worktree does
#: not take its runs with it.
RUNS = Path.home() / "e2e-tests" / "runs"

COPIED = ("src", "resources")
_LEFT_OUT = shutil.ignore_patterns("__pycache__", "*.egg-info")


@dataclass(frozen=True)
class RunFolder:
    path: Path

    @property
    def bot(self) -> Path:
        """The bot host folder of the specs: the bot runs here, and its databases lie here."""
        return self.path / "bot"

    @property
    def temporary(self) -> Path:
        """Where the bot draws its pictures, in place of the host's own temporary folder."""
        return self.path / "tmp"

    @property
    def host_log(self) -> Path:
        """What the bot prints, every start of it in turn."""
        return self.path / "host.log"

    @property
    def record(self) -> Path:
        """What the fake Discord recorded."""
        return self.path / "record.jsonl"


def make_run_folder(name: str, *, runs: Path = RUNS, root: Path = ROOT) -> RunFolder:
    """Make the folder of a new run of *name* under *runs*, holding a copy of the bot in the checkout *root*."""
    folder = RunFolder(_new_folder(runs.resolve(), f"{name}-{datetime.now().astimezone():%Y-%m-%d-%H%M}"))
    folder.temporary.mkdir()
    folder.bot.mkdir()
    for part in COPIED:
        shutil.copytree(root / part, folder.bot / part, ignore=_LEFT_OUT)
    # The copy is no git checkout, so its version is written as GitHub writes it into a download.
    described = _git(root, "describe", "--tags", "--match", "v[0-9]*")
    (folder.bot / "VERSION").write_text(f"{described}\n{_git(root, 'log', '-1', '--format=%cI')}\n", encoding="utf-8")
    return folder


def tested(root: Path = ROOT) -> dict[str, object]:
    """What a run made now tests: the commit, the changes to it, and the league's own artwork, which git
    ignores and the bot draws with."""
    changed = _git(root, "status", "--porcelain", "--", *COPIED).splitlines()
    ignored = _git(root, "status", "--porcelain", "--ignored", "--", "resources").splitlines()
    return {
        "commit": _git(root, "rev-parse", "HEAD"),
        "uncommitted": [line[3:] for line in changed],
        "artwork": [line[3:] for line in ignored if line.startswith("!!")],
    }


def _new_folder(runs: Path, name: str) -> Path:
    """Make a folder in *runs* called *name*, or, where a run has it already, *name* and a number."""
    runs.mkdir(parents=True, exist_ok=True)
    number = 1
    while True:
        path = runs / (name if number == 1 else f"{name}-{number}")
        try:
            path.mkdir()
        except FileExistsError:
            number += 1
        else:
            return path


def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=True).stdout.strip("\n")
