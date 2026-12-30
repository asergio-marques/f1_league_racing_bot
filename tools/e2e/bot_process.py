"""The bot of a run: started, stopped and restarted as its host would, and read through what it prints."""
from __future__ import annotations

import asyncio
import os
import re
import signal
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from .fake_discord.server import FakeDiscord
from .launch import GUARD
from .run_folder import RunFolder

LAUNCHER = Path(__file__).with_name("launch.py")

SECONDS_TO_START = 60
SECONDS_TO_STOP = 60
SECONDS_BETWEEN_LOOKS = 0.05

#: The line that says the bot is up, its number being how many commands it synced everywhere.
UP = re.compile(r"Synced (\d+) slash command\(s\)$")
#: The line that says it came up but Discord refused its commands.
SYNC_REFUSED = "Failed to sync slash commands"

#: The two warnings discord.py gives at every start, the bot having no use for voice.
EXPECTED_WARNINGS = (
    "discord.client: PyNaCl is not installed, voice will NOT be supported",
    "discord.client: davey is not installed, voice will NOT be supported",
)

#: What discord.py says every ten seconds of a bot that is stuck, from a thread of its own.
_STUCK = re.compile(r"heartbeat blocked for more than \d+ seconds")

_ENTRY = re.compile(r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d{3} \[(\w+)\] (.*)$")
WRONG_LEVELS = ("WARNING", "ERROR", "CRITICAL")
_TRACEBACK = "Traceback (most recent call last):"
#: What Python prints by itself, outside the bot's log, besides a traceback: an exception it could not raise,
#: one that ended a thread, a warning, or its own crash.
_PRINTED = re.compile(r"^(Exception ignored |Exception in thread |Fatal Python error|.+:\d+: \w*Warning: )")
#: The two lines Python joins the tracebacks of one failure with.
_CHAINS = (
    "During handling of the above exception, another exception occurred:",
    "The above exception was the direct cause of the following exception:",
)


class BotFailed(Exception):
    """The bot did not start, or did not stop, as it should."""


@dataclass
class _Start:
    """One start of the bot: where in the host log it begins, and where it was told to stop."""

    begins: int
    told_to_stop: int | None = None


class BotProcess:
    """The bot in *folder*, run against *discord*. One at a time, however often it is restarted."""

    def __init__(self, folder: RunFolder, discord: FakeDiscord) -> None:
        self._folder = folder
        self._discord = discord
        self._process: asyncio.subprocess.Process | None = None
        self._starts: list[_Start] = []
        #: The size of the host log when `said` last counted, and what it came to.
        self._counted: tuple[int, int] = (0, 0)

    @property
    def running(self) -> bool:
        return self._process is not None and self._process.returncode is None

    @property
    def working(self) -> bool:
        """Whether any thread of the bot is running, waits for its turn to, or waits for the disk, at this instant.
        One that is done sleeps until something comes."""
        if self._process is None:
            return False
        for stat in Path(f"/proc/{self._process.pid}/task").glob("*/stat"):
            try:
                # The state follows the thread's name, which stands in brackets and may hold any.
                state = stat.read_text().rpartition(")")[2].split()[0]
            except (FileNotFoundError, ProcessLookupError):
                continue  # It ended meanwhile.
            if state in "RD":
                return True
        return False

    @property
    def said(self) -> int:
        """How many things the bot has printed, those apart that only tell of its being stuck: they come for as long as
        it is, and would pass for work."""
        if (size := self._log_size()) != self._counted[0]:
            entries = _entries(self._log(0, None))
            self._counted = size, sum(_STUCK.search(entry[0]) is None for entry in entries)
        return self._counted[1]

    async def start(self) -> int:
        """Start the bot and wait until it is up. Returns how many commands it says it synced everywhere.

        Raises `BotFailed` where it ends, is refused or does not come up in time, or where the fake Discord
        records a fault meanwhile.
        """
        if self.running:
            raise BotFailed("The bot was started while it was running")
        self._starts.append(_Start(begins=self._log_size()))
        record = self._discord.record
        with self._folder.host_log.open("ab") as log:
            self._process = await asyncio.create_subprocess_exec(
                # -P keeps this tool's own folder off the bot's path. In a session of its own, the bot does not
                # get a Ctrl-C meant for the run, which stops it in its turn.
                sys.executable, "-P", "-u", str(LAUNCHER), cwd=self._folder.bot, env=self._environment(),
                stdin=asyncio.subprocess.PIPE, stdout=log, stderr=log, start_new_session=True,
            )
        record.write("bot started", pid=self._process.pid)
        deadline = time.monotonic() + SECONDS_TO_START
        while time.monotonic() < deadline:
            lines = self.log_since_start()
            for line in lines:
                if up := UP.search(line):
                    return int(up[1])
                if SYNC_REFUSED in line:
                    raise BotFailed(f"Discord refused the bot's commands: {line}")
            if record.faulted.is_set():
                raise BotFailed(f"The run failed as the bot started: {record.faults[0]}")
            if not self.running:
                raise BotFailed(f"The bot ended as it started ({self._process.returncode}): {_last(lines)}")
            await asyncio.sleep(SECONDS_BETWEEN_LOOKS)
        raise BotFailed(f"The bot was not up after {SECONDS_TO_START} seconds: {_last(self.log_since_start())}")

    async def stop(self) -> None:
        """Stop the bot as Ctrl-C does, and wait for it to go.

        One that does not go is ended all the same, with whatever it started, so that no run leaves a bot
        behind, and is a fault. So is one that had already gone, or that ends by anything but the Ctrl-C.
        """
        if self._process is None:
            return
        process, self._process = self._process, None
        record = self._discord.record
        if process.returncode is not None:
            record.fault(f"The bot had stopped by itself ({process.returncode})")
            return
        self._starts[-1].told_to_stop = self._log_size()
        process.send_signal(signal.SIGINT)
        try:
            await asyncio.wait_for(process.wait(), SECONDS_TO_STOP)
        except TimeoutError:
            record.fault(f"The bot had not stopped {SECONDS_TO_STOP} seconds after it was told to, and was ended")
            os.killpg(process.pid, signal.SIGKILL)
            await process.wait()
        else:
            if process.returncode != -signal.SIGINT:
                record.fault(f"The bot did not stop cleanly: it ended with {process.returncode}")
        record.write("bot stopped", code=process.returncode)

    async def restart(self) -> int:
        """Stop the bot, then start it again on what it left. Returns what `start` does."""
        await self.stop()
        return await self.start()

    def log_since_start(self) -> list[str]:
        """What the bot has printed since it last started, line by line. A line still being written is left out."""
        return self._log(self._starts[-1].begins if self._starts else 0, None)

    def problems(self) -> list[str]:
        """Every warning, error, traceback and guard's line the bot has printed, over all its starts, but those
        that say nothing is wrong: discord.py's two warnings about voice, and the traceback a stop leaves."""
        found: list[str] = []
        ends = [start.begins for start in self._starts[1:]]
        # Nothing has been printed by a bot that has not been started.
        for start, end in zip(self._starts, [*ends, None], strict=False):
            stop = start.told_to_stop
            found += _problems(self._log(start.begins, end if stop is None else stop), stopping=False)
            if stop is not None:
                found += _problems(self._log(stop, end), stopping=True)
        return found

    def _environment(self) -> dict[str, str]:
        """The host's environment, with the run's own settings in place of the bot's real ones. The `.env` file
        beside the real bot is not read at all."""
        return {
            **os.environ,
            "BOT_TOKEN": self._discord.token,
            "DB_PATH": "bot.db",
            "SCHEDULER_DB_PATH": "",
            "PYTHON_DOTENV_DISABLED": "1",
            "PYTHONPATH": str(self._folder.bot / "src"),
            "TMPDIR": str(self._folder.temporary),
            "E2E_DISCORD": self._discord.address,
            "E2E_TIMES": str(self._folder.inkscape_times),
            "E2E_DRAWINGS": str(self._folder.drawings),
        }

    def _log_size(self) -> int:
        return self._folder.host_log.stat().st_size if self._folder.host_log.exists() else 0

    def _log(self, begins: int, ends: int | None) -> list[str]:
        if not self._folder.host_log.exists():
            return []
        with self._folder.host_log.open("rb") as log:
            log.seek(begins)
            held = log.read() if ends is None else log.read(ends - begins)
        whole, _newline, _unfinished = held.rpartition(b"\n")
        return whole.decode(errors="replace").splitlines()


def _last(lines: list[str]) -> str:
    return "\n".join(lines[-15:]) or "it printed nothing"


def _entries(lines: list[str]) -> list[list[str]]:
    """*lines* parted into what was said at once: a log entry with its traceback, a guard's line, or something
    Python printed by itself.

    A traceback goes with the line above it only where that line calls for one: a logged error or warning, or
    Python's own word of an exception. Under anything else, a guard's line and the two expected warnings
    included, it stands alone, so that neither can hide the other.
    """
    entries: list[list[str]] = []
    awaits_traceback = False
    above = ""
    for line in lines:
        logged = _ENTRY.match(line)
        if logged or line.startswith(GUARD) or _PRINTED.match(line) or not entries:
            entries.append([line])
            awaits_traceback = (
                logged[1] in WRONG_LEVELS and logged[2] not in EXPECTED_WARNINGS if logged
                else line.startswith("Exception ")
            )
        elif line == _TRACEBACK and not awaits_traceback and above not in _CHAINS:
            entries.append([line])
        else:
            entries[-1].append(line)
            awaits_traceback = awaits_traceback and line != _TRACEBACK
        above = line or above
    return entries


def _problems(lines: list[str], *, stopping: bool) -> list[str]:
    """The problems among *lines*. While the bot is *stopping*, one traceback is none: that of the Ctrl-C that
    stopped it."""
    found = []
    forgiven = not stopping
    for entry in _entries(lines):
        logged = _ENTRY.match(entry[0])
        if logged is not None:
            wrong = logged[1] in WRONG_LEVELS and logged[2] not in EXPECTED_WARNINGS
        elif not forgiven and entry[0] == _TRACEBACK and entry[-1] == "KeyboardInterrupt":
            forgiven, wrong = True, False
        else:
            wrong = True
        if wrong:
            found.append("\n".join(entry))
    return found
