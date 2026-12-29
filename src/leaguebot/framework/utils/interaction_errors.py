"""What the bot does when a command, button or form fails.

discord.py's own handlers log a traceback to the host and do nothing else, so a failure
would reach the league as Discord's "The application did not respond", or as a "thinking"
indicator that quietly expires. `report_failure` is what `LeagueCommandTree`, `LeagueView`
and `LeagueModal` call instead. It does three things, each independent of the others:

- **The host's log keeps the traceback**, exactly as the library logs it.
- **The member is told, seen by them alone**, what did not finish and that the fault is the
  bot's rather than anything they entered. The reply names no exception: a Python type name
  tells a league manager nothing. It says the command may have been partly done, because
  nothing is rolled back and "nothing was changed" would be a promise the bot cannot keep.
  Naming the command and the kind of fault is what keeps it clear of a generic
  "something went wrong" [COR-FLT-001, COR-FLT-004]. It ends by saying where the fault is
  recorded, as `where_recorded` finds it: the log channel, or the bot host's log where there is
  none or which it is cannot be read [COR-FLT-014].
- **The log channel gets one line** naming the member, what failed and the exception's type,
  so the league holds something to report. The member is named as every line in the channel
  names them, by display name and mention (`interaction_member`, from
  `framework/utils/member_names.py`, a leaf module `log_lines` could not stand in for without a
  cycle), and by mention alone where they have no display name. No traceback: the channel is for people.

**The handler never raises.** It runs where the failure already happened: the interaction's
token may have expired, or the fault may be the database `post_log` reads its channel from.
`where_recorded` answers whatever that read does, and the reply and the log line are each
attempted on their own, a failure of either being logged and leaving the other to go ahead.

**Two kinds of caller.** Almost every failure reaches this through the base classes: the
command lets the error propagate, and one failure makes one line. A command, button or form
calls it directly only to say more than the base classes can — to add context to `what` ("the
import into configuration Standard"), or to state `outcome`, what became of a change the command
undid itself ("The module is still off." in place of "It may have been partly done"). Having
called it, the command returns without raising again, so that one failure still makes one line.
That catch-all is a form of the first place [ARC-ERR-015].

Refusals are *not* failures, and they never reach this. A command that refuses answers the
member itself, through `refuse` in `framework/utils/log_lines.py`, rather than raising
`app_commands.CheckFailure`, so everything that arrives here is a real fault.

`describe_fault` names the kind of fault in plain words, for the lines that may: the factory
reset's closing line naming what stopped its Discord clean-up, and the change queue's stop
notice and failed Retry line naming what stopped a job.

Autocomplete does not reach this either. `CommandTree._call` logs an autocomplete failure
and returns before any `on_error` runs; see `framework/utils/log_filters.py`.
"""

from __future__ import annotations

import logging
import sqlite3
from typing import Any, Protocol

import aiohttp
import discord
from discord import app_commands

from leaguebot.framework.db.database import AUTOCOMPLETE_TIMEOUT_SECONDS
from leaguebot.framework.models.recovery import RoundsFailed
from leaguebot.framework.utils.member_names import interaction_member

log = logging.getLogger(__name__)

#: What the member who ran a failed command, button or form is told; `{what}` is `describe`'s,
#: `{outcome}` what became of the change, and `{recorded}` where the fault was recorded.
FAILURE_REPLY = (
    "❌ {what} stopped on a fault in the bot, not on anything you entered, and did not "
    "finish. {outcome} The fault is recorded in {recorded}."
)
#: The outcome of a failure the command did not undo.
PARTLY_DONE = "It may have been partly done — check before running it again."
#: The two places a fault is recorded, as a reply names them.
IN_LOG_CHANNEL = "the log channel"
IN_HOST_LOG = "the bot host's log"


#: What an upload that fails at Discord's end raises: a refusal, or a fault on the connection (a
#: timeout among them), which the post handles as a refusal. A picture file that cannot be opened
#: is kept out of the handlers that catch them, so that it is not blamed on Discord.
UPLOAD_FAULTS = (discord.HTTPException, aiohttp.ClientError, OSError)


class _LogDestination(Protocol):
    """The log writer, as far as `where_recorded` asks it: a helper may not import a service."""

    async def log_destination(self, *, timeout: float | None = None) -> int | None:
        """The log channel's id, or None while there is none."""
        ...


def failure_reply(
    what: str, outcome: str | None = None, *, recorded: str = IN_LOG_CHANNEL
) -> str:
    """The reply for *what*, its first letter raised to open the sentence.

    *outcome*, where given, replaces `PARTLY_DONE`: a command that undid itself says what
    became of the change, and what to do next, rather than that it may have been partly done.
    *recorded* names where the fault was recorded, the log channel unless a command fails before
    there is one.
    """
    return FAILURE_REPLY.format(
        what=what[:1].upper() + what[1:], outcome=outcome or PARTLY_DONE, recorded=recorded
    )


def failure_line(
    what: str, named: str, error: BaseException, *, kind: str | None = None
) -> str:
    """The log channel's line for *what* failing for *named* with *error*; *what* is used as given.

    The line of a failure with a member to name: `report_failure` writes it, and so does the
    change queue for a change that faults. A Discord event's has none, and is formed by
    `event_failure_line`. The kind of fault is `describe_fault`'s plain words, never the error's type
    or message, or *kind* where given: for a fault that is no exception of Discord's or the bot's
    own, but the bot's words for what failed.
    """
    return (
        f"❌ {what} failed for {named} — {kind.rstrip('.') if kind else describe_fault(error)}. "
        f"The details are in the host's log."
    )


def event_failure_line(event: str, error: BaseException) -> str:
    """The log channel's line for the Discord event *event* whose handling failed with *error*.

    The failure line's shape, with no member to name: an event has none. The kind of fault is
    `describe_fault`'s plain words, never the error's type or message.
    """
    return (
        f"❌ The bot's handling of the Discord event `{event}` failed — "
        f"{describe_fault(error)}. The details are in the host's log."
    )


def job_failure_line(job: str, error: BaseException, *, key: int | str | None = None) -> str:
    """The log channel's line for the timed job or background task *job* that failed with *error*.

    The failure line's shape, with no member to name: a job has none. *job* is the kind of the job
    or the name of the work; *key*, where the job has one, follows it labelled as a key, outside
    the code span (`rsvp_notice` (key 12)). Timed jobs and the bot's own background work read
    alike, as "timed job". The kind of fault is `describe_fault`'s plain words, never the error's
    type or message.
    """
    named = f"`{job}`" if key is None else f"`{job}` (key {key})"
    return (
        f"❌ The bot's timed job {named} failed — "
        f"{describe_fault(error)}. The details are in the host's log."
    )


def start_up_failure_line(step: str, error: BaseException) -> str:
    """The log channel's line for the start-up step *step* (named as it signed up, or what the
    start-up ran if it has no name of its own) that failed with *error*.

    The failure line's shape, as `event_failure_line` has it: what failed, the kind of fault in
    `describe_fault`'s plain words, and that the detail is in the host's log. Where *error* says which rounds the step failed for
    (`RoundsFailed`), the line names them, in core's form, joined with commas and "and"; a step
    that failed as a whole names none.
    """
    rounds = list(error.rounds_called) if isinstance(error, RoundsFailed) else []
    named = ""
    if rounds:
        joined = rounds[0] if len(rounds) == 1 else f"{', '.join(rounds[:-1])} and {rounds[-1]}"
        named = f" for {joined}"
    return (
        f"❌ The bot's start-up step `{step}` failed{named} — "
        f"{describe_fault(error)}. The details are in the host's log."
    )


#: How a fault in the bot is worded where a picture's line says what puts it right: that the
#: fault is the bot's, and that its detail is in the host's log, which `describe_fault`'s kind
#: words never carry.
BOT_FAULT = "the fault is in the bot, and its detail is in the host's log"


def describe_fault(error: BaseException) -> str:
    """The kind of fault *error* is, in plain words, never the exception itself.

    A dropped connection or a timeout is Discord not being reached. No other `OSError` is, as it
    can be a fault of the host's own files.

    It does not follow a cause, so an error that gathers several faults reads as an internal
    fault."""
    if isinstance(error, app_commands.CommandInvokeError):
        error = error.original
    if isinstance(error, sqlite3.Error):
        return "the bot could not read or write its database"
    if isinstance(error, discord.HTTPException):
        return "Discord refused or failed a request from the bot"
    if isinstance(error, (aiohttp.ClientError, ConnectionError, TimeoutError)):
        return "Discord could not be reached or did not answer"
    return "the bot hit an internal fault"


def describe(interaction: discord.Interaction, item: Any = None) -> str:
    """Name what failed as the log channel should read it.

    A slash command by its full name, a button or menu by its label, a form by its title.
    """
    if item is not None:
        label = getattr(item, "label", None)
        if label:
            return f"the “{label}” button"
        placeholder = getattr(item, "placeholder", None)
        if placeholder:
            return f"the “{placeholder}” menu"
        return f"the `{getattr(item, 'custom_id', None) or type(item).__name__}` control"
    command = getattr(interaction, "command", None)
    if command is not None:
        return f"`/{command.qualified_name}`"
    return "an interaction"


def describe_form(modal: Any) -> str:
    """Name a form by its title, or by its class where it has none."""
    title = getattr(modal, "title", None)
    return f"the “{title}” form" if title else f"the `{type(modal).__name__}` form"


def control_named(interaction: discord.Interaction) -> str:
    """The control pressed as the log channel names it: a button's label, a menu's placeholder, or
    the control's id where the message shows neither."""
    custom_id = str(dict(interaction.data or {}).get("custom_id", ""))
    message = interaction.message
    for row in () if message is None else message.components:
        for component in getattr(row, "children", ()):
            if getattr(component, "custom_id", None) != custom_id:
                continue
            name = getattr(component, "label", None) or getattr(component, "placeholder", None)
            if name:
                return str(name)
    return custom_id


async def where_recorded(router: _LogDestination | None) -> str:
    """Where a failure is recorded, for the reply that tells of it: `IN_LOG_CHANNEL` where
    *router*, the log writer, names a log channel, and `IN_HOST_LOG` where it names none, where
    there is no log writer, or where the read raises [COR-FLT-013, COR-FLT-014].

    The read is made before the reply, so it waits `AUTOCOMPLETE_TIMEOUT_SECONDS` at most for a
    locked database: an unanswered interaction has three seconds. It never raises, and the error
    of a read that does goes to the host's log, which holds the fault itself either way.
    """
    if router is None:
        return IN_HOST_LOG
    try:
        channel = await router.log_destination(timeout=AUTOCOMPLETE_TIMEOUT_SECONDS)
    except Exception as exc:  # noqa: BLE001 — a reply is owed whatever the read does
        log.error("could not read where the log goes: %s", exc, exc_info=True)
        return IN_HOST_LOG
    return IN_HOST_LOG if channel is None else IN_LOG_CHANNEL


async def report_failure(
    interaction: discord.Interaction,
    error: BaseException,
    *,
    what: str,
    outcome: str | None = None,
) -> None:
    """Tell the host, the member and the log channel that *what* failed with *error*.

    *outcome*, where given, is what became of the change, in place of "It may have been partly
    done". A command that calls this itself, to add context to *what* or to state *outcome*,
    returns without raising again (see the module docstring). The reply names where the fault
    is recorded as `where_recorded` finds it, read before the reply is sent.
    """
    if isinstance(error, app_commands.CommandInvokeError):
        error = error.original
    user_id = getattr(interaction.user, "id", None)
    log.error("%s failed for user %s", what, user_id, exc_info=error)

    router = getattr(interaction.client, "output_router", None)
    reply = failure_reply(what, outcome, recorded=await where_recorded(router))
    try:
        if interaction.response.is_done():
            await interaction.followup.send(reply, ephemeral=True)
        else:
            await interaction.response.send_message(reply, ephemeral=True)
    except Exception as exc:  # noqa: BLE001 — the handler must never raise
        log.error("could not tell user %s that %s failed: %s", user_id, what, exc, exc_info=True)

    if router is None:
        return
    try:
        await router.post_log(failure_line(what, interaction_member(interaction), error))
    except Exception as exc:  # noqa: BLE001 — the handler must never raise
        log.error("could not record in the log channel that %s failed: %s", what, exc, exc_info=True)
