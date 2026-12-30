"""Run the end-to-end specs without a person, against a fake Discord server on this machine (#1224).

    .venv/bin/python tools/e2e start

`start` checks that the bot starts against the fake Discord, stops, and starts again. It is the first three
steps of `tests/e2e/00-base.md`, and the quick check that this tool works before a longer run.

It tests the checkout it lies in, from a copy, and needs nothing but the virtualenv: no token, no `.env` and
no network. In a worktree, use the main checkout's virtualenv. Every run keeps a folder of its own under
`~/e2e-tests/runs/`, or under `--runs`: `host.log` is what the bot printed, `record.jsonl` what the server saw,
and `bot/` the bot host folder. A run that passed keeps all but its copy of the bot, and old runs are deleted
as `run_folder.py` says. It runs on Linux and WSL. It is no part of the pytest suite and has no tests.
"""
from __future__ import annotations

import argparse
import asyncio
import re
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
#: Run as `python tools/e2e`, Python puts this folder itself on the path, where a file of ours could stand in
#: for a library's. It is imported as the package `e2e` instead.
sys.path[:] = [str(TOOLS), *(p for p in sys.path if Path(p or ".").resolve() != TOOLS / "e2e")]

from e2e.bot_process import BotFailed, BotProcess  # noqa: E402
from e2e.fake_discord.record import Record  # noqa: E402
from e2e.fake_discord.server import FakeDiscord  # noqa: E402
from e2e.run_folder import RUNS, RunFolder, clear_old_runs, make_run_folder, tested  # noqa: E402

#: What `00-base` step 3 has the host log say, in order.
STARTED = (r"Starting bot\.\.\.$", r"Logged in as .+ \(id=\d+\)$", r"Synced \d+ slash command\(s\)$")


async def check_start(folder: RunFolder) -> list[str]:
    """Start the bot in *folder*, stop it and start it again. Returns what went wrong, or nothing."""
    record = Record(folder.record)
    record.write("run", **tested())
    discord = FakeDiscord(record)
    await discord.start()
    bot = BotProcess(folder, discord)
    wrong: list[str] = []
    try:
        wrong += _check_up(await bot.start(), bot, discord)
        for database in ("bot.db", "scheduler.db"):
            if not (folder.bot / database).is_file():
                wrong.append(f"{database} is not in the bot host folder")
        first = _command_ids(discord)
        wrong += _check_up(await bot.restart(), bot, discord)
        if _command_ids(discord) != first:
            wrong.append("The commands synced after the restart are not those synced before it")
    except BotFailed as failed:
        wrong.append(str(failed))
    except BaseException as error:
        # Said in the record too, which is what a run is judged from: a run cut short has not passed.
        wrong.append(f"The run did not finish: {error!r}")
        raise
    finally:
        await bot.stop()
        await discord.stop()
        wrong += [f"Fault: {fault}" for fault in record.faults]
        wrong += [f"In the host log: {problem}" for problem in bot.problems()]
        record.write("result", wrong=wrong)
        record.close()
    return wrong


def _check_up(synced: int, bot: BotProcess, discord: FakeDiscord) -> list[str]:
    """What is wrong with a bot that says it is up, having *synced* so many commands."""
    wrong = []
    lines = iter(bot.log_since_start())
    for expected in STARTED:
        if not any(re.search(expected, line) for line in lines):
            wrong.append(f"The host log does not say, in its turn: {expected}")
    held = len(discord.state.commands.get(None, []))
    if not held:
        wrong.append("The bot synced no commands")
    if synced != held:
        wrong.append(f"The bot says it synced {synced} commands, and Discord holds {held}")
    if not discord.gateway.connected:
        wrong.append("The bot is not connected")
    return wrong


def _command_ids(discord: FakeDiscord) -> dict[str | None, dict[str, str]]:
    return {
        place: {command["name"]: command["id"] for command in commands}
        for place, commands in discord.state.commands.items()
    }


def main() -> int:
    parser = argparse.ArgumentParser(prog="python tools/e2e", description="Run the end-to-end specs by themselves.")
    parser.add_argument("what", choices=["start"], help="start: check that the bot starts, stops and starts again")
    parser.add_argument("--runs", type=Path, default=RUNS, help=f"where runs are kept (default: {RUNS})")
    arguments = parser.parse_args()
    for old in clear_old_runs(arguments.what, runs=arguments.runs):
        print(f"Deleted an old run: {old}")
    folder = make_run_folder(arguments.what, runs=arguments.runs)
    print(f"Run: {folder.path}")
    wrong = asyncio.run(check_start(folder))
    for each in wrong:
        print(f"FAILED: {each}")
    if not wrong:
        folder.trim()
    print(f"{arguments.what}: {'failed' if wrong else 'passed'}")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
