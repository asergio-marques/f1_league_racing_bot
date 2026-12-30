"""Check that the bot starts against the fake Discord, stops, and starts again: the first three steps of
`tests/e2e/00-base.md`, and the quick check that this tool works before a longer run."""
from __future__ import annotations

import re

from .bot_process import BotProcess
from .fake_discord.server import FakeDiscord
from .run import opened
from .run_folder import RunFolder

#: What `00-base` step 3 has the host log say, in order.
STARTED = (r"Starting bot\.\.\.$", r"Logged in as .+ \(id=\d+\)$", r"Synced \d+ slash command\(s\)$")


async def check_start(folder: RunFolder) -> list[str]:
    """Start the bot in *folder*, stop it and start it again. Returns what went wrong, or nothing."""
    async with opened(folder) as run:
        run.wrong += check_up(await run.bot.start(), run.bot, run.discord)
        for database in ("bot.db", "scheduler.db"):
            if not (folder.bot / database).is_file():
                run.wrong.append(f"{database} is not in the bot host folder")
        first = _command_ids(run.discord)
        run.wrong += check_up(await run.bot.restart(), run.bot, run.discord)
        if _command_ids(run.discord) != first:
            run.wrong.append("The commands synced after the restart are not those synced before it")
    return run.wrong


def check_up(synced: int, bot: BotProcess, discord: FakeDiscord) -> list[str]:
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
