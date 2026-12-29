"""A command, button or form that fails tells its member and the log channel (issue #156).

discord.py's own handlers log a traceback and do nothing else, so a failure reached the league
as "The application did not respond". `report_failure` is what the tree, every view and every
modal call instead.
"""
from __future__ import annotations

import logging
import sqlite3
from unittest.mock import AsyncMock, MagicMock

import aiohttp
import discord
import pytest
from discord import app_commands

from leaguebot.framework.utils.interaction_errors import (
    describe,
    describe_form,
    failure_reply,
    report_failure,
)

COMMAND_REPLY = failure_reply("`/season approve`")

USER = 4242


def _interaction(*, done: bool = False, command_name: str | None = "season approve"):
    interaction = MagicMock()
    interaction.user.id = USER
    interaction.user.display_name = "Alex"
    interaction.response.is_done = MagicMock(return_value=done)
    interaction.response.send_message = AsyncMock()
    interaction.followup.send = AsyncMock()
    interaction.client.output_router.post_log = AsyncMock()
    interaction.client.output_router.log_destination = AsyncMock(return_value=99)
    if command_name is None:
        interaction.command = None
    else:
        interaction.command.qualified_name = command_name
    return interaction


def _invoke_error(original: Exception) -> app_commands.CommandInvokeError:
    command = MagicMock()
    command.name = "approve"
    return app_commands.CommandInvokeError(command, original)


# ── The reply ─────────────────────────────────────────────────────────────


async def test_a_failure_tells_the_member_alone():
    interaction = _interaction()

    await report_failure(interaction, KeyError("x"), what="`/season approve`")

    interaction.response.send_message.assert_awaited_once_with(COMMAND_REPLY, ephemeral=True)
    interaction.followup.send.assert_not_awaited()


async def test_a_failure_after_the_reply_began_follows_up():
    """A command that deferred has spent its response; only a follow-up reaches the member."""
    interaction = _interaction(done=True)

    await report_failure(interaction, KeyError("x"), what="`/season approve`")

    interaction.followup.send.assert_awaited_once_with(COMMAND_REPLY, ephemeral=True)
    interaction.response.send_message.assert_not_awaited()


def test_the_reply_names_what_failed_and_no_exception():
    """A generic "something went wrong" will not do [COR-FLT-001, COR-FLT-004]: the reply names the
    command and the kind of fault, and promises nothing it cannot keep."""
    reply = failure_reply("`/season approve`")
    assert reply.startswith("❌ `/season approve` stopped on a fault in the bot")
    assert "not on anything you entered" in reply
    assert "partly done" in reply
    assert "Error" not in reply
    assert "something went wrong" not in reply.lower()
    assert "nothing was changed" not in reply.lower()


def test_the_reply_opens_its_sentence_with_a_capital():
    assert failure_reply("the “Approve” button").startswith("❌ The “Approve” button stopped")


# ── The log channel and the host's log ────────────────────────────────────


async def test_a_failure_is_written_to_the_log_channel():
    interaction = _interaction()

    await report_failure(interaction, _invoke_error(KeyError("x")), what="`/season approve`")

    interaction.client.output_router.post_log.assert_awaited_once()
    line = interaction.client.output_router.post_log.await_args.args[0]
    assert "`/season approve`" in line
    assert f"<@{USER}>" in line
    assert "the bot hit an internal fault" in line  # unwrapped from CommandInvokeError
    assert "KeyError" not in line
    assert "CommandInvokeError" not in line
    assert "Traceback" not in line


async def test_a_failure_names_the_member_by_display_name_and_mention():
    """As every line in the log channel does: the name for the reader, the mention for the
    account it was."""
    interaction = _interaction()
    interaction.user.display_name = "Alex"

    await report_failure(interaction, KeyError("x"), what="`/season approve`")

    interaction.client.output_router.post_log.assert_awaited_once_with(
        f"❌ `/season approve` failed for `Alex` (<@{USER}>) — the bot hit an internal fault. "
        "The details are in the host's log."
    )


async def test_a_failure_names_a_member_without_a_display_name_by_mention_alone():
    interaction = _interaction()
    interaction.user.display_name = None

    await report_failure(interaction, KeyError("x"), what="`/season approve`")

    interaction.client.output_router.post_log.assert_awaited_once_with(
        f"❌ `/season approve` failed for <@{USER}> — the bot hit an internal fault. "
        "The details are in the host's log."
    )


async def test_a_failure_still_reaches_the_host_log_with_its_traceback(caplog):
    interaction = _interaction()
    error = KeyError("x")

    with caplog.at_level(logging.ERROR, logger="leaguebot.framework.utils.interaction_errors"):
        await report_failure(interaction, _invoke_error(error), what="`/season approve`")

    records = [r for r in caplog.records if r.exc_info]
    assert len(records) == 1
    assert records[0].exc_info[1] is error


async def test_a_reply_that_cannot_be_sent_still_writes_the_log_channel():
    """The token may have expired; the league's record must not depend on it."""
    interaction = _interaction()
    interaction.response.send_message.side_effect = discord.HTTPException(
        MagicMock(status=404, reason="Not Found"), "Unknown interaction"
    )

    await report_failure(interaction, KeyError("x"), what="`/season approve`")

    interaction.client.output_router.post_log.assert_awaited_once()


async def test_a_log_channel_that_cannot_be_written_still_replies():
    """The fault may be the database the log channel is read from."""
    interaction = _interaction()
    interaction.client.output_router.post_log.side_effect = RuntimeError("database is locked")

    await report_failure(interaction, KeyError("x"), what="`/season approve`")

    interaction.response.send_message.assert_awaited_once_with(COMMAND_REPLY, ephemeral=True)


async def test_a_client_without_a_router_is_only_replied_to():
    """With nothing to write the log channel through, the host's log alone holds the fault, and
    the reply names it."""
    interaction = _interaction()
    interaction.client = object()

    await report_failure(interaction, KeyError("x"), what="`/season approve`")

    interaction.response.send_message.assert_awaited_once_with(
        failure_reply("`/season approve`", recorded="the bot host's log"), ephemeral=True
    )


@pytest.mark.parametrize(
    "destination",
    [
        pytest.param({"return_value": None}, id="no log channel is set"),
        pytest.param(
            {"side_effect": sqlite3.OperationalError("database is locked")},
            id="the log channel cannot be read",
        ),
    ],
)
async def test_a_failure_with_no_log_channel_to_record_it_names_the_host_s_log(destination):
    """A command fails while the bot serves no server, or while its database cannot say which the
    log channel is. The member is not sent to a channel that may hold nothing: the reply names the
    bot host's log, which always holds the fault."""
    interaction = _interaction()
    interaction.client.output_router.log_destination = AsyncMock(**destination)

    await report_failure(interaction, KeyError("x"), what="`/season approve`")

    interaction.response.send_message.assert_awaited_once()
    reply = interaction.response.send_message.await_args.args[0]
    assert reply.endswith("The fault is recorded in the bot host's log.")
    assert "log channel" not in reply


# ── Naming what failed ────────────────────────────────────────────────────


def test_a_command_is_named_by_its_full_name():
    assert describe(_interaction(command_name="test-mode roster remove")) == (
        "`/test-mode roster remove`"
    )


def test_a_button_is_named_by_its_label():
    item = MagicMock(label="Approve")
    assert describe(_interaction(), item) == "the “Approve” button"


def test_a_menu_is_named_by_its_placeholder():
    item = MagicMock(label=None, placeholder="Choose a team")
    assert describe(_interaction(), item) == "the “Choose a team” menu"


def test_an_unlabelled_control_is_named_by_its_custom_id():
    item = MagicMock(label=None, placeholder=None, custom_id="rsvp:12:accept")
    assert describe(_interaction(), item) == "the `rsvp:12:accept` control"


def test_an_interaction_with_no_command_is_still_named():
    assert describe(_interaction(command_name=None)) == "an interaction"


def test_a_form_is_named_by_its_title():
    assert describe_form(MagicMock(title="Edit round")) == "the “Edit round” form"
    assert describe_form(object()) == "the `object` form"


# ── The command tree ──────────────────────────────────────────────────────


def _tree():
    from leaguebot.__main__ import create_bot

    return create_bot().tree


async def test_a_failed_command_tells_the_member_and_the_log_channel():
    interaction = _interaction()
    interaction.command._has_any_error_handlers = MagicMock(return_value=False)

    await _tree().on_error(interaction, _invoke_error(KeyError("x")))

    interaction.response.send_message.assert_awaited_once_with(COMMAND_REPLY, ephemeral=True)
    line = interaction.client.output_router.post_log.await_args.args[0]
    assert line.startswith("❌ `/season approve` failed")


async def test_a_command_with_its_own_error_handler_is_left_alone():
    interaction = _interaction()
    interaction.command._has_any_error_handlers = MagicMock(return_value=True)

    await _tree().on_error(interaction, _invoke_error(KeyError("x")))

    interaction.response.send_message.assert_not_awaited()
    interaction.client.output_router.post_log.assert_not_awaited()


async def test_a_failure_before_any_command_was_found_is_still_answered():
    interaction = _interaction(command_name=None)

    await _tree().on_error(interaction, app_commands.AppCommandError("tree"))

    interaction.response.send_message.assert_awaited_once_with(

        failure_reply("an interaction"), ephemeral=True

    )


# ── Buttons, menus and forms ──────────────────────────────────────────────


async def test_a_failed_button_tells_the_member_and_the_log_channel():
    from leaguebot.framework.utils.league_server import LeagueView

    view = LeagueView()
    button = discord.ui.Button(label="Approve")
    interaction = _interaction()

    await view.on_error(interaction, KeyError("x"), button)

    interaction.response.send_message.assert_awaited_once_with(

        failure_reply("the “Approve” button"), ephemeral=True

    )
    line = interaction.client.output_router.post_log.await_args.args[0]
    assert line.startswith("❌ the “Approve” button failed")
    assert "the bot hit an internal fault" in line
    assert "KeyError" not in line


async def test_a_failed_form_tells_the_member_and_the_log_channel():
    from leaguebot.framework.utils.league_server import LeagueModal

    class _Form(LeagueModal, title="Edit round"):
        pass

    interaction = _interaction(done=True)

    await _Form().on_error(interaction, ValueError("x"))

    interaction.followup.send.assert_awaited_once_with(

        failure_reply("the “Edit round” form"), ephemeral=True

    )
    line = interaction.client.output_router.post_log.await_args.args[0]
    assert line.startswith("❌ the “Edit round” form failed")
    assert "the bot hit an internal fault" in line
    assert "ValueError" not in line


# ── Discord events ────────────────────────────────────────────────────────

#: The log channel's line for a Discord event whose listener raised: the failure line's shape,
#: with no member to name.
EVENT_LINE = (
    "❌ The bot's handling of the Discord event `on_message` failed — the bot hit an internal fault. "
    "The details are in the host's log."
)


def _raising(error: Exception):
    async def listener(*_args: object) -> None:
        raise error

    return listener


def _handler_records(caplog) -> list[logging.LogRecord]:
    return [
        record
        for record in caplog.records
        if record.name == "leaguebot.framework.utils.league_server" and record.exc_info
    ]


async def test_a_failed_event_goes_to_the_host_log_and_the_log_channel(caplog):
    """A listener that raises reaches the one error handler for Discord events, which the
    builder attaches to the bot [ARC-ERR-005]: the full error goes to the host's log, and one
    line, naming the event and the kind of fault, to the log channel."""
    from leaguebot.__main__ import create_bot

    bot = create_bot()
    bot.output_router = MagicMock(post_log=AsyncMock())
    error = KeyError("x")

    with caplog.at_level(logging.ERROR, logger="leaguebot.framework.utils.league_server"):
        await bot._run_event(_raising(error), "on_message", MagicMock())

    bot.output_router.post_log.assert_awaited_once_with(EVENT_LINE)
    records = _handler_records(caplog)
    assert [record.exc_info[1] for record in records] == [error]
    assert "on_message" in records[0].getMessage()


@pytest.mark.parametrize("log_channel", ["refuses", "not built"])
async def test_the_event_error_handler_never_raises(log_channel, caplog):
    """The handler is itself a failure path: where the line cannot be recorded, whether the
    log channel's writer raises or the bot has none yet, the error still reaches the host's
    log and nothing is raised from the handler."""
    from leaguebot.__main__ import create_bot

    bot = create_bot()
    if log_channel == "refuses":
        bot.output_router = MagicMock(
            post_log=AsyncMock(side_effect=sqlite3.OperationalError("database is locked"))
        )
    error = KeyError("x")

    with caplog.at_level(logging.ERROR, logger="leaguebot.framework.utils.league_server"):
        await bot._run_event(_raising(error), "on_member_remove", MagicMock())

    records = _handler_records(caplog)
    assert records, "the error never reached the host's log through the handler"
    assert records[0].exc_info[1] is error


# ── Timed jobs and background work (#453) ─────────────────────────────────


def test_a_job_failure_line_names_the_job_and_the_kind_of_fault():
    """A timed job or background task that fails has no member to name: its line names the job
    and the kind of fault, as the event line does, and says the detail is in the host's log.
    Never the exception's message. A job with a key names it after the kind, labelled as a key
    and outside the code span."""
    from leaguebot.framework.utils.interaction_errors import job_failure_line

    line = job_failure_line("log line retry", KeyError("secret detail"))

    assert line == (
        "❌ The bot's timed job `log line retry` failed — the bot hit an internal fault. "
        "The details are in the host's log."
    )
    assert "secret detail" not in line

    keyed = job_failure_line("rsvp_notice", KeyError("secret detail"), key=12)

    assert keyed == (
        "❌ The bot's timed job `rsvp_notice` (key 12) failed — the bot hit an internal fault. "
        "The details are in the host's log."
    )


# ── A command that undoes itself says what became of the change (#442) ────


async def test_report_failure_states_the_outcome_in_place_of_partly_done():
    """A command that undoes itself on failure does not say it may have been partly done: it
    says what became of the change, and what to do next. The rest of the reply is kept."""
    interaction = _interaction()
    outcome = (
        "The module is still off. Run `/module enable weather` again once the fault is cleared."
    )

    await report_failure(
        interaction, KeyError("x"), what="`/module enable weather`", outcome=outcome
    )

    reply = interaction.response.send_message.await_args.args[0]
    assert reply == (
        "❌ `/module enable weather` stopped on a fault in the bot, not on anything you "
        f"entered, and did not finish. {outcome} The fault is recorded in the log channel."
    )
    assert "partly done" not in reply


# ── The plain kind of fault, for an amendment's reply (#442) ──────────────

#: The kind of fault a dropped connection or a timeout is.
UNREACHED = "Discord could not be reached or did not answer"
NOT_YET_NAMED = pytest.mark.xfail(
    strict=True, reason="#1178: a dropped connection still reads as an internal fault"
)


@pytest.mark.parametrize(
    "error, kind",
    [
        (sqlite3.OperationalError("database is locked"), "the bot could not read or write its database"),
        (
            discord.HTTPException(MagicMock(status=503, reason="Service Unavailable"), "busy"),
            "Discord refused or failed a request from the bot",
        ),
        pytest.param(
            aiohttp.ServerDisconnectedError(), UNREACHED, marks=NOT_YET_NAMED, id="disconnected"
        ),
        pytest.param(
            aiohttp.ClientConnectionError("Cannot connect to host"), UNREACHED,
            marks=NOT_YET_NAMED, id="not connected",
        ),
        pytest.param(
            ConnectionResetError(104, "Connection reset by peer"), UNREACHED,
            marks=NOT_YET_NAMED, id="connection reset",
        ),
        pytest.param(TimeoutError(), UNREACHED, marks=NOT_YET_NAMED, id="timed out"),
        pytest.param(
            FileNotFoundError(2, "No such file or directory", "calendar.png"),
            "the bot hit an internal fault", id="a file of the host's",
        ),
        (RuntimeError("no such thing"), "the bot hit an internal fault"),
    ],
)
def test_describe_fault_names_the_kind_in_plain_words(error, kind):
    """Never the exception: a league manager is told what kind of fault it was, in words."""
    from leaguebot.framework.utils.interaction_errors import describe_fault

    assert describe_fault(error) == kind


def test_a_fault_in_the_bot_is_worded_as_the_bot_s_with_its_detail_in_the_host_s_log():
    """The words every picture's remedy opens with where the fault is the bot's, not the league's."""
    from leaguebot.framework.utils.interaction_errors import BOT_FAULT

    assert BOT_FAULT == "the fault is in the bot, and its detail is in the host's log"
