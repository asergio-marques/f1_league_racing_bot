"""One run: its folder, its fake Discord and its bot, opened together and closed together."""
from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field

from .bot_process import BotFailed, BotProcess
from .fake_discord.record import Record
from .fake_discord.server import FakeDiscord
from .fake_discord.state import State
from .run_folder import RunFolder, tested


@dataclass
class Run:
    folder: RunFolder
    record: Record
    discord: FakeDiscord
    bot: BotProcess
    #: What went wrong, each in a sentence. It is whole once the run is closed.
    wrong: list[str] = field(default_factory=list)


@asynccontextmanager
async def opened(folder: RunFolder, state: State | None = None) -> AsyncIterator[Run]:
    """A run in *folder* against a fake Discord holding *state*, or a new server. The bot is not started.

    Closing it stops the bot and the server, and adds every fault and every problem in the host log to what
    went wrong. The record's last line is the result, whatever ended the run: one cut short has not passed.
    """
    record = Record(folder.record)
    record.write("run", **tested())
    discord = FakeDiscord(record, state)
    run = Run(folder, record, discord, BotProcess(folder, discord))
    await discord.start()
    try:
        yield run
    except BotFailed as failed:
        run.wrong.append(str(failed))
    except BaseException as error:
        run.wrong.append(f"The run did not finish: {error!r}")
        raise
    finally:
        await run.bot.stop()
        await discord.stop()
        run.wrong += [f"Fault: {fault}" for fault in record.faults]
        run.wrong += [f"In the host log: {problem}" for problem in run.bot.problems()]
        record.write("result", wrong=run.wrong)
        record.close()
