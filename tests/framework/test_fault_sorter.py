"""The one place a failure is sorted: which of five kinds it is, its words and what fixes it (#1206).

What happens after a failure depends on its kind alone, never on what ran into it, so each row of
the five kinds is pinned here. What the queue then does with each kind is in `test_tries.py` and the
queue's own tests.
"""
from __future__ import annotations

import sqlite3
from typing import Any
from unittest.mock import MagicMock

import aiohttp
import discord
import pytest

from leaguebot.framework.models.change import GuildUnavailable, StepFailedOnDiscord
from leaguebot.framework.models.refusal import Refused
from leaguebot.framework.services.queue.change_types import ChangeRefused
from tests.support.change_queue import http_error

_NO_SORTER = "#1206: failures are not yet sorted into five kinds"

DATABASE = "the bot could not read or write its database"
REFUSED_BY_DISCORD = "Discord refused or failed a request from the bot"
UNREACHED = "Discord could not be reached or did not answer"
BOT_FAULT = "the bot hit an internal fault"

#: The channel a post goes to, and what the bot needs there.
CALENDAR = 601
NEEDS = ("view_channel", "send_messages")


def _sorted(error: BaseException, where: Any = None) -> Any:
    from leaguebot.framework.utils.fault_sorter import FaultSorter

    return FaultSorter().sort(error, where)


def _caused(reason: str, cause: BaseException) -> StepFailedOnDiscord:
    """A job's failure raised from *cause*, as a posting job raises it."""
    stop = StepFailedOnDiscord(reason)
    stop.__cause__ = cause
    return stop


def _calendar_channel(**granted: bool) -> Any:
    """The calendar's channel, in which Discord has told the bot it holds *granted* alone."""
    channel = MagicMock(spec=discord.TextChannel)
    channel.id = CALENDAR
    channel.mention = f"<#{CALENDAR}>"
    channel.permissions_for.return_value = discord.Permissions(**granted)
    return channel


@pytest.mark.xfail(strict=True, reason=_NO_SORTER)
@pytest.mark.parametrize("error, kind, words", [
    pytest.param(Refused("⛔ Only a league manager may do that."), "NOT_ALLOWED",
                 "⛔ Only a league manager may do that.", id="refused"),
    pytest.param(StepFailedOnDiscord("the signup channel is not on the server"), "LEAGUE_TO_FIX",
                 "the signup channel is not on the server", id="a job's own reason, with no cause"),
    pytest.param(ChangeRefused("the forecast channel is missing"), "LEAGUE_TO_FIX",
                 "the forecast channel is missing", id="a bot change its check refuses"),
    pytest.param(http_error(discord.Forbidden, status=403, text="Missing Permissions", code=50013),
                 "LEAGUE_TO_FIX", REFUSED_BY_DISCORD, id="a missing permission, channel not known"),
    pytest.param(http_error(discord.Forbidden, status=403, text="Missing Access", code=50001),
                 "LEAGUE_TO_FIX", REFUSED_BY_DISCORD, id="missing access, channel not known"),
    pytest.param(http_error(discord.DiscordServerError, status=503, text="Unavailable"),
                 "TEMPORARY", REFUSED_BY_DISCORD, id="Discord down"),
    pytest.param(http_error(status=429, text="Too Many Requests"), "TEMPORARY",
                 REFUSED_BY_DISCORD, id="too many requests"),
    pytest.param(http_error(discord.Forbidden, status=403, text="Cannot send messages to this user",
                            code=50007), "TEMPORARY", REFUSED_BY_DISCORD,
                 id="a refusal for any other reason"),
    pytest.param(aiohttp.ServerDisconnectedError(), "TEMPORARY", UNREACHED, id="disconnected"),
    pytest.param(ConnectionResetError(104, "Connection reset by peer"), "TEMPORARY", UNREACHED,
                 id="connection reset"),
    pytest.param(TimeoutError(), "TEMPORARY", UNREACHED, id="timed out"),
    pytest.param(sqlite3.OperationalError("database is locked"), "TEMPORARY", DATABASE,
                 id="a locked database"),
    pytest.param(sqlite3.IntegrityError("NOT NULL constraint failed"), "BOT_FAULT", DATABASE,
                 id="any other fault of the database"),
    pytest.param(http_error(status=400, text="Invalid Form Body", code=50035), "BOT_FAULT",
                 REFUSED_BY_DISCORD, id="a message Discord calls malformed"),
    pytest.param(RuntimeError("boom"), "BOT_FAULT", BOT_FAULT, id="a bug"),
    pytest.param(FileNotFoundError(2, "No such file or directory", "calendar.png"), "BOT_FAULT",
                 BOT_FAULT, id="a file of the host's"),
])
def test_a_failure_is_sorted_into_its_kind_with_the_words_to_show(error, kind, words):
    """Each failure falls into one of the five kinds, and carries the words a league reads."""
    fault = _sorted(error)

    assert (fault.kind.name, fault.words) == (kind, words)


@pytest.mark.xfail(strict=True, reason=_NO_SORTER)
@pytest.mark.parametrize("code, named", [
    pytest.param(10003, "channel", id="a channel that is gone"),
    pytest.param(10011, "role", id="a role that is gone"),
])
def test_a_channel_or_role_that_is_gone_is_the_league_s_to_fix_and_is_named_as_such(code, named):
    """Discord does not know the channel or the role: the league must put it right, and the words
    say which of the two is gone."""
    fault = _sorted(http_error(discord.NotFound, status=404, text="Unknown", code=code))

    assert fault.kind.name == "LEAGUE_TO_FIX"
    assert named in fault.words.lower()
    assert fault.fix


@pytest.mark.xfail(strict=True, reason=_NO_SORTER)
def test_a_server_not_loaded_yet_is_temporary():
    """The bot has just connected and Discord has not yet sent it the server: it waits."""
    assert _sorted(GuildUnavailable("the league's server is not in the cache")).kind.name == "TEMPORARY"


@pytest.mark.xfail(strict=True, reason=_NO_SORTER)
def test_a_job_may_say_itself_that_it_is_no_longer_needed_or_what_the_league_must_fix():
    """A job raises that it is no longer needed, or that the league must fix something, giving the
    words and what fixes it: both are kept as given."""
    from leaguebot.framework.models.fault import LeagueToFix, NoLongerNeeded

    gone = _sorted(NoLongerNeeded("the round was cancelled"))
    unset = _sorted(LeagueToFix("no forecast channel is set",
                                fix="set one with `/division weather-channel`"))

    assert (gone.kind.name, gone.words) == ("NO_LONGER_NEEDED", "the round was cancelled")
    assert (unset.kind.name, unset.words, unset.fix) == (
        "LEAGUE_TO_FIX", "no forecast channel is set", "set one with `/division weather-channel`",
    )


@pytest.mark.xfail(strict=True, reason=_NO_SORTER)
@pytest.mark.parametrize("cause, kind", [
    pytest.param(http_error(discord.DiscordServerError, status=503, text="Unavailable"),
                 "TEMPORARY", id="Discord down"),
    pytest.param(http_error(discord.Forbidden, status=403, text="Missing Permissions", code=50013),
                 "LEAGUE_TO_FIX", id="a missing permission"),
    pytest.param(RuntimeError("boom"), "BOT_FAULT", id="a bug"),
])
def test_a_job_s_failure_raised_from_another_error_is_sorted_by_that_error(cause, kind):
    """A posting job fails on an error beneath it: the kind is that error's, not the league's to fix
    as a job's own reason is."""
    assert _sorted(_caused("the calendar could not be posted", cause)).kind.name == kind


@pytest.mark.xfail(strict=True, reason=_NO_SORTER)
@pytest.mark.parametrize("granted, missing, held", [
    pytest.param({"view_channel": True}, ["Send Messages"], ["View Channel"], id="one missing"),
    pytest.param({}, ["View Channel", "Send Messages"], [], id="both missing"),
])
@pytest.mark.parametrize("wrapped", [
    pytest.param(False, id="as Discord raised it"),
    pytest.param(True, id="beneath a job's failure"),
])
def test_a_missing_permission_is_named_with_its_channel_where_the_channel_is_known(
    granted, missing, held, wrapped,
):
    """Discord refuses a post in the calendar's channel, where the bot needs View Channel and Send
    Messages. The words name the channel and each permission the bot lacks there, and none it has;
    what fixes it names the permission too."""
    from leaguebot.framework.utils.fault_sorter import Where

    error: BaseException = http_error(
        discord.Forbidden, status=403, text="Missing Permissions", code=50013)
    if wrapped:
        error = _caused("the calendar could not be posted", error)

    fault = _sorted(error, Where(_calendar_channel(**granted), needs=NEEDS))

    assert fault.kind.name == "LEAGUE_TO_FIX"
    assert f"<#{CALENDAR}>" in fault.words
    assert all(name in fault.words and name in fault.fix for name in missing)
    assert not any(name in fault.words for name in held)


@pytest.mark.xfail(strict=True, reason=_NO_SORTER)
@pytest.mark.parametrize("error", [
    pytest.param(RuntimeError("raw detail"), id="a bug"),
    pytest.param(sqlite3.IntegrityError("raw detail"), id="the database"),
    pytest.param(aiohttp.ClientConnectionError("raw detail"), id="the connection"),
    pytest.param(http_error(discord.Forbidden, status=403, text="raw detail", code=50013),
                 id="a missing permission"),
    pytest.param(http_error(discord.NotFound, status=404, text="raw detail", code=10003),
                 id="a channel that is gone"),
    pytest.param(http_error(status=400, text="raw detail", code=50035), id="malformed"),
    pytest.param(GuildUnavailable("raw detail"), id="the server not loaded"),
])
def test_neither_the_words_nor_the_fix_give_the_exception_s_name_or_message(error):
    """A league reads what went wrong in plain words: never the exception's type, its message or
    Discord's numbers for it [COR-QUE-073]."""
    fault = _sorted(error)
    shown = f"{fault.words} {fault.fix or ''}"

    for raw in ("raw detail", type(error).__name__, "error code", "403", "404", "50013", "50035"):
        assert raw not in shown


@pytest.mark.xfail(strict=True, reason=_NO_SORTER)
def test_a_database_another_save_holds_is_temporary(tmp_path):
    """One connection holds the database's write lock and another asks for it: the error SQLite
    itself raises is sorted as temporary."""
    path = tmp_path / "held.db"
    holder = sqlite3.connect(path, isolation_level=None)
    asker = sqlite3.connect(path, isolation_level=None, timeout=0)
    try:
        holder.execute("BEGIN IMMEDIATE")
        with pytest.raises(sqlite3.OperationalError) as held:
            asker.execute("BEGIN IMMEDIATE")
    finally:
        asker.close()
        holder.close()

    assert _sorted(held.value).kind.name == "TEMPORARY"
