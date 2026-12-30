"""One run: its folder, its fake Discord and its bot, opened together and closed together."""
from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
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
    #: How many of the faults, the refused requests and the problems in the host log have been told.
    _told: list[int] = field(default_factory=lambda: [0, 0, 0])

    def news(self) -> list[str]:
        """What went wrong beneath the run since it was last asked: the server's faults, the requests it refused
        and what the bot's own log complains of. A refusal is no fault of the server's, and still the bot asked
        for something it could not have."""
        found = [
            [f"Fault: {each}" for each in self.record.faults],
            [f"Discord refused a request: {each}" for each in self.discord.rest.refused],
            [f"In the host log: {each}" for each in self.bot.problems()],
        ]
        new = [each for all_, told in zip(found, self._told, strict=True) for each in all_[told:]]
        self._told = [len(all_) for all_ in found]
        return new


@asynccontextmanager
async def opened(folder: RunFolder, state: State | None = None) -> AsyncIterator[Run]:
    """A run in *folder* against a fake Discord holding *state*, or a new server. The bot is not started.

    Closing it stops the bot and the server, and adds to what went wrong whatever has not been told yet. The
    record's last line is the result, whatever ended the run: one cut short has not passed.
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
        run.wrong += run.news()
        record.write("result", wrong=run.wrong)
        record.close()


async def run_script(folder: RunFolder, script: Callable[[Run], Awaitable[None]]) -> list[str]:
    """Run *script* in *folder*, against a new server. Returns what went wrong, or nothing."""
    async with opened(folder) as run:
        await script(run)
    return run.wrong
