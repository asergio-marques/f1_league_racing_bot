"""The base that `00-base` saves, and every other spec starts from.

It is a folder holding the bot's databases, their locked backup and the server as they stood when the run ended:
the bot's database holds the IDs of the server's roles, channels and messages, and is no use without them.

**It names what it was made with, and is refused for any other:** a base that another version of the bot made would
have a spec judge what that version did. What counts is the bot's own files, the packages it asks for and the
files of this tool that had a hand in it. The commit does not: another one that changed none of those, such as a
document's or a later spec's script, would make the same base.

A **checkpoint** is like it, and is for whoever works on the script of a long spec: what the bot and the server held
after one of its steps, saved without stopping the bot. A run from a checkpoint is a partial one, and never a pass.
"""
from __future__ import annotations

import json
import shutil
import sqlite3
from collections import Counter
from collections.abc import Iterable
from contextlib import closing
from pathlib import Path

from . import to_judge
from .fake_discord import state
from .fake_discord.state import State
from .run import Run
from .run_folder import RunFolder, passed, past_runs

#: What a stopped bot holds of its season, and of the locked backup `00-base` made.
FILES = ("bot.db", "scheduler.db", "bot.bkup.db", "scheduler.bkup.db", "backup.lock")
#: Those of them that a running bot writes. The others stand as they are.
_LIVE = ("bot.db", "scheduler.db")
#: What SQLite leaves beside a database that was not closed.
_SIDE_FILES = ("bot.db-wal", "bot.db-shm", "scheduler.db-wal", "scheduler.db-shm")
_ABOUT = "base.json"

#: How everything opens that is wrong with a base as it is saved and tried.
WRONG = "The saved base: "


class BaseRefused(Exception):
    """The base is not one this run can start from."""


def save(run: Run) -> list[str]:
    """Save the base of *run*, whose bot has stopped. Returns what is wrong with it."""
    folder = run.folder
    wrong = [f"{name} is not in the bot host folder" for name in FILES if not (folder.bot / name).is_file()]
    wrong += [f"The bot left {name} behind as it stopped" for name in _SIDE_FILES if (folder.bot / name).exists()]
    if wrong:
        return wrong
    # The backup is what a later spec restores. It was saved with the season approved, and the previews after it
    # change nothing, so it holds all that the bot's own database holds.
    wrong = _differences(folder.bot / "bot.db", folder.bot / "bot.bkup.db")
    if wrong:
        return wrong
    folder.base.mkdir()
    for name in FILES:
        shutil.copy2(folder.bot / name, folder.base / name)
    about = {"tested": run.tested, "discord": state.saved(run.discord.state)}
    (folder.base / _ABOUT).write_text(json.dumps(about, ensure_ascii=False, indent=1), encoding="utf-8")
    return []


def _differences(database: Path, backup: Path) -> list[str]:
    """The tables that *backup* does not hold as *database* does. Neither is written, nor given any file beside it."""
    held = []
    for path in (database, backup):
        with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro&immutable=1", uri=True)) as db:
            tables = [name for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
            held.append({name: Counter(db.execute(f'SELECT * FROM "{name}"')) for name in tables})  # noqa: S608
    ours, theirs = held
    wrong = [
        f"The backup does not hold the table {name} as the bot's database does"
        for name in sorted(ours.keys() | theirs.keys()) if ours.get(name) != theirs.get(name)
    ]
    return wrong if ours.get("seasons") else [*wrong, "The bot's database holds no season"]


def open_copy(base: Path, folder: RunFolder, testing: dict[str, object]) -> State:
    """Copy the files of *base* into the bot host folder of *folder*, and give the server that goes with them.

    Raises `BaseRefused` where it was not made with what this run is *testing*.
    """
    about = json.loads((base / _ABOUT).read_text(encoding="utf-8"))
    if other := _made_with_another(about["tested"], testing):
        raise BaseRefused(f"The base in {base} was made with another {' and another '.join(other)}")
    for name in FILES:
        shutil.copy2(base / name, folder.bot / name)
    return state.opened(about["discord"])


def _made_with_another(tested: dict[str, object], testing: dict[str, object]) -> list[str]:
    """What a base made while *tested* was tested has otherwise than a run *testing* something needs."""
    return [
        called for what, called in (
            ("contents", "version of the bot"), ("requirements", "list of packages"),
            ("packages", "versions of the packages"), ("tool", "version of this tool"),
        ) if what not in tested or tested[what] != testing[what]
    ]


def find(runs: Path, testing: dict[str, object], *, sound: bool = False) -> Path | None:
    """The newest base under *runs* that a run *testing* something can start from, made by a run that passed. One that
    is only to be *sound* may come of a run that had something wrong, as long as the base itself had not: a single
    wrong word in `00-base` would otherwise keep every other spec from being run."""
    for run in past_runs("00-base", runs=runs):
        about = run / "base" / _ABOUT
        if (passed(run) or sound and _is_sound(run)) and about.is_file() and not _made_with_another(
            json.loads(about.read_text(encoding="utf-8"))["tested"], testing,
        ):
            return about.parent
    return None


def _is_sound(run: Path) -> bool:
    """Whether the run in the folder *run* reached its end and found nothing wrong with the base it saved."""
    judged = to_judge.of(run)
    return to_judge.reached_its_end(judged) and not any(each["text"].startswith(WRONG) for each in judged["wrong"])


def save_checkpoint(run: Run, step: int) -> None:
    """Save what *run* holds now, its bot done with *step* and nothing under way. The bot runs on, and its databases
    are only read."""
    folder = run.folder.checkpoints / f"{step:02d}"
    folder.mkdir(parents=True)
    for name in FILES:
        if name not in _LIVE:
            shutil.copy2(run.folder.bot / name, folder / name)
            continue
        with (
            closing(sqlite3.connect(f"{(run.folder.bot / name).as_uri()}?mode=ro", uri=True)) as live,
            closing(sqlite3.connect(folder / name)) as copy,
        ):
            live.backup(copy)
    about = {"tested": run.tested, "discord": state.saved(run.discord.state)}
    (folder / _ABOUT).write_text(json.dumps(about, ensure_ascii=False, indent=1), encoding="utf-8")


def find_checkpoint(names: Iterable[str], before: int, runs: Path, testing: dict[str, object]) -> tuple[Path, int]:
    """The newest checkpoint of the runs of any of *names* under *runs* that stands nearest before step *before*, and
    the step it was saved after. It must be of the bot this run is *testing*; it may be of another version of this
    tool, a script under work changing with every try.

    Raises `BaseRefused` where there is none.
    """
    found = [
        (int(path.name), path.stat().st_mtime, path) for name in names for run in past_runs(name, runs=runs)
        for path in (run / "checkpoints").glob("[0-9][0-9]") if (path / _ABOUT).is_file() and int(path.name) < before
    ]
    for step, _saved, path in sorted(found, reverse=True):
        tested = json.loads((path / _ABOUT).read_text(encoding="utf-8"))["tested"]
        if tested["contents"] == testing["contents"]:
            return path, step
    raise BaseRefused(f"There is no checkpoint before step {before} that this version of the bot made")


def made_with_another_tool(checkpoint: Path, testing: dict[str, object]) -> bool:
    tested = json.loads((checkpoint / _ABOUT).read_text(encoding="utf-8"))["tested"]
    return bool(tested["tool"] != testing["tool"])


def open_checkpoint(checkpoint: Path, folder: RunFolder) -> State:
    """Copy the files of *checkpoint* into the bot host folder of *folder*, and give the server that goes with them."""
    for name in FILES:
        shutil.copy2(checkpoint / name, folder.bot / name)
    return state.opened(json.loads((checkpoint / _ABOUT).read_text(encoding="utf-8"))["discord"])
