"""Run the end-to-end specs without a person, against a fake Discord server on this machine (#1224).

    .venv/bin/python tools/e2e check-host
    .venv/bin/python tools/e2e start

- `check-host` says what this machine lacks for a run, or that it lacks nothing. Every run checks it first, and
  stops there, with everything that is missing named, before it makes anything.
- `start` checks that the bot starts against the fake Discord, stops, and starts again. It is the first three
  steps of `tests/e2e/00-base.md`, and the quick check that this tool works before a longer run.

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
import sys
import time
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
#: Run as `python tools/e2e`, Python puts this folder itself on the path, where a file of ours could stand in
#: for a library's. It is imported as the package `e2e` instead.
sys.path[:] = [str(TOOLS), *(p for p in sys.path if Path(p or ".").resolve() != TOOLS / "e2e")]

from e2e import host_check  # noqa: E402

#: Beside the logs of the runs on real Discord, and outside the checkout, so that removing a worktree does
#: not take its runs with it.
RUNS = Path.home() / "e2e-tests" / "runs"

WHAT = {
    "check-host": "say what this machine lacks for a run",
    "start": "check that the bot starts, stops and starts again",
    "00-base": "run tests/e2e/00-base.md",
}


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="python tools/e2e", description="Run the end-to-end specs by themselves.",
        epilog="; ".join(f"{name}: {does}" for name, does in WHAT.items()),
    )
    parser.add_argument("what", choices=list(WHAT))
    parser.add_argument("--runs", type=Path, default=RUNS, help=f"where runs are kept (default: {RUNS})")
    arguments = parser.parse_args()

    lacking = host_check.missing(arguments.runs)
    for each in lacking:
        print(f"MISSING: {each}")
    if lacking or arguments.what == "check-host":
        print(f"This machine {'cannot run the specs yet' if lacking else 'has everything a run needs'}")
        return 1 if lacking else 0
    return _run(arguments.what, arguments.runs)


def _run(what: str, runs: Path) -> int:
    # Only now, the packages they need being there.
    from e2e.check_start import check_start
    from e2e.pictures import drawing_times
    from e2e.run import run_script
    from e2e.run_folder import clear_old_runs, make_run_folder
    from e2e.specs import spec_00_base

    for old in clear_old_runs(what, runs=runs):
        print(f"Deleted an old run: {old}")
    began = time.monotonic()
    folder = make_run_folder(what, runs=runs)
    print(f"Run: {folder.path}")
    wrong = asyncio.run(run_script(folder, {"start": check_start, "00-base": spec_00_base.script}[what]))
    for each in wrong:
        print(f"FAILED: {each}")
    if not wrong:
        folder.trim()
    took = time.monotonic() - began
    drawn, drawing, longest = drawing_times(folder.inkscape_times)
    print(f"Time: {took:.0f} seconds")
    if drawn:
        print(f"In Inkscape: {drawing:.0f} seconds ({drawing / took:.0%}), for {drawn} pictures of up to {longest:.1f}")
    print(f"{what}: {'failed' if wrong else 'passed'}")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
