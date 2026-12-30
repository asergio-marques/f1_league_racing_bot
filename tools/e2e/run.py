"""One run: its folder, its fake Discord and its bot, opened together and closed together."""
from __future__ import annotations

import re
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field

from .bot_process import BotFailed, BotProcess
from .candidate import machine
from .fake_discord.record import Record
from .fake_discord.server import FakeDiscord
from .fake_discord.state import State
from .run_folder import RunFolder, tested


#: How the news opens that tells of a request refused.
REFUSED = "Discord refused a request: "
#: And how the news opens that the bot's own log complains of something.
COMPLAINED = "In the host log: "
_LOOK_UP = re.compile(r"GET /api/v10/guilds/\d+/members/(\d+): 404,")


@dataclass
class Run:
    folder: RunFolder
    record: Record
    discord: FakeDiscord
    bot: BotProcess
    #: What it tests: the commit, the changes to it, and what tells its copy of the bot from any other.
    tested: dict[str, object]
    #: What went wrong, each in a sentence. It is whole once the run is closed.
    wrong: list[str] = field(default_factory=list)
    #: The IDs that are on no account, a fake driver's: the bot may look for them, and be told there is no such user.
    nobody: frozenset[str] = frozenset()
    #: The step whose checkpoint it started from, where it did not start with the first. It can then not pass.
    after: int | None = None
    #: How many of the faults, the refused requests and the problems in the host log have been told.
    _told: list[int] = field(default_factory=lambda: [0, 0, 0])

    def news(self) -> list[str]:
        """What went wrong beneath the run since it was last asked: the server's faults, the requests it refused
        and what the bot's own log complains of. A refusal is no fault of the server's, and still the bot asked
        for something it could not have."""
        found = [
            [f"Fault: {each}" for each in self.record.faults],
            [
                f"{REFUSED}{each}" for each in self.discord.rest.refused
                if (looked_up := _LOOK_UP.match(each)) is None or looked_up[1] not in self.nobody
            ],
            [f"{COMPLAINED}{each}" for each in self.bot.problems()],
        ]
        new = [each for all_, told in zip(found, self._told, strict=True) for each in all_[told:]]
        self._told = [len(all_) for all_ in found]
        return new


def what_is_tested(folder: RunFolder) -> dict[str, object]:
    return {**tested(), "contents": folder.contents()}


@asynccontextmanager
async def opened(folder: RunFolder, state: State | None = None, *, after: int | None = None) -> AsyncIterator[Run]:
    """A run in *folder* against a fake Discord holding *state*, or a new server. The bot is not started. One that
    goes on *after* a step is a partial one, and its record says so.

    Closing it stops the bot and the server, and adds to what went wrong whatever has not been told yet. The
    record's last line is the result, whatever ended the run: one cut short has not passed.
    """
    record = Record(folder.record)
    testing = what_is_tested(folder)
    record.write("run", **testing, machine=machine(), **({} if after is None else {"partial": f"after step {after}"}))
    discord = FakeDiscord(record, state)
    run = Run(folder, record, discord, BotProcess(folder, discord), testing, after=after)
    await discord.start()
    finished = False
    try:
        yield run
        finished = True
    except BotFailed as failed:
        run.wrong.append(str(failed))
    except BaseException as error:
        run.wrong.append(f"The run did not finish: {error!r}")
        raise
    finally:
        await run.bot.stop()
        await discord.stop()
        run.wrong += run.news()
        record.write("result", wrong=run.wrong, partial=after is not None, finished=finished)
        record.close()


async def run_script(
    folder: RunFolder, script: Callable[[Run], Awaitable[None]], state: State | None = None, *,
    after: int | None = None,
) -> list[str]:
    """Run *script* in *folder*, against the server that *state* holds, or a new one, and *after* a step where it does
    not begin with the first. Returns what went wrong, or nothing."""
    async with opened(folder, state, after=after) as run:
        await script(run)
    return run.wrong
