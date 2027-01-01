"""The one place a failure is sorted: which of the five kinds it is, its words and what fixes it
(#1206). It lies in `utils/` because the helpers that report a failure name its kind too
(`interaction_errors.describe_fault`), so that there is one set of words.

A failure raised by a job from another error (`StepFailedOnDiscord`) is sorted by that error, and
reads as that error does. Where the channel a job acts on is known (`Where`), a missing permission
is named from what Discord has already told the bot.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass

import aiohttp
import discord
from discord import app_commands

from leaguebot.framework.models.change import GuildUnavailable, StepFailedOnDiscord
from leaguebot.framework.models.fault import Fault, FaultKind, LeagueToFix, NoLongerNeeded
from leaguebot.framework.models.refusal import Refused

#: The words for a failure whose own text is not for a league to read.
DATABASE_WORDS = "the bot could not read or write its database"
DISCORD_WORDS = "Discord refused or failed a request from the bot"
UNREACHED_WORDS = "Discord could not be reached or did not answer"
BOT_FAULT_WORDS = "the bot hit an internal fault"

#: Discord's codes for a refusal the league can lift: missing access, and missing permissions.
_NOT_GRANTED = frozenset({50001, 50013})
#: Discord's code for a request too large, as an attachment can make it.
_TOO_LARGE = 40005
#: Discord's codes for a thing that is no longer there, and what it is.
_GONE = {10003: "channel", 10011: "role"}
#: Discord's codes for a message it calls malformed: an empty one, and an invalid form body.
_MALFORMED = frozenset({50006, 50035})


@dataclass(frozen=True)
class Where:
    """The channel a job acts on, and the permissions the bot needs there, as discord.py names
    them (`send_messages`)."""

    channel: discord.abc.GuildChannel | discord.Thread
    needs: tuple[str, ...] = ()


def plain_words(error: BaseException) -> str:
    """The words for *error* where its own text is not shown, never the exception itself.

    A dropped connection or a timeout is Discord not being reached. No other `OSError` is, as it
    can be a fault of the host's own files. It does not follow a cause, so an error that gathers
    several faults reads as an internal fault."""
    if isinstance(error, sqlite3.Error):
        return DATABASE_WORDS
    if isinstance(error, discord.HTTPException):
        return DISCORD_WORDS
    if isinstance(error, (aiohttp.ClientError, ConnectionError, TimeoutError)):
        return UNREACHED_WORDS
    return BOT_FAULT_WORDS


class FaultSorter:
    """Sorts a failure into its kind; see the module."""

    def sort(self, error: BaseException, where: Where | None = None) -> Fault:
        """The kind of *error*, its words and what fixes it. *where* is the channel the job that
        raised it acts on, where that is known."""
        if isinstance(error, app_commands.CommandInvokeError):
            error = error.original
        if isinstance(error, StepFailedOnDiscord):
            cause = error.__cause__
            if cause is None:
                return Fault(FaultKind.LEAGUE_TO_FIX, error.reason)
            return self.sort(cause, where)
        if isinstance(error, Refused):
            return Fault(FaultKind.NOT_ALLOWED, str(error))
        if isinstance(error, NoLongerNeeded):
            return Fault(FaultKind.NO_LONGER_NEEDED, str(error))
        if isinstance(error, LeagueToFix):
            return Fault(FaultKind.LEAGUE_TO_FIX, str(error), error.fix)
        if isinstance(error, discord.HTTPException):
            return self._refused_by_discord(error, where)
        words = plain_words(error)
        if isinstance(error, sqlite3.OperationalError) and (
            "locked" in str(error) or "busy" in str(error)
        ):
            return Fault(FaultKind.TEMPORARY, words)
        if isinstance(error, GuildUnavailable):
            return Fault(FaultKind.TEMPORARY, UNREACHED_WORDS)
        if words == UNREACHED_WORDS:
            return Fault(FaultKind.TEMPORARY, words)
        return Fault(FaultKind.BOT_FAULT, words)

    def lacking(self, where: Where) -> Fault | None:
        """The fault of the permissions the bot lacks in the channel of *where*, as Discord has
        already told it; None where it lacks none."""
        granted = where.channel.permissions_for(where.channel.guild.me)
        if all(getattr(granted, need) for need in where.needs):
            return None
        return self._not_granted(where)

    def picture_alone(self, error: discord.HTTPException, where: Where) -> str | None:
        """Why Discord refused a picture, where the same post without it could go through: it is
        too large, or the bot may post in the channel of *where* and not attach files there. None
        where the refusal is not the picture's own."""
        if error.status == 413 or error.code == _TOO_LARGE:
            return "it is too large for Discord"
        if error.code in _NOT_GRANTED:
            granted = where.channel.permissions_for(where.channel.guild.me)
            if not granted.attach_files and all(getattr(granted, need) for need in where.needs):
                return f"the bot lacks Attach Files in {where.channel.mention}"
        return None

    def _refused_by_discord(
        self, error: discord.HTTPException, where: Where | None
    ) -> Fault:
        if error.code in _NOT_GRANTED:
            return self._not_granted(where)
        gone = _GONE.get(error.code)
        if gone is not None:
            return Fault(
                FaultKind.LEAGUE_TO_FIX,
                f"a {gone} the bot needs is no longer on the server",
                f"point the bot at a {gone} that is on the server",
            )
        if error.code in _MALFORMED:
            return Fault(FaultKind.BOT_FAULT, DISCORD_WORDS)
        return Fault(FaultKind.TEMPORARY, DISCORD_WORDS)

    @staticmethod
    def _not_granted(where: Where | None) -> Fault:
        """The fault of a missing permission or access, naming each permission the bot lacks in
        the channel of *where*, where the channel is known and one is lacking."""
        missing: list[str] = []
        if where is not None:
            granted = where.channel.permissions_for(where.channel.guild.me)
            missing = [
                need.replace("_", " ").title()
                for need in where.needs if not getattr(granted, need)
            ]
        if where is None or not missing:
            return Fault(
                FaultKind.LEAGUE_TO_FIX, DISCORD_WORDS,
                "give the bot the permission or access it is missing",
            )
        named = " and ".join(
            part for part in (", ".join(missing[:-1]), missing[-1]) if part
        )
        return Fault(
            FaultKind.LEAGUE_TO_FIX,
            f"the bot lacks {named} in {where.channel.mention}",
            f"give the bot {named} in {where.channel.mention}",
        )
