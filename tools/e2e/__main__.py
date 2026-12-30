"""Run the end-to-end specs without a person, against a fake Discord server on this machine (#1224).

    .venv/bin/python tools/e2e check-host
    .venv/bin/python tools/e2e start
    .venv/bin/python tools/e2e 00-base
    .venv/bin/python tools/e2e 01-calendar-changes
    .venv/bin/python tools/e2e about 00-base 01-calendar-changes
    .venv/bin/python tools/e2e report ~/e2e-tests/reports/2026-12-30-1754-0.5.1-RC1

- `check-host` says what this machine lacks for a run, or that it lacks nothing. Every run checks it first, and
  stops there, with everything that is missing named, before it makes anything.
- `start` checks that the bot starts against the fake Discord, stops, and starts again. It is the first three
  steps of `tests/e2e/00-base.md`, and the quick check that this tool works before a longer run.
- Any other runs the spec of that name in `tests/e2e/`, step by step. Every spec but `00-base` starts from the
  base that one saves: the newest that suits is used, and where there is none, `00-base` is run first.
- `08-full-season --from 47`, or any spec but `00-base`, is for working on its script: it goes on from the newest
  checkpoint before step 47 that an earlier run saved, with a bot started afresh. It ends with 3 whatever came of it,
  for it is never a pass.
- `about` says as JSON what a run of the specs named, or of all, would test (`candidate.py`), and `report` writes the
  report of the runs in a folder (`report.py`). Both are for the `e2e-tester` skill, which has the specs run and
  judged. `to-judge` says what is to be judged of one run (`to_judge.py`), which each writes down as it ends.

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
import json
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
    "01-calendar-changes": "run tests/e2e/01-calendar-changes.md",
    "02-points-and-syncs": "run tests/e2e/02-points-and-syncs.md",
    "03-modules-off-and-on": "run tests/e2e/03-modules-off-and-on.md",
    "04-settings-and-teams": "run tests/e2e/04-settings-and-teams.md",
    "05-image-config": "run tests/e2e/05-image-config.md",
    "06-signup-and-drivers": "run tests/e2e/06-signup-and-drivers.md",
    "07-endings-and-a-new-league": "run tests/e2e/07-endings-and-a-new-league.md",
    "08-full-season": "run tests/e2e/08-full-season.md",
}
#: What runs nothing, and takes names or a folder after it.
ASIDE = {
    "about": "say what a run of the specs named, or of all, would test", "report": "write the report in a folder",
    "to-judge": "say what is to be judged of the run in a folder",
}
#: What needs no base.
WITHOUT_BASE = ("start", "00-base")
#: What saves checkpoints on its way.
LONG = (
    "01-calendar-changes", "02-points-and-syncs", "03-modules-off-and-on", "04-settings-and-teams",
    "05-image-config", "06-signup-and-drivers", "07-endings-and-a-new-league", "08-full-season",
)
#: What a partial run ends with, whatever came of it: neither a pass nor a failure of the spec.
PARTIAL = 3


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="python tools/e2e", description="Run the end-to-end specs by themselves.",
        epilog="; ".join(f"{name}: {does}" for name, does in {**WHAT, **ASIDE}.items()),
    )
    parser.add_argument("what", choices=[*WHAT, *ASIDE])
    parser.add_argument("of", nargs="*", help=f"the specs, or the folder, for {', '.join(ASIDE)}")
    parser.add_argument("--critical-fix", metavar="SPEC", help="with about: the one spec a Critical fix alone needs")
    parser.add_argument("--runs", type=Path, default=RUNS, help=f"where runs are kept (default: {RUNS})")
    parser.add_argument(
        "--from", type=int, dest="step", metavar="STEP",
        help=f"go on from the checkpoint before STEP, to work on a script; such a run never passes ({', '.join(LONG)})",
    )
    parser.add_argument(
        "--sound-base", action="store_true",
        help="start from a base that has nothing wrong with it, though something else was wrong in the run that made it, "
        "and make none where one was tried already",
    )
    arguments = parser.parse_args()
    if arguments.what in ASIDE:
        return _aside(parser, arguments)
    if arguments.of or arguments.critical_fix:
        parser.error(f"{arguments.what} takes no {'--critical-fix' if arguments.critical_fix else 'names after it'}")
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
    return _run(arguments.what, arguments.runs, sound=arguments.sound_base)


def _aside(parser: argparse.ArgumentParser, arguments: argparse.Namespace) -> int:
    """Do what runs nothing."""
    from e2e import candidate, report, to_judge

    if arguments.what == "about":
        try:
            about = candidate.about({*WHAT} - {"check-host", "start"}, arguments.of, arguments.critical_fix)
        except ValueError as unknown:
            parser.error(str(unknown))
        print(json.dumps(about, ensure_ascii=False, indent=1))
        return 0
    if len(arguments.of) != 1 or not Path(arguments.of[0]).is_dir():
        parser.error(f"{arguments.what} takes one folder")
    folder = Path(arguments.of[0])
    if arguments.what == "report":
        print(report.write(folder))
    else:
        print(json.dumps(to_judge.of(folder), ensure_ascii=False, indent=1))
    return 0


def _run(what: str, runs: Path, *, sound: bool = False) -> int:
    """Run *what* from its first step to its last, and first, where it needs a base and there is none, `00-base`. A
    base that is only *sound* will do where that is asked (`base.find`)."""
    # Only now, the packages it needs being there.
    from e2e import base
    from e2e.run import what_is_tested
    from e2e.run_folder import past_runs

    folder = _new_folder(what, runs)
    state = None
    if what not in WITHOUT_BASE:
        testing = what_is_tested(folder)
        found = base.find(runs, testing, sound=sound)
        if found is None and sound and past_runs("00-base", runs=runs):
            # It would only fail again, and each later spec after it.
            print(f"{what}: not run, for want of a base: 00-base was run, and left none that is good")
            shutil.rmtree(folder.path)
            return 1
        if found is None:
            print("There is no base to start from, so 00-base is run first")
            failed = _run("00-base", runs)
            if failed and not sound or (found := base.find(runs, testing, sound=sound)) is None:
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
    from e2e import to_judge
    from e2e.check_start import check_start
    from e2e.pictures import drawing_times
    from e2e.run import run_script
    from e2e.specs import (
        spec_00_base, spec_01_calendar_changes, spec_02_points_and_syncs, spec_03_modules_off_and_on,
        spec_04_settings_and_teams, spec_05_image_config, spec_06_signup_and_drivers, spec_07_endings_and_a_new_league,
        spec_08_full_season,
    )

    scripts = {
        "start": check_start, "00-base": spec_00_base.script, "01-calendar-changes": spec_01_calendar_changes.script,
        "02-points-and-syncs": spec_02_points_and_syncs.script,
        "03-modules-off-and-on": spec_03_modules_off_and_on.script,
        "04-settings-and-teams": spec_04_settings_and_teams.script,
        "05-image-config": spec_05_image_config.script, "06-signup-and-drivers": spec_06_signup_and_drivers.script,
        "07-endings-and-a-new-league": spec_07_endings_and_a_new_league.script, "08-full-season": spec_08_full_season.script,
    }
    print(f"Run: {folder.path}")
    began = time.monotonic()
    try:
        wrong = asyncio.run(run_script(folder, scripts[what], state, after=after))
    finally:
        to_judge.write(folder.path)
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
