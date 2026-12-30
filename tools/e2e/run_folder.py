"""The folder of one run, holding everything the run makes and the copy of the bot it tests.

**The bot is copied, not run from the checkout.** It takes its folder from where its code lies: its databases,
the portraits it saves and the artwork it draws are all found from there. So a run on a copy can neither touch
the checkout's databases nor be changed by an edit made to the checkout while it runs, and runs side by side
share nothing.

**Only what git knows is copied,** the changes not yet committed included. A league's own artwork in
`resources/league/`, which git ignores, is left behind: it differs from one machine to another, and with it
what the bot draws and the image notices it gives. Every run draws the packaged artwork instead.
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
    for name in _git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", *COPIED).split("\0"):
        # One that is still in the index and gone from the checkout has been deleted, and not yet committed.
        if name and (root / name).is_file():
            copy = folder.bot / name
            copy.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(root / name, copy)
    # The copy is no git checkout, so its version is written as GitHub writes it into a download. A checkout
    # without its tags has the commit alone.
    described = _git(root, "describe", "--tags", "--always", "--match", "v[0-9]*")
    (folder.bot / "VERSION").write_text(f"{described}\n{_git(root, 'log', '-1', '--format=%cI')}\n", encoding="utf-8")
    return folder


def tested(root: Path = ROOT) -> dict[str, object]:
    """What a run made now tests: the commit, and the changes to it."""
    changed = _git(root, "status", "--porcelain", "--", *COPIED).splitlines()
    return {"commit": _git(root, "rev-parse", "HEAD"), "uncommitted": [line[3:] for line in changed]}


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
