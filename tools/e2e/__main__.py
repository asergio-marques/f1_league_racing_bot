"""Run the end-to-end specs without a person, against a fake Discord server on this machine (#1224).

    .venv/bin/python tools/e2e check-host
    .venv/bin/python tools/e2e start
    .venv/bin/python tools/e2e 00-base
    .venv/bin/python tools/e2e 08-full-season

- `check-host` says what this machine lacks for a run, or that it lacks nothing. Every run checks it first, and
  stops there, with everything that is missing named, before it makes anything.
- `start` checks that the bot starts against the fake Discord, stops, and starts again. It is the first three
  steps of `tests/e2e/00-base.md`, and the quick check that this tool works before a longer run.
- Any other runs the spec of that name in `tests/e2e/`, step by step. Every spec but `00-base` starts from the
  base that one saves: the newest that suits is used, and where there is none, `00-base` is run first.
- `08-full-season --from 47` is for working on its script: it goes on from the newest checkpoint before step 47 that
  an earlier run saved, with a bot started afresh. It ends with 3 whatever came of it, for it is never a pass.

It tests the checkout it lies in, from a copy, and needs no token, no `.env` and no network: only the
virtualenv, git, Inkscape and the font the shipped templates name. In a worktree, use the main checkout's
virtualenv. Every run keeps a folder of its own under `~/e2e-tests/runs/`, or under `--runs`: `host.log` is what
the bot printed, `record.jsonl` what the server saw, and `bot/` the bot host folder. A run that passed keeps all
but its copy of the bot, and old runs are deleted as `run_folder.py` says. It runs on Linux and WSL. It is no
part of the pytest suite and has no tests.
"""
from __future__ import annotations

import argparse
import asyncio
import shutil
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING

TOOLS = Path(__file__).resolve().parents[1]
#: Run as `python tools/e2e`, Python puts this folder itself on the path, where a file of ours could stand in
#: for a library's. It is imported as the package `e2e` instead.
sys.path[:] = [str(TOOLS), *(p for p in sys.path if Path(p or ".").resolve() != TOOLS / "e2e")]

from e2e import host_check  # noqa: E402

if TYPE_CHECKING:
    from e2e.fake_discord.state import State
    from e2e.run_folder import RunFolder

#: Beside the logs of the runs on real Discord, and outside the checkout, so that removing a worktree does
#: not take its runs with it.
RUNS = Path.home() / "e2e-tests" / "runs"

WHAT = {
    "check-host": "say what this machine lacks for a run",
    "start": "check that the bot starts, stops and starts again",
    "00-base": "run tests/e2e/00-base.md",
    "08-full-season": "run tests/e2e/08-full-season.md",
}
#: What needs no base.
WITHOUT_BASE = ("start", "00-base")
#: What saves checkpoints on its way.
LONG = ("08-full-season",)
#: What a partial run ends with, whatever came of it: neither a pass nor a failure of the spec.
PARTIAL = 3


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="python tools/e2e", description="Run the end-to-end specs by themselves.",
        epilog="; ".join(f"{name}: {does}" for name, does in WHAT.items()),
    )
    parser.add_argument("what", choices=list(WHAT))
    parser.add_argument("--runs", type=Path, default=RUNS, help=f"where runs are kept (default: {RUNS})")
    parser.add_argument(
        "--from", type=int, dest="step", metavar="STEP",
        help=f"go on from the checkpoint before STEP, to work on a script; such a run never passes ({', '.join(LONG)})",
    )
    arguments = parser.parse_args()
    if arguments.step is not None and arguments.what not in LONG:
        parser.error(f"{arguments.what} saves no checkpoints to go on from")

    lacking = host_check.missing(arguments.runs)
    for each in lacking:
        print(f"MISSING: {each}")
    if lacking or arguments.what == "check-host":
        print(f"This machine {'cannot run the specs yet' if lacking else 'has everything a run needs'}")
        return 1 if lacking else 0
    if arguments.step is not None:
        return _run_from(arguments.what, arguments.step, arguments.runs)
    return _run(arguments.what, arguments.runs)


def _run(what: str, runs: Path) -> int:
    """Run *what* from its first step to its last, and first, where it needs a base and there is none, `00-base`."""
    # Only now, the packages it needs being there.
    from e2e import base
    from e2e.run import what_is_tested

    folder = _new_folder(what, runs)
    state = None
    if what not in WITHOUT_BASE:
        testing = what_is_tested(folder)
        found = base.find(runs, testing)
        if found is None:
            print("There is no base to start from, so 00-base is run first")
            if _run("00-base", runs) or (found := base.find(runs, testing)) is None:
                print(f"{what}: not run, for want of a base")
                shutil.rmtree(folder.path)
                return 1
        print(f"Base: {found}")
        state = base.open_copy(found, folder, testing)
    wrong = _play(what, folder, state)
    if not wrong:
        folder.trim()
    print(f"{what}: {'failed' if wrong else 'passed'}")
    return 1 if wrong else 0


def _run_from(what: str, step: int, runs: Path) -> int:
    """Run *what* from the newest checkpoint before *step*, in a folder that is never taken for a whole run's."""
    from e2e import base
    from e2e.run import what_is_tested

    partial = f"{what}-part"
    folder = _new_folder(partial, runs)
    try:
        testing = what_is_tested(folder)
        checkpoint, after = base.find_checkpoint((what, partial), step, runs, testing)
    except base.BaseRefused as refused:
        print(f"{what}: not run. {refused}")
        shutil.rmtree(folder.path)
        return 1
    print(f"Checkpoint: {checkpoint}")
    if base.made_with_another_tool(checkpoint, testing):
        print("It was made with another version of this tool, which may have judged or done otherwise since")
    wrong = _play(what, folder, base.open_checkpoint(checkpoint, folder), after=after)
    print(f"{what}: partial, from step {after + 1}: {'failed' if wrong else 'nothing wrong, which is no pass'}")
    return PARTIAL


def _new_folder(name: str, runs: Path) -> RunFolder:
    from e2e.run_folder import clear_old_runs, make_run_folder

    for old in clear_old_runs(name, runs=runs):
        print(f"Deleted an old run: {old}")
    return make_run_folder(name, runs=runs)


def _play(what: str, folder: RunFolder, state: State | None, *, after: int | None = None) -> list[str]:
    """Run the script of *what* in *folder*, and tell how it went. Returns what went wrong."""
    from e2e.check_start import check_start
    from e2e.pictures import drawing_times
    from e2e.run import run_script
    from e2e.specs import spec_00_base, spec_08_full_season

    scripts = {"start": check_start, "00-base": spec_00_base.script, "08-full-season": spec_08_full_season.script}
    print(f"Run: {folder.path}")
    began = time.monotonic()
    wrong = asyncio.run(run_script(folder, scripts[what], state, after=after))
    for each in wrong:
        print(f"FAILED: {each}")
    took = time.monotonic() - began
    drawn, drawing, longest = drawing_times(folder.inkscape_times)
    print(f"Time: {took:.0f} seconds")
    if drawn:
        print(f"In Inkscape: {drawing:.0f} seconds ({drawing / took:.0%}), for {drawn} pictures of up to {longest:.1f}")
    return wrong


if __name__ == "__main__":
    sys.exit(main())
