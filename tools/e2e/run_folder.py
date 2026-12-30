"""The folder of one run, holding everything the run makes and the copy of the bot it tests.

**The bot is copied, not run from the checkout.** It takes its folder from where its code lies: its databases,
the portraits it saves and the artwork it draws are all found from there. So a run on a copy can neither touch
the checkout's databases nor be changed by an edit made to the checkout while it runs, and runs side by side
share nothing.

**Only what git knows is copied,** the changes not yet committed included. A league's own artwork in
`resources/league/`, which git ignores, is left behind: it differs from one machine to another, and with it
what the bot draws and the image notices it gives. Every run draws the packaged artwork instead.

**Runs do not pile up.** One that passed gives up its copy of the bot, which its record names by commit, and
one that failed keeps it. As a run starts, the older runs of its spec go, but for the newest `KEPT`, the
newest that passed and any still going. Only a folder that is seen to be a run is ever deleted.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import re
import shutil
import subprocess
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import IO

#: The checkout this tool lies in, which is the one it tests.
ROOT = Path(__file__).resolve().parents[2]

COPIED = ("src", "resources")

#: How many runs of a spec are kept, the one starting left out.
KEPT = 5


#: The scripts of the specs after `00-base`, what only they use, and what judges a run once it is over: the base they
#: start from owes nothing to them. Any other file of this tool may have had a hand in it.
LATER = re.compile(
    r"(specs/(spec_(?!00_base).*|season|season_results|changing|playing|story|full_season_tables)|candidate|report|to_judge)\.py"
)

RECORD = "record.jsonl"
_GOING = "going"


@dataclass(frozen=True)
class RunFolder:
    path: Path
    #: Held locked for as long as the run goes, so that no other run takes it for an old one.
    going: IO[str] = field(repr=False)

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
        return self.path / RECORD

    @property
    def inkscape_times(self) -> Path:
        """When Inkscape was run, a line each time: when it began and ended, and what it ended with."""
        return self.path / "inkscape.times"

    @property
    def drawings(self) -> Path:
        """What each picture was drawn from, by the SHA-256 of the picture (`inkscape_timer.sh`)."""
        return self.path / "drawings"

    @property
    def pictures(self) -> Path:
        """Every picture the bot posted, by the step that brought it."""
        return self.path / "pictures"

    @property
    def base(self) -> Path:
        """The base that a run of `00-base` saves for the specs after it (`base.py`)."""
        return self.path / "base"

    @property
    def checkpoints(self) -> Path:
        """What a long spec saves on its way, by the number of the step it was saved after (`base.py`)."""
        return self.path / "checkpoints"

    def contents(self) -> str:
        """What tells the copy of the bot from any other: a hash of its files."""
        return _hash_of(self.bot, (path for part in COPIED for path in (self.bot / part).rglob("*")))

    def within(self, name: str) -> RunFolder:
        """A folder called *name* inside this one, with a copy of the same bot and none of its data."""
        inner = RunFolder(self.path / name, self.going)
        inner.temporary.mkdir(parents=True)
        inner.drawings.mkdir()
        inner.bot.mkdir()
        for part in COPIED:
            shutil.copytree(self.bot / part, inner.bot / part, ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy2(self.bot / "VERSION", inner.bot / "VERSION")
        return inner

    def trim(self) -> None:
        """Delete the copy of the bot, once the run has passed."""
        for part in COPIED:
            shutil.rmtree(self.bot / part)


def make_run_folder(name: str, *, runs: Path, root: Path = ROOT) -> RunFolder:
    """Make the folder of a new run of *name* under *runs*, holding a copy of the bot in the checkout *root*."""
    path = _new_folder(runs.resolve(), f"{name}-{datetime.now().astimezone():%Y-%m-%d-%H%M}")
    going = (path / _GOING).open("w")
    fcntl.flock(going, fcntl.LOCK_EX)
    folder = RunFolder(path, going)
    folder.temporary.mkdir()
    folder.drawings.mkdir()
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
    """What a run made now tests: the commit, and the changes to it. And what else a base is known by: the packages
    the bot asks for, and this tool, but for its `LATER` scripts."""
    changed = _git(root, "status", "--porcelain", "--", *COPIED).splitlines()
    tool = Path(__file__).parent
    return {
        "commit": _git(root, "rev-parse", "HEAD"), "uncommitted": [line[3:] for line in changed],
        "requirements": hashlib.sha256((root / "requirements.txt").read_bytes()).hexdigest(),
        "packages": _packages(root),
        "tool": _hash_of(tool, (
            path for path in tool.rglob("*") if not LATER.fullmatch(path.relative_to(tool).as_posix())
        )),
    }


def _packages(root: Path) -> dict[str, str | None]:
    """The version this machine has of each package in `requirements.txt`, which may be another than it asks for."""
    held: dict[str, str | None] = {}
    for line in (root / "requirements.txt").read_text(encoding="utf-8").splitlines():
        if name := re.match(r"[A-Za-z0-9._-]+", line):
            try:
                held[name[0]] = version(name[0])
            except PackageNotFoundError:
                held[name[0]] = None
    return held


def _hash_of(root: Path, paths: Iterable[Path]) -> str:
    """What tells the files among *paths*, all beneath *root*, from any others: a hash of each, by its name."""
    found = hashlib.sha256()
    for path in sorted(paths):
        if path.is_file() and "__pycache__" not in path.parts:
            found.update(f"{path.relative_to(root)}\0{path.stat().st_size}\0".encode())
            found.update(path.read_bytes())
    return found.hexdigest()


def past_runs(name: str, *, runs: Path) -> list[Path]:
    """The folders under *runs* of the runs of *name* that are over, the newest first."""
    return [path for path in _runs_of(name, runs) if not _is_going(path)]


def still_going(name: str, *, runs: Path) -> bool:
    """Whether a run of *name* under *runs* is not over yet."""
    return any(_is_going(path) for path in _runs_of(name, runs))


def _runs_of(name: str, runs: Path) -> list[Path]:
    pattern = re.compile(rf"{re.escape(name)}-\d{{4}}-\d\d-\d\d-\d{{4}}(-\d+)?")
    found = [
        (line["at"], path) for path in (runs.iterdir() if runs.is_dir() else ())
        if pattern.fullmatch(path.name) and not path.is_symlink()
        and (line := _line_of(path, 0)) is not None and line.get("kind") == "run"
    ]
    return [path for _at, path in sorted(found, reverse=True)]


def passed(run: Path) -> bool:
    """Whether the run in the folder *run* went from its first step to its end with nothing wrong."""
    line = _line_of(run, -1)
    return line is not None and line.get("kind") == "result" and line.get("wrong") == [] and not line.get("partial")


def clear_old_runs(name: str, *, runs: Path) -> list[Path]:
    """Delete the runs of *name* under *runs* that are not to be kept, and give their folders."""
    past = past_runs(name, runs=runs)
    keep = {*past[:KEPT], *[path for path in past if passed(path)][:1]}
    old = [path for path in past if path not in keep]
    for path in old:
        # Another run that starts at this moment may be deleting the same one.
        shutil.rmtree(path, ignore_errors=True)
    return old


def _line_of(run: Path, index: int) -> dict[str, object] | None:
    """The line at *index* of the record of the folder *run*, or None where there is no such line."""
    try:
        line = json.loads((run / RECORD).read_text(encoding="utf-8").splitlines()[index])
    except (OSError, ValueError, IndexError):
        return None
    return line if isinstance(line, dict) and "at" in line else None


def _is_going(run: Path) -> bool:
    try:
        with (run / _GOING).open() as going:
            fcntl.flock(going, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except FileNotFoundError:
        return False
    except BlockingIOError:
        return True
    return False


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
