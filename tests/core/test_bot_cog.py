"""Core server configuration — `/bot init` and the four settings beside it.

Four properties are pinned here, each of which a plausible tidy-up would undo.

**The four setting commands are not bound to the interaction channel.** The tier guards
admit a command only in the configured interaction channel and only to a holder of one of
the league's two roles. These commands exist to repair those very settings, so guarding them
would lock a league out of the failure they are for — a deleted interaction channel, or an
admin role removed from the server, would be unrecoverable short of wiping the
configuration. The tests below invoke them from the wrong channel, by a user holding no
role, and require them to work anyway.

**Each writes exactly one column.** `save_server_config` once carried a whole `ServerConfig`
into an upsert, which is how `/bot init force:True` came to switch test mode off: the model
it was handed had never read the stored row, so `test_mode_active` defaulted to False and
overwrote a live setting. The setters write a single column so no such carry-over is
possible.

**`/bot init` runs once.** A second run is refused rather than overwriting, which is what
makes the clobber above unreachable rather than merely corrected.

**Each is audited as well as logged** (issue #371). The log line is all these once wrote, which
left the database no record of who changed who may command and govern the bot, nor of what the
setting had been. The audit keeps the value each command replaced.

**The four settings are core's `Setting`s on the change queue** (#283, S13a): the command answers
with the queue's acknowledgement, and the queue writes the value, its audit entry and its line in
one save, stamped with the queue's clock. The tests of them run the bot the entry point builds,
with the real queue and "now" pinned, and run the queue.

**`/bot init` is a change on the queue too** (#283, S13d): its claim, its four settings and its audit
entry are one save, a fault in it ends the change without stopping the queue, and its line is
written to the log channel it has just set. Its refusals on another server, and while a factory
reset is cleaning up, stay in the host's log alone, made before the queue is asked.
"""
from __future__ import annotations

import json
import logging
import os
import re
from datetime import datetime, timezone
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import aiosqlite
import discord
import pytest

from leaguebot.core.cogs.bot_cog import BotCog
from leaguebot.framework.db.database import get_connection, run_migrations
from leaguebot.core.services.settings.config_service import ConfigService
from tests.support.channel_faults import answer_attachments, league_server, server_holding
from tests.support.channel_uses import sign_up_channel_uses_read, sign_up_setting_channels_read
from tests.support.division_roles import held_by_an_ended_season
from tests.support.undecorate import undecorate

SERVER_ID = 4242

#: The configured interaction channel and role. Every setting-command test below deliberately
#: acts from somewhere else, to prove the guard is absent.
CONFIGURED_CHANNEL = 111
CONFIGURED_ROLE = 222
CONFIGURED_LOG = 333
CONFIGURED_ADMIN_ROLE = 444

#: "Now", as the change queue's clock gives it to the tests that run it.
NOW = datetime(2026, 10, 22, 12, 0, tzinfo=timezone.utc)

#: The queue's acknowledgement of `/bot init`, before anything is claimed.
_INIT_ACKNOWLEDGED = (
    "⏳ Saving the bot configuration. This message will be updated when it is done; if it takes "
    "longer, the log channel will say so."
)

#: `/bot init`'s reply once the queue has run it, for the four settings `_ask_init` gives.
_INIT_SAVED = (
    "✅ Bot configuration saved!\n"
    "**League admin role**: <@&444>\n"
    "**Manager role**: <@&222>\n"
    "**Interaction channel**: <#111>\n"
    "**Log channel**: <#{log}>"
)

#: What `/bot init` and `/bot factory-reset` add to their reply when they leave the test-mode flag
#: on: the `/driver` and `/signup` commands are swapped at a restart alone after either (#600, D9).
_DRIVER_RESTART = (
    "The `/driver` and `/signup` commands will show correctly once the bot is restarted; then "
    "reload Discord (Ctrl+R on desktop) before using them."
)

#: `/bot init` refused on a server already configured, word for word.
_ALREADY_CONFIGURED = (
    "⚠️ This server is already configured, and `/bot init` runs once.\n"
    "To change a setting use `/bot log-channel`, `/bot interaction-channel`, "
    "`/bot manager-role` and `/bot admin-role`.\n"
    "To move the league to another server, use `/bot pack` first."
)

#: `/bot init` refused because another server holds the league, word for word.
_ANOTHER_SERVER = (
    "⛔ This bot already serves the league on another server. One bot serves one league."
)


def _unwrap(cmd):
    """Strip `bot_setup_only` and return the command body.

    Unwrapping cannot by itself notice a guard being changed — it would simply strip the new
    layer instead — so the tier these commands sit at, and their exemption from the
    interaction channel, are pinned separately below.
    """
    return undecorate(cmd)


async def _make_db(tmp_path) -> str:
    db_path = os.path.join(str(tmp_path), "test.db")
    await run_migrations(db_path)
    return db_path


async def _seed_config(db_path: str, *, test_mode: int = 1) -> None:
    """A fully configured server, with test mode and both module flags on.

    They are on so that a command writing more than its own column shows up as a change to
    one of them.
    """
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO server_configs (server_id, manager_role_id, "
            "interaction_channel_id, log_channel_id, league_admin_role_id, "
            "test_mode_active, weather_module_enabled, signup_module_enabled) "
            "VALUES (?, ?, ?, ?, ?, ?, 1, 1)",
            (SERVER_ID, CONFIGURED_ROLE, CONFIGURED_CHANNEL, CONFIGURED_LOG,
             CONFIGURED_ADMIN_ROLE, test_mode),
        )
        await db.commit()


async def _row(db_path: str) -> dict:
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT * FROM server_configs WHERE server_id = ?", (SERVER_ID,)
        )
        row = await cursor.fetchone()
    return dict(row) if row is not None else {}


async def _audit_rows(db_path: str) -> list[dict]:
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT actor_id, division_id, change_type, old_value, new_value, timestamp "
            "FROM audit_entries"
        )
        return [dict(r) for r in await cursor.fetchall()]


def _bot(db_path: str) -> MagicMock:
    bot = MagicMock()
    # The two channel settings check the channel is not already doing another job, which
    # reads the database directly rather than through a service.
    bot.db_path = db_path
    bot.config_service = ConfigService(db_path)
    bot.change_queue.wait_out_the_hold = AsyncMock(return_value=False)
    bot.output_router.post_log = AsyncMock()
    # Not standing still for a restore: a bare mock's `active` is truthy, and every press the
    # panels' own check admits would be refused as though one were staged.
    bot.standstill.active = False
    return bot


def _interaction(*, channel_id: int = 999) -> MagicMock:
    """An interaction from the *wrong* channel by default, by a user holding no role."""
    interaction = MagicMock()
    interaction.guild_id = SERVER_ID
    interaction.channel_id = channel_id
    interaction.user = MagicMock(spec=discord.Member)
    interaction.user.id = 7
    interaction.user.display_name = "admin"
    interaction.user.roles = []
    interaction.response.send_message = AsyncMock()
    interaction.response.defer = AsyncMock()
    # Answered once replied to or deferred, as Discord's is: a bare mock would say it always
    # was, and a refusal or a failure would answer by the wrong route.
    interaction.response.is_done = MagicMock(
        side_effect=lambda: bool(
            interaction.response.send_message.await_count
            or interaction.response.defer.await_count
        )
    )
    return interaction


def _channel(channel_id: int) -> MagicMock:
    channel = MagicMock()
    channel.id = channel_id
    channel.mention = f"<#{channel_id}>"
    return channel


def _role(role_id: int) -> MagicMock:
    role = MagicMock()
    role.id = role_id
    role.name = "Stewards"
    role.mention = f"<@&{role_id}>"
    return role


def _refusable(bot: MagicMock, interaction: MagicMock, command: str) -> MagicMock:
    """*interaction* as `/<command>` from the bot, answering as Discord's does (#482).

    Its client is the bot, whose log channel a refusal is recorded in, and its response knows
    whether it has been used, so that a refusal answers by `response` or `followup` as the
    command left it.
    """
    state = {"done": False}

    async def _answer(*_args, **_kwargs):
        state["done"] = True

    interaction.client = bot
    interaction.command.qualified_name = command
    interaction.response.is_done = MagicMock(side_effect=lambda: state["done"])
    interaction.response.send_message = AsyncMock(side_effect=_answer)
    interaction.response.defer = AsyncMock(side_effect=_answer)
    interaction.followup.send = AsyncMock()
    return interaction


#: The marks a reply opens with, which a refusal's log line leaves out of its reason.
_REPLY_MARKS = ("❌", "⛔", "⚠️", "⚠", "ℹ️", "ℹ", "⏳")


def _reason(reply: str) -> str:
    """The reason a refusal's log line gives: the reply's first line, without its mark."""
    first = reply.strip().splitlines()[0].strip()
    for mark in _REPLY_MARKS:
        if first.startswith(mark):
            return first[len(mark):].lstrip(chr(0xFE0F)).strip()
    return first


def _log_lines(bot: MagicMock) -> list[str]:
    """Every line written to the league's log channel."""
    return [str(call.args[0]) for call in bot.output_router.post_log.await_args_list]


# ── /bot init runs once ───────────────────────────────────────────────────


async def _ask_init(
    cog, interaction, *, admin_name: str = "Stewards", interaction_channel: int = CONFIGURED_CHANNEL,
    log_channel: int = CONFIGURED_LOG,
) -> None:
    """Run `/bot init` through *interaction* with the configured manager role and league admin
    role (the latter named *admin_name*), *interaction_channel* and *log_channel*."""
    admin_role = _role(CONFIGURED_ADMIN_ROLE)
    admin_role.name = admin_name
    await _unwrap(cog.handle_bot_init)(
        cog, interaction, _role(CONFIGURED_ROLE), admin_role, _channel(interaction_channel),
        _channel(log_channel),
    )


def _init_line(*, admin_name: str = "Stewards", named: str = None, log_channel: int = CONFIGURED_LOG,
               interaction_channel: int = CONFIGURED_CHANNEL) -> str:
    """`/bot init`'s success line as the log channel takes it, each setting named in words
    (#803), the mentions wrapped."""
    return (
        f"{named or _NAMED} | /bot init | Success\n"
        f"  league admin role: {admin_name} (`<@&{CONFIGURED_ADMIN_ROLE}>`)\n"
        f"  manager role: Stewards (`<@&{CONFIGURED_ROLE}>`)\n"
        f"  interaction channel: <#{interaction_channel}>\n"
        f"  log channel: <#{log_channel}>"
    )


async def test_bot_init_configures_an_unconfigured_server(tmp_path):
    """No server is claimed yet. An administrator runs `/bot init` with the manager role, the
    league admin role, the interaction channel and the log channel. They are answered at once with
    the queue's acknowledgement, and nothing is claimed until the queue runs the change; then the
    server is the league's, holding the four settings."""
    from tests.support.change_queue import acknowledgement, run_queue

    db_path = await _make_db(tmp_path)
    bot = await _queued_bot(db_path)
    cog = BotCog(bot)
    interaction = _asking(bot, "bot init")

    await _ask_init(cog, interaction)

    assert acknowledgement(interaction).startswith(_INIT_ACKNOWLEDGED)
    assert await bot.config_service.get_league_server_id() is None
    await run_queue(bot)

    assert await bot.config_service.get_league_server_id() == SERVER_ID
    row = await _row(db_path)
    assert row["manager_role_id"] == CONFIGURED_ROLE
    assert row["league_admin_role_id"] == CONFIGURED_ADMIN_ROLE
    assert row["interaction_channel_id"] == CONFIGURED_CHANNEL
    assert row["log_channel_id"] == CONFIGURED_LOG


async def test_bot_init_is_audited_with_the_four_settings(tmp_path):
    """Issue #371. Nothing stood before the claim, so every value it replaced is null. The entry
    is stamped with the queue's clock, never the host's."""
    from tests.support.change_queue import run_queue

    db_path = await _make_db(tmp_path)
    bot = await _queued_bot(db_path)
    cog = BotCog(bot)

    await _ask_init(cog, _asking(bot, "bot init"))
    await run_queue(bot)

    (row,) = await _audit_rows(db_path)
    assert row["change_type"] == "BOT_INITIALISED"
    assert row["actor_id"] == 7
    assert row["division_id"] is None
    new = {
        "server_id": SERVER_ID,
        "manager_role_id": CONFIGURED_ROLE,
        "league_admin_role_id": CONFIGURED_ADMIN_ROLE,
        "interaction_channel_id": CONFIGURED_CHANNEL,
        "log_channel_id": CONFIGURED_LOG,
    }
    assert json.loads(row["new_value"]) == new
    assert json.loads(row["old_value"]) == dict.fromkeys(new)
    assert row["timestamp"] == NOW.isoformat()


@pytest.mark.parametrize(
    "lineup,denied,refusals",
    [
        pytest.param(
            True, {CONFIGURED_CHANNEL: ("attach_files",)},
            [(CONFIGURED_CHANNEL, "bot command channel", "Attach Files")],
            id="command-channel-without-attach-files",
        ),
        pytest.param(
            False, {CONFIGURED_LOG: ("send_messages",)},
            [(CONFIGURED_LOG, "bot log channel", "Send Messages")],
            id="log-channel-without-send-messages",
        ),
        pytest.param(
            True, {CONFIGURED_CHANNEL: ("attach_files",), CONFIGURED_LOG: ("send_messages",)},
            [
                (CONFIGURED_CHANNEL, "bot command channel", "Attach Files"),
                (CONFIGURED_LOG, "bot log channel", "Send Messages"),
            ],
            id="both",
        ),
    ],
)
async def test_bot_init_refuses_a_channel_the_bot_cannot_use_and_claims_nothing(
    tmp_path, lineup, denied, refusals
):
    """Core spec, Setting the bot up: `/bot init` judges the interaction channel (View Channel,
    Send Messages, and Attach Files where a lineup or calendar picture is on) and the log channel
    (View Channel, Send Messages) when asked. No server is claimed; an administrator runs
    `/bot init` for command channel 111 and log channel 333. Where a lineup picture is on and the
    bot is denied Attach Files in 111, or is denied Send Messages in 333, or both, they are refused
    at the ask, each channel the bot cannot use named on its own line, the command channel first,
    word for word. Nothing is asked of the queue and no server is claimed."""
    from tests.support.change_queue import change_rows

    db_path = await _make_db(tmp_path)
    bot = await _queued_bot(db_path)
    answer_attachments(bot.image_drawing, *(("lineup",) if lineup else ()))
    cog = BotCog(bot)
    interaction = _asking(bot, "bot init")
    interaction.guild = server_holding(unusable=denied)

    await _ask_init(cog, interaction)

    assert _said(interaction) == [
        "\n".join(_cannot_use(channel_id, use, missing) for channel_id, use, missing in refusals)
    ]
    assert await change_rows(db_path) == []
    assert await bot.config_service.get_league_server_id() is None
    assert await _audit_rows(db_path) == []


@pytest.mark.parametrize(
    "when,meanwhile",
    [
        pytest.param("claim", "unusable", id="unusable"),
        pytest.param("claim", "deleted", id="deleted"),
        pytest.param("claim", "both", id="both-as-it-claims"),
        pytest.param("ask", "both", id="both-when-asked"),
    ],
)
async def test_bot_init_is_refused_as_it_claims_where_a_channel_can_no_longer_be_used(
    tmp_path, caplog, when, meanwhile
):
    """Core spec, Setting the bot up: `/bot init` judges its two channels again as it claims the
    server, and its refusal goes to the bot host's log alone. No server is claimed; an
    administrator runs `/bot init` for command channel 111 and log channel 333 on a server whose
    every channel the bot can use, and is acknowledged. Before the queue runs the claim, the bot
    is denied Send Messages in 333 (*unusable*), or 333 is deleted (*deleted*), with no picture
    on; or, with a lineup picture on, the bot is denied Attach Files in 111 and Send Messages in
    333 (*both-as-it-claims*). The claim is refused: the member's reply becomes the refusal,
    naming what the bot lacks or that 333 is no longer on the server, word for word, one channel
    to a line and the command channel first; no server is claimed, nothing is audited, no line
    goes to any channel, there being no league log channel yet, and the bot host's log records
    the refusal with every line's reason, the command channel's first, joined by "; ". Where both
    channels are already unusable when `/bot init` is asked (*both-when-asked*), it is refused
    there with the same reply and the host's log records the same two reasons."""
    from tests.support.change_queue import acknowledgement, queued_log_lines, run_queue

    caplog.set_level(logging.INFO, logger="leaguebot")
    db_path = await _make_db(tmp_path)
    bot = await _queued_bot(db_path)
    both = {CONFIGURED_CHANNEL: ("attach_files",), CONFIGURED_LOG: ("send_messages",)}
    answer_attachments(bot.image_drawing, *(("lineup",) if meanwhile == "both" else ()))
    league_server(bot, unusable=both if when == "ask" else {})
    cog = BotCog(bot)
    interaction = _asking(bot, "bot init")
    interaction.guild = server_holding(unusable=both if when == "ask" else {})

    await _ask_init(cog, interaction)
    if when == "claim":
        assert acknowledgement(interaction).startswith(_INIT_ACKNOWLEDGED)
    if meanwhile == "unusable":
        league_server(bot, unusable={CONFIGURED_LOG: ("send_messages",)})
        refused = _cannot_use(CONFIGURED_LOG, "bot log channel", "Send Messages")
    elif meanwhile == "deleted":
        league_server(bot, gone=(CONFIGURED_LOG,))
        refused = f"❌ <#{CONFIGURED_LOG}> is no longer on the server. Nothing was changed."
    else:
        league_server(bot, unusable=both)
        refused = "\n".join([
            _cannot_use(CONFIGURED_CHANNEL, "bot command channel", "Attach Files"),
            _cannot_use(CONFIGURED_LOG, "bot log channel", "Send Messages"),
        ])
    await run_queue(bot)

    assert _said(interaction)[-1] == refused
    assert await bot.config_service.get_league_server_id() is None
    assert await _audit_rows(db_path) == []
    assert all(not channel.sent for channel in bot.test_channels.values())
    assert await queued_log_lines(db_path) == []
    recorder = (
        "leaguebot.core.cogs.bot_cog" if when == "ask"
        else "leaguebot.core.services.settings.bot_init_change"
    )
    reasons = "; ".join(_reason(line) for line in refused.splitlines())
    assert any(
        record.name == recorder and record.getMessage().endswith(f": {reasons}")
        for record in caplog.records
    ), [record.getMessage() for record in caplog.records]


@pytest.mark.parametrize("command", ["bot interaction-channel", "bot init"])
async def test_a_command_channel_lacking_attach_files_is_accepted_where_no_picture_is_on(
    tmp_path, command
):
    """Core spec, Channels: Attach Files is needed only where the league's picture choices could
    post a picture to the channel. No lineup or calendar picture is on, and the bot holds every
    permission but Attach Files in the channel chosen as the command channel. The league's server
    is set up and an administrator runs `/bot interaction-channel` for 556; or no server is
    claimed and an administrator runs `/bot init` for command channel 111 and log channel 333.
    Neither is refused: `/bot interaction-channel` sets 556 and answers that it did, and
    `/bot init` claims the server with 111 as its command channel."""
    from tests.support.change_queue import run_queue

    db_path = await _make_db(tmp_path)
    if command == "bot init":
        channel_id = CONFIGURED_CHANNEL
    else:
        await _seed_config(db_path)
        channel_id = 556
    bot = await _queued_bot(db_path)
    answer_attachments(bot.image_drawing)
    denied = {channel_id: ("attach_files",)}
    league_server(bot, unusable=denied)
    cog = BotCog(bot)
    interaction = _asking(bot, command)
    interaction.guild = server_holding(unusable=denied)

    if command == "bot init":
        await _ask_init(cog, interaction)
    else:
        await _unwrap(cog.handle_interaction_channel)(cog, interaction, _channel(channel_id))
    await run_queue(bot)

    if command == "bot init":
        assert await bot.config_service.get_league_server_id() == SERVER_ID
    else:
        assert _said(interaction)[-1] == f"✅ **Interaction channel** set to <#{channel_id}>."
    assert (await _row(db_path))["interaction_channel_id"] == channel_id


async def _init_configured(tmp_path) -> tuple[Any, MagicMock]:
    """Run a first `/bot init` through the queue with the four configured settings, the league
    admin role named "League Admins": the bot and the interaction."""
    from tests.support.change_queue import run_queue

    db_path = await _make_db(tmp_path)
    bot = await _queued_bot(db_path)
    cog = BotCog(bot)
    interaction = _asking(bot, "bot init")

    await _ask_init(cog, interaction, admin_name="League Admins")
    await run_queue(bot)
    return bot, interaction


async def test_bot_init_s_line_names_the_league_admin_role(tmp_path):
    """The line lists all four settings it saved, the league admin role among them (#482), and is
    written to the log channel `/bot init` has just set, so that it is told about itself."""
    bot, _interaction_ = await _init_configured(tmp_path)

    assert _delivered(bot, CONFIGURED_LOG) == [_init_line(admin_name="League Admins")]


async def test_bot_init_s_reply_names_the_league_admin_role(tmp_path):
    """The queue's acknowledgement is updated, once the change has run, to today's confirmation,
    which lists the league admin role beside the other three settings (#482, F3)."""
    _bot_, interaction = await _init_configured(tmp_path)

    assert _said(interaction)[-1] == _INIT_SAVED.format(log=CONFIGURED_LOG)


async def test_bot_init_is_refused_while_a_factory_reset_is_cleaning_up(tmp_path, caplog):
    """A new `/bot init` would claim the server while the last reset is still deleting the bot's
    messages and roles there (#482, F4). It is refused, with a reply to run it again once the
    clean-up has finished. No server is claimed, so there is no log channel to record it in:
    the refusal goes to the host's log alone.
    """
    import asyncio

    caplog.set_level(logging.INFO, logger="leaguebot.core.cogs.bot_cog")
    db_path = await _make_db(tmp_path)
    bot = _bot(db_path)
    cog = BotCog(bot)
    cog._clean_up = asyncio.get_running_loop().create_future()
    interaction = _refusable(bot, _interaction(), "bot init")

    try:
        await _unwrap(cog.handle_bot_init)(
            cog, interaction, _role(900), _role(903), _channel(901), _channel(902)
        )
    finally:
        cog._clean_up.cancel()

    reply = interaction.response.send_message.call_args.args[0]
    assert "clean" in reply.lower() and "again" in reply.lower()
    assert await bot.config_service.get_league_server_id() is None
    assert await _audit_rows(db_path) == []
    bot.output_router.post_log.assert_not_awaited()
    assert any(
        record.name == "leaguebot.core.cogs.bot_cog"
        and record.levelno >= logging.INFO
        and "bot init" in record.getMessage()
        and re.search(r"(?<!\d)7(?!\d)", record.getMessage())
        for record in caplog.records
    ), [record.getMessage() for record in caplog.records]


@pytest.mark.parametrize("channels", ["usable", "unusable"])
async def test_bot_init_refuses_a_second_run_and_names_the_four_commands(tmp_path, channels):
    """The league's server is set up; an administrator runs `/bot init` again, for channels 901
    and 902, which the bot can use, or (*unusable*) in both of which it is denied Send Messages,
    a lineup picture being on. They are refused, in today's words, at the ask: `/bot init` runs
    once, and on a configured server judges no channel, so the refusal is the same whatever the
    channels. Nothing is asked of the queue, and nothing is written."""
    from tests.support.change_queue import change_rows

    db_path = await _make_db(tmp_path)
    await _seed_config(db_path)
    bot = await _queued_bot(db_path)
    cog = BotCog(bot)
    interaction = _asking(bot, "bot init")
    if channels == "unusable":
        answer_attachments(bot.image_drawing, "lineup")
        denied = {901: ("send_messages",), 902: ("send_messages",)}
        interaction.guild = server_holding(unusable=denied)
        league_server(bot, unusable=denied)

    await _unwrap(cog.handle_bot_init)(
        cog, interaction, _role(900), _role(903), _channel(901), _channel(902)
    )

    reply = interaction.response.send_message.call_args.args[0]
    assert reply == _ALREADY_CONFIGURED

    row = await _row(db_path)
    assert row["manager_role_id"] == CONFIGURED_ROLE
    assert row["league_admin_role_id"] == CONFIGURED_ADMIN_ROLE
    assert row["interaction_channel_id"] == CONFIGURED_CHANNEL
    assert row["log_channel_id"] == CONFIGURED_LOG
    assert await _audit_rows(db_path) == []
    assert await change_rows(db_path) == []


async def test_a_second_bot_init_does_not_switch_test_mode_off(tmp_path):
    """The regression this change exists to make unreachable.

    `/bot init force:True` built a `ServerConfig` without reading the stored row, so
    `test_mode_active` defaulted to False and the upsert wrote it — leaving test mode off
    with the test drivers still seated, and nothing said so.
    """
    from tests.support.change_queue import run_queue

    db_path = await _make_db(tmp_path)
    await _seed_config(db_path, test_mode=1)
    bot = await _queued_bot(db_path)
    cog = BotCog(bot)

    await _unwrap(cog.handle_bot_init)(
        cog, _asking(bot, "bot init"), _role(900), _role(903), _channel(901), _channel(902)
    )
    await run_queue(bot)

    assert (await _row(db_path))["test_mode_active"] == 1


async def test_bot_init_on_a_second_server_is_refused_and_writes_nothing(tmp_path):
    """Issue #244: one bot serves one league."""
    db_path = await _make_db(tmp_path)
    await _seed_config(db_path)
    bot = _bot(db_path)
    cog = BotCog(bot)
    interaction = _interaction()
    interaction.guild_id = SERVER_ID + 1

    await _unwrap(cog.handle_bot_init)(
        cog, interaction, _role(900), _role(903), _channel(901), _channel(902)
    )

    reply = interaction.response.send_message.call_args.args[0]
    assert "another server" in reply
    async with get_connection(db_path) as db:
        rows = await (await db.execute("SELECT server_id FROM server_configs")).fetchall()
    assert [r["server_id"] for r in rows] == [SERVER_ID]
    assert await _audit_rows(db_path) == []


async def test_a_pack_frees_the_server_for_another(tmp_path):
    """The claim is the configuration row's `server_id`, and `/bot pack` clears it (#247).

    The league's server is set up, test mode and both module flags on, and a league admin packs
    it, running `/bot pack` and pressing "📦 Pack" on its panel. An administrator on another server then runs `/bot init`, with log channel 555 and
    interaction channel 556, and the queue runs it. The other server is the league's now, holding
    the four settings it gave, and test mode and the module flags are carried over. One
    `BOT_INITIALISED` entry records the claim as replacing nothing, the pack having cleared all
    five. The line is delivered to the new log channel, nothing is left waiting with no channel to
    go to, and the queue is not stopped. Test mode being on, the reply ends saying the `/driver`
    and `/signup` commands will show correctly once the bot is restarted (#600, D9)."""
    from tests.support.change_queue import queued_log_lines, run_queue, stopped_job

    db_path = await _make_db(tmp_path)
    await _seed_config(db_path)
    packing = _packing_bot(db_path)
    packer = BotCog(packing)
    await _pack(
        packer, _refusable(packing, _interaction(channel_id=CONFIGURED_CHANNEL), "bot pack")
    )
    bot = await _queued_bot(db_path)
    cog = BotCog(bot)
    interaction = _asking(bot, "bot init")
    interaction.guild_id = SERVER_ID + 1

    await _ask_init(cog, interaction, interaction_channel=556, log_channel=555)
    await run_queue(bot)

    assert await bot.config_service.get_league_server_id() == SERVER_ID + 1
    async with get_connection(db_path) as db:
        [row] = [dict(r) for r in await (await db.execute("SELECT * FROM server_configs")).fetchall()]
    assert (row["manager_role_id"], row["league_admin_role_id"]) == (
        CONFIGURED_ROLE, CONFIGURED_ADMIN_ROLE)
    assert (row["interaction_channel_id"], row["log_channel_id"]) == (556, 555)
    assert (row["test_mode_active"], row["weather_module_enabled"],
            row["signup_module_enabled"]) == (1, 1, 1)
    [entry] = [r for r in await _audit_rows(db_path) if r["change_type"] == "BOT_INITIALISED"]
    assert json.loads(entry["new_value"])["server_id"] == SERVER_ID + 1
    assert json.loads(entry["old_value"]) == dict.fromkeys(json.loads(entry["new_value"]))
    assert _delivered(bot, 555) == [_init_line(interaction_channel=556, log_channel=555)]
    assert _said(interaction)[-1] == (
        _INIT_SAVED.format(log=555).replace("<#111>", "<#556>") + "\n" + _DRIVER_RESTART
    )
    assert await queued_log_lines(db_path) == []
    assert await stopped_job(db_path) is None


async def test_a_lost_race_to_another_server_names_the_other_server(tmp_path, caplog):
    """No server is claimed yet. An administrator on the league's server runs `/bot init`, and a
    member on another server ("rival", id 8) runs it too before the queue has run the first. The
    queue runs both, in the order asked. The first claims the league; the second is answered that
    another server holds it, in today's words, and is recorded in the host's log alone, naming the
    command and the member: the league's log channel takes the first's success line and nothing of
    the second's. Nothing of the second is written, and the queue is not stopped."""
    from tests.support.change_queue import queued_log_lines, run_queue, stopped_job

    caplog.set_level(logging.INFO, logger="leaguebot")
    db_path = await _make_db(tmp_path)
    bot = await _queued_bot(db_path)
    cog = BotCog(bot)
    first = _asking(bot, "bot init")
    rival = _asking(bot, "bot init")
    rival.guild_id = SERVER_ID + 1
    rival.user.id = 8
    rival.user.display_name = "rival"

    await _ask_init(cog, first)
    await _ask_init(cog, rival, interaction_channel=556, log_channel=555)
    await run_queue(bot)

    assert await bot.config_service.get_league_server_id() == SERVER_ID
    assert _said(rival)[-1] == _ANOTHER_SERVER
    [entry] = await _audit_rows(db_path)
    assert json.loads(entry["new_value"])["server_id"] == SERVER_ID
    assert _delivered(bot, CONFIGURED_LOG) == [_init_line()]
    assert bot.test_channels[555].sent == [] and bot.test_channels[556].sent == []
    assert await queued_log_lines(db_path) == []
    assert await stopped_job(db_path) is None
    member = re.compile(r"(?<!\d)8(?!\d)")
    assert any(
        record.name.startswith("leaguebot")
        and record.levelno >= logging.INFO
        and "bot init" in record.getMessage()
        and member.search(record.getMessage())
        for record in caplog.records
    ), [record.getMessage() for record in caplog.records]


@pytest.mark.parametrize("judged_by", ["check", "save"])
async def test_a_second_bot_init_queued_behind_the_first_is_refused_as_it_starts(
    tmp_path, judged_by
):
    """No server is claimed yet. An administrator runs `/bot init`, then runs it again on the same
    server with another log channel before the queue has run the first. The queue runs both. The
    first claims the server; the second is refused as it starts, the server now being configured,
    found by the second's check, or, where the two raced past their checks together, by its save's
    claim: either way its acknowledgement is updated to the refusal a second `/bot init` meets at
    the ask, word for word, and the log channel the first has just set records the refusal beneath
    the first's success line, the same line from either. Nothing of the second is written, and the
    queue is not stopped."""
    import dataclasses

    from leaguebot.framework.models.change import Verdict
    from leaguebot.core.services.settings.bot_init_change import KIND
    from tests.support.change_queue import run_queue, stopped_job

    db_path = await _make_db(tmp_path)
    bot = await _queued_bot(db_path)
    if judged_by == "save":
        async def passes(_ctx):
            return Verdict.go()

        queue = bot.change_queue
        queue.register(dataclasses.replace(queue._type(KIND), check=passes))
    cog = BotCog(bot)
    first = _asking(bot, "bot init")
    second = _asking(bot, "bot init")

    await _ask_init(cog, first)
    await _ask_init(cog, second, log_channel=555)
    await run_queue(bot)

    assert (await _row(db_path))["log_channel_id"] == CONFIGURED_LOG
    assert len(await _audit_rows(db_path)) == 1
    assert _said(second)[-1] == _ALREADY_CONFIGURED
    assert _delivered(bot, CONFIGURED_LOG) == [
        _init_line(),
        f"⛔ `/bot init` refused for {_NAMED} — {_reason(_ALREADY_CONFIGURED)}",
    ]
    assert bot.test_channels[555].sent == []
    assert await stopped_job(db_path) is None


@pytest.mark.parametrize("where", ["save", "check"])
@pytest.mark.parametrize(
    "before",
    ["fresh", "packed"],
)
async def test_bot_init_ends_on_a_fault_without_stopping_the_queue(
    tmp_path, monkeypatch, caplog, before, where
):
    """No server is claimed: the bot is *fresh*, or the league was *packed* (its row kept, test
    mode on, the four settings and the server cleared). An administrator runs `/bot init`, and as
    the queue runs it the database fails *where*: in the audit entry's write in the save, or in the
    check's read as the change starts. The claim and the four settings are not saved either, being
    one save with the audit entry: no server is the league's. The member is told in the queue's
    words that nothing was saved and to run it again, and that the fault is in the bot host's log;
    no line is written for any channel, there being no log channel, and the host's log records the
    fault. The change ends there and the queue is not stopped, there being no league admin role to
    clear a stop: run again once the fault is gone, `/bot init` claims the server, its reply naming
    the restart the `/driver` and `/signup` commands need where the packed league's test mode is on
    (#600, D9)."""
    import sqlite3

    from leaguebot.framework.services.queue import change_queue
    from leaguebot.core.stores import league_store
    from tests.support.change_queue import queued_log_lines, run_queue, stopped_job

    caplog.set_level(logging.INFO, logger="leaguebot")
    db_path = await _make_db(tmp_path)
    if before == "packed":
        await _seed_config(db_path, test_mode=1)
        async with get_connection(db_path) as db:
            await league_store.release_claim(db)
            await db.commit()
    bot = await _queued_bot(db_path)
    cog = BotCog(bot)
    interaction = _asking(bot, "bot init")

    await _ask_init(cog, interaction)
    fault = AsyncMock(side_effect=sqlite3.OperationalError("disk I/O error"))
    if where == "save":
        monkeypatch.setattr(change_queue, "record_change_on", fault)
    else:
        monkeypatch.setattr(bot.config_service, "get_league_server_id", fault)
    await run_queue(bot)
    monkeypatch.undo()

    assert await bot.config_service.get_league_server_id() is None
    assert await _audit_rows(db_path) == []
    async with get_connection(db_path) as db:
        rows = [dict(r) for r in await (await db.execute("SELECT * FROM server_configs")).fetchall()]
    if before == "packed":
        [row] = rows
        assert row["log_channel_id"] is None and row["manager_role_id"] is None
        assert row["test_mode_active"] == 1
    else:
        assert rows == []
    assert _said(interaction)[-1] == (
        "❌ `/bot init` stopped on a fault in the bot, not on anything you entered, and did not "
        "finish. Nothing was saved. Run `/bot init` again to retry. The fault is recorded in the "
        "bot host's log."
    )
    assert all(not channel.sent for channel in bot.test_channels.values())
    assert await queued_log_lines(db_path) == []
    assert await stopped_job(db_path) is None
    assert any(
        record.levelno >= logging.ERROR and "bot init" in record.getMessage()
        for record in caplog.records
    ), [record.getMessage() for record in caplog.records]

    again = _asking(bot, "bot init")
    await _ask_init(cog, again)
    await run_queue(bot)

    assert await bot.config_service.get_league_server_id() == SERVER_ID
    assert _said(again)[-1] == _INIT_SAVED.format(log=CONFIGURED_LOG) + (
        "\n" + _DRIVER_RESTART if before == "packed" else ""
    )


async def _claim(db_path: str, cfg) -> bool:
    """Take the claim for *cfg* as `/bot init`'s save does, on a connection of its own, committed."""
    async with get_connection(db_path) as db:
        created = await ConfigService(db_path).claim_on(db, cfg)
        await db.commit()
    return created


async def test_the_claim_will_not_overwrite_an_existing_row(tmp_path):
    """The insert-only contract, at the layer that enforces it: the league's server is set up, and
    the claim is asked for the same server with other settings. It is not taken, and the log
    channel stays as it was."""
    from leaguebot.core.models.server_config import ServerConfig

    db_path = await _make_db(tmp_path)
    await _seed_config(db_path)

    created = await _claim(
        db_path,
        ServerConfig(
            server_id=SERVER_ID,
            manager_role_id=1,
            interaction_channel_id=2,
            log_channel_id=3,
        ),
    )

    assert created is False
    assert (await _row(db_path))["log_channel_id"] == CONFIGURED_LOG


async def test_the_claim_will_not_take_a_second_server(tmp_path):
    """Issue #244: one bot serves one league, and the first server set up is the league's. The
    league's server is set up, and the claim is asked for another server: it is not taken."""
    from leaguebot.core.models.server_config import ServerConfig

    db_path = await _make_db(tmp_path)
    await _seed_config(db_path)

    created = await _claim(
        db_path,
        ServerConfig(
            server_id=SERVER_ID + 1,
            manager_role_id=1,
            interaction_channel_id=2,
            log_channel_id=3,
        ),
    )

    assert created is False
    assert await ConfigService(db_path).get_league_server_id() == SERVER_ID


async def test_no_server_is_the_league_s_before_bot_init(tmp_path):
    assert await ConfigService(await _make_db(tmp_path)).get_league_server_id() is None


# ── The four settings ─────────────────────────────────────────────────────

#: (command attribute, column, factory, the id it sets)
_SETTINGS = [
    ("handle_log_channel", "log_channel_id", _channel, 555),
    ("handle_interaction_channel", "interaction_channel_id", _channel, 556),
    ("handle_manager_role", "manager_role_id", _role, 557),
    ("handle_admin_role", "league_admin_role_id", _role, 558),
]

#: column → (the audit's change type, its value key, the value the seed holds)
_AUDITED = {
    "log_channel_id": ("LOG_CHANNEL_SET", "channel_id", CONFIGURED_LOG),
    "interaction_channel_id": ("INTERACTION_CHANNEL_SET", "channel_id", CONFIGURED_CHANNEL),
    "manager_role_id": ("MANAGER_ROLE_SET", "role_id", CONFIGURED_ROLE),
    "league_admin_role_id": ("LEAGUE_ADMIN_ROLE_SET", "role_id", CONFIGURED_ADMIN_ROLE),
}

#: column → (the command as its line names it, the label its reply gives the setting)
_WORDS = {
    "log_channel_id": ("/bot log-channel", "Log channel"),
    "interaction_channel_id": ("/bot interaction-channel", "Interaction channel"),
    "manager_role_id": ("/bot manager-role", "Manager role"),
    "league_admin_role_id": ("/bot admin-role", "League admin role"),
}

#: The member `_interaction` gives, as a saved log line names them, the mention wrapped so it
#: notifies nobody.
_NAMED = "`admin` (`<@7>`)"


async def _queued_bot(db_path: str) -> Any:
    """The bot the entry point builds, on *db_path*, its configuration read from the database and
    its real change queue's clock `NOW`. The configured log channel and each channel a setting
    below sets are channels the bot finds, each recording what it is sent, in `test_channels`."""
    from tests.support.change_queue import league_bot, league_queue, text_channel

    bot = await league_bot(db_path, real_config=True)
    ids = (CONFIGURED_LOG, *(new_id for _a, _c, factory, new_id in _SETTINGS if factory is _channel))
    bot.test_channels = {channel_id: text_channel(channel_id) for channel_id in ids}
    bot.get_channel = MagicMock(side_effect=bot.test_channels.get)
    bot.fetch_channel = AsyncMock(side_effect=lambda channel_id: bot.test_channels[channel_id])
    league_queue(bot, db_path, now=NOW)
    return bot


def _asking(bot: Any, command: str, *, channel_id: int = 999) -> MagicMock:
    """`/<command>` as `_interaction` gives it, from the wrong channel by a user holding no role,
    its client *bot*, the acknowledgement's updates and every follow-up recorded."""
    interaction = _interaction(channel_id=channel_id)
    interaction.client = bot
    interaction.command.qualified_name = command
    interaction.edit_original_response = AsyncMock()
    interaction.followup.send = AsyncMock()
    return interaction


def _said(interaction: MagicMock) -> list[str]:
    """Every word the member saw, in order: the response, its edits, then each follow-up."""
    from tests.support.change_queue import updated_reply

    first = [str(call.args[0]) for call in interaction.response.send_message.await_args_list]
    updated = updated_reply(interaction)
    return first + ([updated] if updated else [])


def _delivered(bot: Any, channel_id: int) -> list[str]:
    """Every log line channel *channel_id* took, without the rule drawn beneath each."""
    from tests.support.settings_league import unruled

    return [unruled(str(text)) for text in bot.test_channels[channel_id].sent]


#: The league's hub channel, where a test sets one.
HUB = 7930


def _hub_found_by(bot: Any) -> MagicMock:
    """The hub channel, `HUB`, as the league's server finds it for *bot*, its `edit` recording any
    permissions set on it; the server also finds the configured interaction and admin roles."""
    hub = MagicMock(spec=discord.TextChannel)
    hub.id = HUB
    hub.edit = AsyncMock()
    roles = {role_id: _role(role_id) for role_id in (CONFIGURED_ROLE, CONFIGURED_ADMIN_ROLE)}
    guild = MagicMock()
    guild.get_channel = MagicMock(side_effect=lambda cid: hub if cid == HUB else None)
    guild.get_role = MagicMock(side_effect=roles.get)
    guild.default_role = _role(1)
    guild.me = _role(2)
    bot.get_guild = MagicMock(return_value=guild)
    return hub


def _shown(column: str, new_id: int) -> str:
    """The value as the setting's line shows it: a role's mention wrapped so it notifies nobody."""
    return f"<#{new_id}>" if column.endswith("channel_id") else f"`<@&{new_id}>`"


@pytest.mark.parametrize(
    "attribute,column,factory,new_id", _SETTINGS, ids=[s[1] for s in _SETTINGS]
)
async def test_a_setting_command_writes_only_its_own_column(
    tmp_path, attribute, column, factory, new_id
):
    db_path = await _make_db(tmp_path)
    await _seed_config(db_path)
    bot = await _queued_bot(db_path)
    cog = BotCog(bot)
    before = await _row(db_path)

    await _unwrap(getattr(cog, attribute))(
        cog, _asking(bot, _WORDS[column][0][1:]), factory(new_id)
    )
    from tests.support.change_queue import run_queue

    await run_queue(bot)

    after = await _row(db_path)
    assert after[column] == new_id
    assert {k: v for k, v in after.items() if k != column} == {
        k: v for k, v in before.items() if k != column
    }


@pytest.mark.parametrize(
    "attribute,column,factory,new_id",
    [pytest.param(*s, id=s[1])
     for s in _SETTINGS],
)
async def test_a_setting_command_is_audited_with_the_value_it_replaced(
    tmp_path, attribute, column, factory, new_id
):
    """Issue #371: the log line alone left no record of who changed who governs the bot. The
    entry is stamped with the queue's clock, never the host's."""
    from tests.support.change_queue import run_queue

    db_path = await _make_db(tmp_path)
    await _seed_config(db_path)
    bot = await _queued_bot(db_path)
    cog = BotCog(bot)
    change_type, key, old_id = _AUDITED[column]

    await _unwrap(getattr(cog, attribute))(
        cog, _asking(bot, _WORDS[column][0][1:]), factory(new_id)
    )
    await run_queue(bot)

    (row,) = await _audit_rows(db_path)
    assert row["change_type"] == change_type
    assert row["actor_id"] == 7
    assert row["division_id"] is None
    assert json.loads(row["old_value"]) == {key: old_id}
    assert json.loads(row["new_value"]) == {key: new_id}
    assert row["timestamp"] == NOW.isoformat()


@pytest.mark.parametrize(
    "attribute,column,factory,new_id",
    [pytest.param(*s, id=s[1])
     for s in _SETTINGS],
)
async def test_a_setting_command_is_acknowledged_then_answered_and_logged_in_today_s_words(
    tmp_path, attribute, column, factory, new_id
):
    """The league's server is set up; an administrator runs the command with a new channel or
    role. They are answered at once with the queue's acknowledgement, and nothing is written
    until the queue runs the change; then the acknowledgement is updated to today's reply, and
    today's line is written to the log channel as it stands after the save, so that a new log
    channel is told about itself: it names the setting in words and gives the channel or role the
    seed held as the one it replaced (#803)."""
    from tests.support.change_queue import acknowledgement, run_queue

    db_path = await _make_db(tmp_path)
    await _seed_config(db_path)
    bot = await _queued_bot(db_path)
    cog = BotCog(bot)
    command, label = _WORDS[column]
    chosen = factory(new_id)
    interaction = _asking(bot, command[1:])

    await _unwrap(getattr(cog, attribute))(cog, interaction, chosen)

    assert acknowledgement(interaction).startswith(
        f"⏳ Setting **{label}** to {chosen.mention}. This message will be updated when it is "
        f"done; if it takes longer, the log channel will say so."
    )
    assert (await _row(db_path))[column] != new_id
    await run_queue(bot)

    assert _said(interaction)[-1] == f"✅ **{label}** set to {chosen.mention}."
    log_channel = new_id if column == "log_channel_id" else CONFIGURED_LOG
    assert _delivered(bot, log_channel) == [
        f"{_NAMED} | {command} | Success\n"
        f"  {label.lower()}: {_shown(column, new_id)} (was {_shown(column, _AUDITED[column][2])})"
    ]


def _lose_send_messages(bot: Any, channel_id: int) -> None:
    """The bot is denied Send Messages in *channel_id*, which both of the bot's channels need."""
    league_server(bot, unusable={channel_id: ("send_messages",)})


def _delete_the_channel(bot: Any, channel_id: int) -> None:
    """*channel_id* is deleted from the league's server."""
    league_server(bot, gone=(channel_id,))


@pytest.mark.parametrize(
    "attribute,column,use,meanwhile,missing",
    [
        pytest.param(
            attribute, column, use, meanwhile, missing, id=f"{column}-{how}"
        )
        for attribute, column, use in (
            ("handle_log_channel", "log_channel_id", "bot log channel"),
            ("handle_interaction_channel", "interaction_channel_id", "bot command channel"),
        )
        for meanwhile, missing, how in (
            (_lose_send_messages, "Send Messages", "permission_lost"),
            (_delete_the_channel, None, "channel_deleted"),
        )
    ],
)
async def test_a_channel_setting_is_refused_as_it_starts_where_its_channel_can_no_longer_be_used(
    tmp_path, attribute, column, use, meanwhile, missing
):
    """Core spec, Channels: a channel's needs are judged again as the change starts. The league's
    server is set up, holding channel 905, the bot holding every permission there. An
    administrator runs `/bot log-channel`, or `/bot interaction-channel`, for 905 and is
    acknowledged; before the change runs, the bot is denied Send Messages in 905
    (*permission_lost*), or 905 is deleted (*channel_deleted*). The change is refused: the
    member's reply becomes the refusal, naming what the bot lacks or that 905 is no longer on the
    server, the column keeps its value, nothing is audited, and the log channel takes the refusal
    as its one line."""
    from tests.support.change_queue import acknowledgement, run_queue, text_channel

    db_path = await _make_db(tmp_path)
    await _seed_config(db_path)
    bot = await _queued_bot(db_path)
    bot.test_channels[905] = text_channel(905)
    league_server(bot)
    cog = BotCog(bot)
    command = _WORDS[column][0]
    interaction = _asking(bot, command[1:])
    before = (await _row(db_path))[column]

    await _unwrap(getattr(cog, attribute))(cog, interaction, _channel(905))
    assert acknowledgement(interaction).startswith("⏳ ")
    meanwhile(bot, 905)
    await run_queue(bot)

    refused = (
        _cannot_use(905, use, missing) if missing
        else "❌ <#905> is no longer on the server. Nothing was changed."
    )
    assert _said(interaction)[-1] == refused
    assert (await _row(db_path))[column] == before
    assert await _audit_rows(db_path) == []
    assert _delivered(bot, CONFIGURED_LOG) == [
        f"⛔ `{command}` refused for {_NAMED} — {_reason(refused)}"
    ]


def _cannot_use(channel_id: int, use: str, missing: str) -> str:
    """The refusal of *channel_id* as the *use* where the bot lacks *missing* there, word for
    word."""
    return (
        f"❌ The bot is missing permissions it needs in <#{channel_id}> as the {use}: {missing}. "
        f"Give the bot them there, or pick another channel. Nothing was changed."
    )


@pytest.mark.parametrize(
    "attribute,column,factory,new_id",
    [pytest.param(*s, id=s[1])
     for s in _SETTINGS],
)
async def test_a_core_setting_saves_its_value_and_audit_together(
    tmp_path, monkeypatch, attribute, column, factory, new_id
):
    """The league's server is set up; an administrator runs the command with a new channel or
    role, and the audit entry's write fails on the database as the queue runs the change. The
    value is not saved either: the setting still holds what it held, and no audit entry stands.
    The member is told in `setting_change`'s words that nothing was saved and to run it again;
    the log channel gets the one failure line and no success line; the queue is not stopped."""
    import sqlite3

    from leaguebot.framework.services.queue import change_queue
    from tests.support.change_queue import run_queue, stopped_job

    db_path = await _make_db(tmp_path)
    await _seed_config(db_path)
    bot = await _queued_bot(db_path)
    cog = BotCog(bot)
    command, _label = _WORDS[column]
    old_id = _AUDITED[column][2]
    monkeypatch.setattr(
        change_queue, "record_change_on",
        AsyncMock(side_effect=sqlite3.OperationalError("disk I/O error")),
    )
    interaction = _asking(bot, command[1:])

    await _unwrap(getattr(cog, attribute))(cog, interaction, factory(new_id))
    await run_queue(bot)

    assert (await _row(db_path))[column] == old_id
    assert await _audit_rows(db_path) == []
    assert _said(interaction)[-1] == (
        f"❌ `{command}` stopped on a fault in the bot, not on anything you entered, and did not "
        f"finish. Nothing was saved. Run `{command}` again to retry. The fault is recorded in the "
        f"log channel."
    )
    assert _delivered(bot, CONFIGURED_LOG) == [
        f"❌ `{command}` failed for {_NAMED} — "
        "the bot could not read or write its database. The details are in the host's log."
    ]
    assert all(not bot.test_channels[cid].sent for cid in bot.test_channels if cid != CONFIGURED_LOG)
    assert await stopped_job(db_path) is None


@pytest.mark.parametrize(
    "attribute,column,held",
    [
        pytest.param("handle_manager_role", "manager_role_id", CONFIGURED_ROLE,
                     id="manager_role_id"),
        pytest.param("handle_admin_role", "league_admin_role_id", CONFIGURED_ADMIN_ROLE,
                     id="league_admin_role_id"),
    ],
)
async def test_a_role_set_to_the_role_it_holds_is_answered_nothing_changed(
    tmp_path, attribute, column, held
):
    """The league's server is set up, its hub set to a channel the server finds; an administrator
    sets the manager role, or the league admin role, to the role it already holds. The change
    is acknowledged and run, and answered "Nothing changed" in `setting_change`'s way: the reply
    says the role already holds the setting, the log channel gets a "Nothing changed" line naming
    the setting in words and the role alone, with no value replaced (#803), no audit entry is
    written, and the hub's permissions are not set again (decision 163, p3)."""
    from tests.support.change_queue import run_queue

    db_path = await _make_db(tmp_path)
    await _seed_config(db_path)
    async with get_connection(db_path) as db:
        await db.execute("UPDATE server_configs SET hub_channel_id = ?", (HUB,))
        await db.commit()
    bot = await _queued_bot(db_path)
    hub = _hub_found_by(bot)
    cog = BotCog(bot)
    command, label = _WORDS[column]
    interaction = _asking(bot, command[1:])

    await _unwrap(getattr(cog, attribute))(cog, interaction, _role(held))
    await run_queue(bot)

    assert (await _row(db_path))[column] == held
    assert _said(interaction)[-1] == f"ℹ️ Nothing changed: **{label}** is already <@&{held}>."
    assert _delivered(bot, CONFIGURED_LOG) == [
        f"{_NAMED} | {command} | Nothing changed\n  {label.lower()}: `<@&{held}>`"
    ]
    assert await _audit_rows(db_path) == []
    hub.edit.assert_not_awaited()


_DIVISION_S_ROLE = "#1111: the league's roles are not kept apart from a division's"

#: The roles a league may already have that neither the league admin nor the manager role may be:
#: the statements that set role 903 as each, and how a refusal names it.
_STANDING_HOLDERS = [
    pytest.param(("UPDATE server_configs SET base_role_id = 903",), "the base role", id="base"),
    pytest.param(
        ("UPDATE server_configs SET driver_role_id = 903",), "the driver role", id="driver"
    ),
    pytest.param(
        ("INSERT INTO team_role_configs (team_name, role_id, updated_at) "
         "VALUES ('Echo Racing', 903, '2026-10-01T00:00:00+00:00')",),
        'the role of "Echo Racing"', id="team",
    ),
    pytest.param(
        ("INSERT INTO team_role_configs (team_name, role_id, updated_at) "
         "VALUES ('Reserve', 903, '2026-10-01T00:00:00+00:00')",),
        'the role of "Reserve"', id="reserve-team",
    ),
    pytest.param(
        ("INSERT INTO seasons (start_date, status, season_number, stage) "
         "VALUES ('2026-10-01', 'ACTIVE', 4, 'ONGOING')",
         "INSERT INTO divisions (season_id, name, mention_role_id) "
         "VALUES ((SELECT id FROM seasons), 'Pro', 903)"),
        "the role of division **Pro**", id="division",
        marks=pytest.mark.xfail(strict=True, reason=_DIVISION_S_ROLE),
    ),
]

_GOVERNING = [
    pytest.param("handle_manager_role", "manager_role_id", id="manager"),
    pytest.param("handle_admin_role", "league_admin_role_id", id="league-admin"),
]


async def _write(db_path: str, *statements: str) -> None:
    async with get_connection(db_path) as db:
        for sql in statements:
            await db.execute(sql)
        await db.commit()


@pytest.mark.parametrize("when", ["ask", "start"])
@pytest.mark.parametrize("holds,held", _STANDING_HOLDERS)
@pytest.mark.parametrize("attribute,column", _GOVERNING)
async def test_a_governing_role_is_refused_a_role_drivers_or_members_hold(
    tmp_path, attribute, column, holds, held, when
):
    """[COR-ROL-027], [COR-ROL-030], [COR-ROL-031], [COR-ROL-032]: the league's server is set up,
    and role 903 is its base role, its driver role, a team's role, the Reserve team's or that of
    Pro, a division of Season 4, being raced (#1111), either before an
    administrator gives it to `/bot manager-role` or `/bot admin-role` (*ask*), or once they are
    acknowledged and before the queue runs the change (*start*). They are refused, told what the
    role is; the setting keeps its role, no audit entry is written, and the log channel takes the
    refusal as its one line."""
    from tests.support.change_queue import acknowledgement, change_rows, run_queue

    db_path = await _make_db(tmp_path)
    await _seed_config(db_path)
    bot = await _queued_bot(db_path)
    command, label = _WORDS[column]
    interaction = _asking(bot, command[1:])
    if when == "ask":
        await _write(db_path, *holds)

    await _unwrap(getattr(BotCog, attribute))(BotCog(bot), interaction, _role(903))
    if when == "start":
        assert acknowledgement(interaction).startswith(f"⏳ Setting **{label}** to <@&903>.")
        await _write(db_path, *holds)
    else:
        assert await change_rows(db_path) == []
    await run_queue(bot)

    the_role = label[0].lower() + label[1:]
    reason = f"is already {held}, so it cannot be the {the_role}. Nothing was changed."
    assert _said(interaction)[-1] == f"⛔ <@&903> {reason}"
    assert (await _row(db_path))[column] == _AUDITED[column][2]
    assert await _audit_rows(db_path) == []
    (line,) = _delivered(bot, CONFIGURED_LOG)
    assert line.startswith("⛔") and command in line and line.endswith(f"`<@&903>` {reason}")


@pytest.mark.parametrize("attribute,column", _GOVERNING)
async def test_a_governing_role_may_be_the_role_a_division_of_an_ended_season_had(
    tmp_path, attribute, column
):
    """[COR-ROL-032]: a division's role is kept apart while its season is live, and is free once it
    has ended (#1111). The league's server is set up, no season is live, and role 903 is that of
    Rookie, a division of Season 1, completed. An administrator gives 903 to `/bot manager-role` or
    `/bot admin-role`. They are not refused: the queue runs the change, and the setting holds 903."""
    from tests.support.change_queue import run_queue

    db_path = await _make_db(tmp_path)
    await _seed_config(db_path)
    await _write(db_path, *held_by_an_ended_season(903))
    bot = await _queued_bot(db_path)

    await _unwrap(getattr(BotCog, attribute))(
        BotCog(bot), _asking(bot, _WORDS[column][0][1:]), _role(903)
    )
    await run_queue(bot)

    assert (await _row(db_path))[column] == 903


@pytest.mark.parametrize("attribute,column", _GOVERNING)
async def test_a_governing_role_already_held_is_refused_where_it_is_the_base_role_too(
    tmp_path, attribute, column
):
    """A league set up before the roles were kept apart (#1109): the manager role, or the league
    admin role, is 222 or 444, and the base role is the same one. An administrator gives the
    command that role again. They are refused, told it is the base role, rather than answered
    "Nothing changed", so that the league learns the two must be parted."""
    from tests.support.change_queue import run_queue

    db_path = await _make_db(tmp_path)
    await _seed_config(db_path)
    held = _AUDITED[column][2]
    await _write(db_path, f"UPDATE server_configs SET base_role_id = {held}")
    bot = await _queued_bot(db_path)
    command, label = _WORDS[column]
    interaction = _asking(bot, command[1:])

    await _unwrap(getattr(BotCog, attribute))(BotCog(bot), interaction, _role(held))
    await run_queue(bot)

    assert _said(interaction) == [
        f"⛔ <@&{held}> is already the base role, so it cannot be the "
        f"{label[0].lower() + label[1:]}. Nothing was changed."
    ]


@pytest.mark.parametrize("attribute,column", _GOVERNING)
async def test_a_governing_role_is_refused_everyone(tmp_path, attribute, column):
    """[COR-ROL-027]: `@everyone`, whose id is the server's own, as the league admin role would let
    every member cancel the season or pack the bot (#1109). The league's server is set up; an
    administrator gives `/bot manager-role` or `/bot admin-role` `@everyone`. They are refused at
    once and told why, nothing is asked of the queue, the setting keeps its role, no audit entry is
    written, and the log channel takes the refusal."""
    from tests.support.change_queue import change_rows, run_queue

    db_path = await _make_db(tmp_path)
    await _seed_config(db_path)
    bot = await _queued_bot(db_path)
    command, label = _WORDS[column]
    interaction = _asking(bot, command[1:])

    await _unwrap(getattr(BotCog, attribute))(BotCog(bot), interaction, _role(SERVER_ID))
    assert await change_rows(db_path) == []
    await run_queue(bot)

    assert _said(interaction) == [_everyone(label)]
    assert (await _row(db_path))[column] == _AUDITED[column][2]
    assert await _audit_rows(db_path) == []
    (line,) = _delivered(bot, CONFIGURED_LOG)
    assert line.startswith("⛔") and line.endswith(_reason(_everyone(label)))


def _everyone(label: str) -> str:
    """The refusal of `@everyone` as the role *label* names ("Manager role")."""
    return (
        "⛔ `@everyone` is everybody on the server, so it cannot be the "
        f"{label[0].lower() + label[1:]}. Nothing was changed."
    )


@pytest.mark.parametrize(
    "attribute,column,other",
    [
        pytest.param("handle_manager_role", "manager_role_id", CONFIGURED_ADMIN_ROLE,
                     id="manager"),
        pytest.param("handle_admin_role", "league_admin_role_id", CONFIGURED_ROLE,
                     id="league-admin"),
    ],
)
async def test_one_role_may_be_both_the_league_admin_and_the_manager_role(
    tmp_path, attribute, column, other
):
    """[COR-ROL-029]: the league's server is set up; an administrator gives `/bot manager-role` the
    league admin role, or `/bot admin-role` the manager role. It is set."""
    from tests.support.change_queue import run_queue

    db_path = await _make_db(tmp_path)
    await _seed_config(db_path)
    bot = await _queued_bot(db_path)
    command, label = _WORDS[column]
    interaction = _asking(bot, command[1:])

    await _unwrap(getattr(BotCog, attribute))(BotCog(bot), interaction, _role(other))
    await run_queue(bot)

    assert _said(interaction)[-1] == f"✅ **{label}** set to <@&{other}>."
    assert (await _row(db_path))[column] == other


@pytest.mark.parametrize("when", ["ask", "claim"])
@pytest.mark.parametrize("log_unusable", [False, True], ids=["roles-alone", "and-a-channel"])
@pytest.mark.parametrize(
    "everyone",
    [("League admin role",), ("Manager role",), ("League admin role", "Manager role")],
    ids=["league-admin", "manager", "both"],
)
async def test_bot_init_refuses_everyone_for_either_role_and_claims_nothing(
    tmp_path, caplog, everyone, log_unusable, when
):
    """[COR-ROL-027], [COR-ROL-031]: no server is claimed; an administrator gives `/bot init`
    `@everyone` as the league admin role, the manager role or both, with a log channel the bot can
    use or one it may not send in. It is refused when asked, each fault on a line of its own, the
    roles' first; and refused in the same words by the change's own check as it claims (*claim*,
    the command's judgement passed over). No server is claimed, nothing is audited, no channel is
    written to, and the bot host's log records the refusal."""
    from tests.support.change_queue import run_queue

    caplog.set_level(logging.INFO, logger="leaguebot")
    db_path = await _make_db(tmp_path)
    bot = await _queued_bot(db_path)
    answer_attachments(bot.image_drawing)
    denied = {CONFIGURED_LOG: ("send_messages",)} if log_unusable else {}
    interaction = _asking(bot, "bot init")
    interaction.guild = server_holding(unusable=denied)
    league_server(bot, unusable=denied)
    roles = {
        label: _role(SERVER_ID if label in everyone else held)
        for label, held in (("League admin role", CONFIGURED_ADMIN_ROLE),
                            ("Manager role", CONFIGURED_ROLE))
    }
    refused = [_everyone(label) for label in everyone]
    if log_unusable:
        refused.append(_cannot_use(CONFIGURED_LOG, "bot log channel", "Send Messages"))

    if when == "ask":
        await _unwrap(BotCog.handle_bot_init)(
            BotCog(bot), interaction, roles["Manager role"], roles["League admin role"],
            _channel(CONFIGURED_CHANNEL), _channel(CONFIGURED_LOG),
        )
        await run_queue(bot)
        assert _said(interaction) == ["\n".join(refused)]
        reasons = "; ".join(_reason(line) for line in refused)
        assert any(r.getMessage().endswith(f": {reasons}") for r in caplog.records)
    else:
        verdict = await bot.change_queue.check("core.bot_init", {
            "server_id": SERVER_ID,
            "manager_role_id": roles["Manager role"].id,
            "league_admin_role_id": roles["League admin role"].id,
            "interaction_channel_id": CONFIGURED_CHANNEL,
            "log_channel_id": CONFIGURED_LOG,
        })
        assert verdict.reply == "\n".join(refused)

    assert await bot.config_service.get_league_server_id() is None
    assert await _audit_rows(db_path) == []
    assert all(not channel.sent for channel in bot.test_channels.values())


@pytest.mark.parametrize(
    "attribute,column,factory,new_id",
    [pytest.param(*s, id=s[1])
     for s in _SETTINGS],
)
async def test_a_repair_setting_takes_effect_while_the_queue_is_stopped_on_another_job(
    tmp_path, attribute, column, factory, new_id
):
    """The league's server is set up, and the league's queue is stopped on another job, which
    failed on a fault in the bot. An administrator runs `/bot log-channel`,
    `/bot interaction-channel`, `/bot manager-role` or `/bot admin-role` with a new channel or
    role, to repair the league, after a member has asked for an ordinary change behind the stop.
    Each is acknowledged at once: the ordinary change is told it runs once the stopped job is
    cleared; the repair is told, in place of that, that it runs at once, past the stop, and that
    the stopped job stays stopped. Nothing is written as they ask; once the queue runs, the setting
    is saved and they are answered with today's reply, past the stop, while the other job stays
    stopped where it was."""
    from leaguebot.framework.models.change import PlannedStep, StepKind, StepResult, Verdict
    from leaguebot.framework.services.queue.change_types import ChangeType, Step
    from tests.support.change_queue import (
        acknowledgement,
        member,
        member_interaction,
        register,
        run_queue,
        step_rows,
        stopped_job,
    )

    async def fails(_ctx: Any) -> StepResult:
        raise RuntimeError("a fault in the bot")

    async def go(_ctx: Any) -> Any:
        return Verdict.go()

    db_path = await _make_db(tmp_path)
    await _seed_config(db_path)
    bot = await _queued_bot(db_path)
    register(bot, ChangeType(
        kind="test.stopping",
        opening=(PlannedStep("fail"),),
        steps={"fail": Step("fail", StepKind.ACT, fails)},
        check=go,
        key=lambda _payload: "test.stopping",
        doing=lambda _payload: "Doing another job",
        outcome=lambda _ctx: "Done.",
    ))
    register(bot, ChangeType(
        kind="test.waiting",
        opening=(PlannedStep("fail"),),
        steps={"fail": Step("fail", StepKind.ACT, fails)},
        check=go,
        key=lambda _payload: "test.waiting",
        doing=lambda _payload: "Doing an ordinary job",
        outcome=lambda _ctx: "Done.",
    ))
    other = await bot.change_queue.ask("test.stopping", {}, actor=member(), what="another job")
    await run_queue(bot)
    stopped = await stopped_job(db_path)
    assert stopped is not None and stopped["change_id"] == other
    ordinary = member_interaction(bot)
    waiting = await bot.change_queue.ask(
        "test.waiting", {}, interaction=ordinary, what="an ordinary job",
        refusal_what="an ordinary job",
    )
    cog = BotCog(bot)
    command, label = _WORDS[column]
    chosen = factory(new_id)
    interaction = _asking(bot, command[1:])

    await _unwrap(getattr(cog, attribute))(cog, interaction, chosen)
    assert (await _row(db_path))[column] != new_id
    (waits,) = [row["id"] for row in await step_rows(db_path, waiting)]
    repairs = min(
        row["id"] for row in await step_rows(db_path) if row["change_id"] not in (other, waiting)
    )
    assert acknowledgement(ordinary) == (
        f"⏳ Doing an ordinary job. This message will be updated when it is done; if it takes "
        f"longer, the log channel will say so. It begins with job #{waits}. The queue is stopped "
        f"at job #{stopped['id']}, so this request runs once that job is cleared."
    )
    assert acknowledgement(interaction) == (
        f"⏳ Setting **{label}** to {chosen.mention}. This message will be updated when it is "
        f"done; if it takes longer, the log channel will say so. It begins with job #{repairs}. "
        f"The queue is stopped at job #{stopped['id']}, so this request runs at once, past the "
        f"stop; that job stays stopped."
    )
    await run_queue(bot)

    assert (await _row(db_path))[column] == new_id
    assert _said(interaction)[-1] == f"✅ **{label}** set to {chosen.mention}."
    still = await stopped_job(db_path)
    assert still is not None
    assert (still["id"], still["change_id"]) == (stopped["id"], other)


@pytest.mark.parametrize(
    "attribute,column,factory,new_id", _SETTINGS, ids=[s[1] for s in _SETTINGS]
)
async def test_a_setting_command_works_outside_the_interaction_channel(
    tmp_path, attribute, column, factory, new_id
):
    """Guarding these on the settings they repair would make the failure unrecoverable."""
    from tests.support.change_queue import run_queue

    db_path = await _make_db(tmp_path)
    await _seed_config(db_path)
    bot = await _queued_bot(db_path)
    cog = BotCog(bot)

    # The whole decorator chain, not the unwrapped body: a channel-bound guard added later
    # would refuse this interaction, and refusing it is the failure this test is for.
    interaction = _asking(bot, _WORDS[column][0][1:], channel_id=CONFIGURED_CHANNEL + 12345)
    await getattr(cog, attribute).callback(cog, interaction, factory(new_id))
    await run_queue(bot)

    assert (await _row(db_path))[column] == new_id
    assert _said(interaction)[-1].startswith("✅")


@pytest.mark.parametrize("packed", [False, True], ids=["never configured", "packed"])
@pytest.mark.parametrize(
    "attribute,column,factory,new_id", _SETTINGS, ids=[s[1] for s in _SETTINGS]
)
async def test_a_setting_command_refuses_an_unconfigured_server(
    tmp_path, attribute, column, factory, new_id, packed
):
    """No server is set up yet, or the league's was set up and then packed, its row kept with its
    claim and the four settings cleared; an administrator runs the command. It is refused at the
    ask in today's words, pointing them at `/bot init`, and once the queue has run nothing is
    saved or audited, and no log channel is written or kept a line for."""
    from leaguebot.core.stores import league_store
    from tests.support.change_queue import queued_log_lines, run_queue

    db_path = await _make_db(tmp_path)
    if packed:
        await _seed_config(db_path)
        async with get_connection(db_path) as db:
            await league_store.release_claim(db)
            await db.commit()
    bot = await _queued_bot(db_path)
    cog = BotCog(bot)
    interaction = _asking(bot, _WORDS[column][0][1:])
    async with get_connection(db_path) as db:
        cursor = await db.execute("SELECT * FROM server_configs")
        before = [dict(r) for r in await cursor.fetchall()]

    await _unwrap(getattr(cog, attribute))(cog, interaction, factory(new_id))
    await run_queue(bot)

    assert _said(interaction) == [
        "⛔ This server is not configured yet — run `/bot init` first."
    ]
    async with get_connection(db_path) as db:
        cursor = await db.execute("SELECT * FROM server_configs")
        after = [dict(r) for r in await cursor.fetchall()]
    assert after == before
    assert await _audit_rows(db_path) == []
    assert all(not channel.sent for channel in bot.test_channels.values())
    assert await queued_log_lines(db_path) == []


@pytest.mark.parametrize(
    "attribute,column,factory,new_id", _SETTINGS, ids=[s[1] for s in _SETTINGS]
)
async def test_a_setting_command_refuses_a_member_of_neither_tier(
    tmp_path, attribute, column, factory, new_id
):
    """`bot_setup_only` is the whole of the gate on these, so it had better be on."""
    db_path = await _make_db(tmp_path)
    await _seed_config(db_path)
    cog = BotCog(_bot(db_path))

    interaction = _interaction()
    interaction.user.guild_permissions.administrator = False
    # The guard answers before anything else has: the interaction is still unanswered, and
    # its client is the bot, whose log channel a refusal is recorded in.
    interaction.response.is_done = MagicMock(return_value=False)
    interaction.client = cog.bot

    # The decorated command, not the unwrapped body.
    await getattr(cog, attribute).callback(cog, interaction, factory(new_id))

    reply = interaction.response.send_message.call_args.args[0]
    assert "Administrator" in reply
    assert (await _row(db_path))[column] != new_id
    assert await _audit_rows(db_path) == []


@pytest.mark.parametrize(
    "attribute,column,factory,new_id", _SETTINGS, ids=[s[1] for s in _SETTINGS]
)
async def test_a_setting_command_admits_the_league_admin_role(
    tmp_path, attribute, column, factory, new_id
):
    """The role is the tier; Administrator is only the way back when the role is gone."""
    from tests.support.change_queue import run_queue

    db_path = await _make_db(tmp_path)
    await _seed_config(db_path)
    bot = await _queued_bot(db_path)
    cog = BotCog(bot)

    interaction = _asking(bot, _WORDS[column][0][1:])
    interaction.user.guild_permissions.administrator = False
    interaction.user.roles = [_role(CONFIGURED_ADMIN_ROLE)]

    await getattr(cog, attribute).callback(cog, interaction, factory(new_id))
    await run_queue(bot)

    assert (await _row(db_path))[column] == new_id


async def test_a_setting_command_admits_an_administrator_before_the_bot_is_configured(
    tmp_path,
):
    """The bootstrap. `/bot init` has no configuration to read a role out of."""
    from tests.support.change_queue import run_queue

    db_path = await _make_db(tmp_path)
    bot = await _queued_bot(db_path)
    cog = BotCog(bot)

    interaction = _asking(bot, "bot init")
    interaction.user.guild_permissions.administrator = True
    interaction.user.roles = []

    await cog.handle_bot_init.callback(
        cog,
        interaction,
        _role(CONFIGURED_ROLE),
        _role(CONFIGURED_ADMIN_ROLE),
        _channel(CONFIGURED_CHANNEL),
        _channel(CONFIGURED_LOG),
    )
    await run_queue(bot)

    assert (await _row(db_path))["league_admin_role_id"] == CONFIGURED_ADMIN_ROLE


async def test_set_core_setting_refuses_a_column_of_the_callers_choosing(tmp_path):
    """The column is interpolated into the UPDATE, so the allow-list is load-bearing in
    `set_core_setting_on`, which writes on the connection a setting's save is handed."""
    db_path = await _make_db(tmp_path)
    await _seed_config(db_path)
    service = ConfigService(db_path)

    async with get_connection(db_path) as db:
        with pytest.raises(ValueError):
            await service.set_core_setting_on(db, "test_mode_active", 0)
        await db.commit()

    assert (await _row(db_path))["test_mode_active"] == 1


# ── The league's two roles and the hub's two settings (issues #276, #279) ─


@pytest.mark.parametrize("column, value", [
    pytest.param("base_role_id", 5150, id="base_role_id"),
    pytest.param("driver_role_id", 5150, id="driver_role_id"),
    pytest.param("hub_channel_id", 6060, id="hub_channel_id"),
    pytest.param("hub_message_id", 6060, id="hub_message_id"),
])
async def test_a_league_role_or_hub_setting_is_written_alone_and_read_back(tmp_path, column, value):
    """The league's roles are core settings, written a column at a time like the four beside
    them, so setting one cannot carry a stale value over the other or over anything else. The
    hub's channel and its panel (issue #279) are written a column at a time too."""
    db_path = await _make_db(tmp_path)
    await _seed_config(db_path)
    service = ConfigService(db_path)
    before = await _row(db_path)

    async with get_connection(db_path) as db:
        assert await service.set_core_setting_on(db, column, value) is True
        await db.commit()

    after = await _row(db_path)
    assert after[column] == value
    assert {k: v for k, v in after.items() if k != column} == {
        k: v for k, v in before.items() if k != column
    }
    assert getattr(await service.get_server_config(), column) == value


async def test_a_league_that_has_set_neither_role_reads_none(tmp_path):
    """Both are optional until the signup module asks for them."""
    db_path = await _make_db(tmp_path)
    await _seed_config(db_path)

    config = await ConfigService(db_path).get_server_config()

    assert (config.base_role_id, config.driver_role_id) == (None, None)


@pytest.mark.parametrize(
    "attribute", [s[0] for s in _SETTINGS] + ["handle_bot_init"]
)
def test_no_core_command_is_bound_to_the_interaction_channel(attribute):
    """Stated structurally as well as behaviourally, because the reason is easy to lose.

    These commands repair the interaction channel and the two roles, so a guard that read
    any of them would refuse precisely the person who needs them. The tier the guard records
    is asserted rather than the number of decorators: counting them said the same thing only
    for as long as the guards came in pairs, and said nothing about which guards they were.
    """
    from leaguebot.core.cogs.bot_cog import BotCog as Cog
    from leaguebot.core.utils.channel_guard import CHANNEL_EXEMPT_ATTRIBUTE, LEAGUE_ADMIN, TIER_ATTRIBUTE

    callback = getattr(Cog, attribute).callback
    assert getattr(callback, TIER_ATTRIBUTE) == LEAGUE_ADMIN
    assert getattr(callback, CHANNEL_EXEMPT_ATTRIBUTE) is True, (
        f"{attribute} is bound to the interaction channel — a league whose interaction "
        f"channel was deleted can no longer repair it"
    )


# ── The league admin role ─────────────────────────────────────────────────


def test_bot_init_requires_the_league_admin_role():
    """A required parameter, not an optional one.

    The role is the whole of the league admin tier, so a server initialised without one has
    nobody who may cancel its season — every league admin command would be refused until
    somebody noticed. Asking for it up front is what stops that, and making the parameter
    optional again would quietly undo it.
    """
    from leaguebot.core.cogs.bot_cog import BotCog as Cog

    parameter = next(
        p for p in Cog.handle_bot_init.parameters if p.name == "league_admin_role"
    )
    assert parameter.required


def test_discord_describes_the_manager_role_in_a_league_manager_s_words():
    """What Discord's command list shows a league beside `/bot init` and `/bot manager-role`: the
    role's option on `/bot init` is `manager_role`, and no option there is still called
    `interaction_role`; both commands, and the role option on each, describe it as the role a
    league manager holds (#828)."""
    init = BotCog.handle_bot_init
    options = {p.name: p.description for p in init.parameters}
    assert "interaction_role" not in options
    assert options.get("manager_role") == "The role a league manager holds."
    assert init.description == "One-time bot setup: register the manager role and channels."

    setting = BotCog.handle_manager_role
    assert setting.description == "Change the role a league manager holds."
    assert {p.name: p.description for p in setting.parameters} == {
        "role": "The role a league manager holds."
    }


async def test_the_claim_persists_the_league_admin_role(tmp_path):
    """No server is claimed; the claim is taken with all four settings, the league admin role among
    them, which is stored and read back."""
    from leaguebot.core.models.server_config import ServerConfig

    db_path = await _make_db(tmp_path)
    service = ConfigService(db_path)

    created = await _claim(
        db_path,
        ServerConfig(
            server_id=SERVER_ID,
            manager_role_id=CONFIGURED_ROLE,
            league_admin_role_id=CONFIGURED_ADMIN_ROLE,
            interaction_channel_id=CONFIGURED_CHANNEL,
            log_channel_id=CONFIGURED_LOG,
        ),
    )

    assert created is True
    assert (await _row(db_path))["league_admin_role_id"] == CONFIGURED_ADMIN_ROLE
    stored = await service.get_server_config()
    assert stored is not None
    assert stored.league_admin_role_id == CONFIGURED_ADMIN_ROLE


async def test_a_server_configured_before_the_role_existed_reads_none(tmp_path):
    """The migration adds the column nullable, and NULL means "not yet chosen".

    No value is invented for a league that predates the role. Reading it back as ``None``
    is what lets the guards refuse a league admin command and name `/bot admin-role`,
    rather than falling back to a Discord permission the league never picked.
    """
    db_path = await _make_db(tmp_path)
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO server_configs (server_id, manager_role_id, "
            "interaction_channel_id, log_channel_id) VALUES (?, ?, ?, ?)",
            (SERVER_ID, CONFIGURED_ROLE, CONFIGURED_CHANNEL, CONFIGURED_LOG),
        )
        await db.commit()

    stored = await ConfigService(db_path).get_server_config()
    assert stored is not None
    assert stored.league_admin_role_id is None


# ── /bot pack ─────────────────────────────────────────────────────────────


def _packing_bot(db_path: str) -> MagicMock:
    """A bot to pack, its hook for the pack carrying no module's part: what the modules clear is
    the service's to pin, through the hook the builder makes."""
    bot = _bot(db_path)
    bot.scheduler_service.cancel_all = MagicMock(return_value=0)
    bot.bot_packed.call = AsyncMock(return_value=[])
    bot.get_cog = MagicMock(return_value=None)
    # The change queue's clock, the bot's: what the command hands the pack and the reset as "now".
    bot.change_queue.now = MagicMock(return_value=NOW)
    # What the panel asks of the queue, its open and end notes: taken, and run by no worker.
    bot.change_queue.ask = AsyncMock(return_value=1)
    return bot


def _deferred(interaction: MagicMock) -> MagicMock:
    interaction.response.defer = AsyncMock()
    interaction.followup.send = AsyncMock()
    return interaction


async def _settle() -> None:
    """Let the work a panel started in the background (its open and end notes) run out."""
    import asyncio

    from leaguebot.framework.utils import background

    for _ in range(5):
        await asyncio.sleep(0)
        if background._running:
            await asyncio.gather(*list(background._running))


def _panel_offered(interaction: MagicMock) -> tuple[str, Any] | None:
    """The text and view of the private panel the command offered, or None where it offered
    none."""
    for call in interaction.response.send_message.await_args_list + (
        interaction.followup.send.await_args_list
    ):
        if call.kwargs.get("view") is not None:
            assert call.kwargs.get("ephemeral") is True
            content = call.args[0] if call.args else call.kwargs["content"]
            return str(content), call.kwargs["view"]
    return None


def _a_press(bot: MagicMock, command: str) -> MagicMock:
    """The admin's (admin, id 7) press of a button on the panel, not yet answered, answered by
    editing the panel as a panel closes in place."""
    press = _refusable(bot, _interaction(channel_id=CONFIGURED_CHANNEL), command)
    press.response.edit_message = AsyncMock(side_effect=press.response.defer.side_effect)
    press.edit_original_response = AsyncMock()
    return press


def _press_said(interaction: MagicMock) -> list[str]:
    """Every text said on *interaction*, in the order of its routes: replies, followups, and the
    panel's own edits."""
    texts = []
    for mock in (
        interaction.response.send_message,
        interaction.followup.send,
        interaction.response.edit_message,
        interaction.edit_original_response,
    ):
        if not isinstance(mock, AsyncMock):
            continue
        for call in mock.await_args_list:
            content = call.args[0] if call.args else call.kwargs.get("content")
            if content is not None:
                texts.append(str(content))
    return texts


def _by_another_member(press: MagicMock) -> MagicMock:
    """*press* made by another member of the server (other, id 8), not the one who ran the
    command."""
    press.user = MagicMock(spec=discord.Member)
    press.user.id = 8
    press.user.display_name = "other"
    press.user.roles = []
    return press


def _refused_as_not_theirs(press: MagicMock) -> None:
    """*press* was told "⛔ Not your action.", seen by its member alone, and closed nothing."""
    said = press.response.send_message.await_args
    assert said is not None and said.args[0] == "⛔ Not your action.", said
    assert said.kwargs.get("ephemeral") is True
    assert not press.response.edit_message.await_args_list


def _outcome(press: MagicMock) -> str:
    """The last thing said on the press, past the panel's own "✅ Confirmed." line."""
    return [text for text in _press_said(press) if not text.startswith("✅ Confirmed")][-1]


async def _pack(cog, interaction: MagicMock) -> MagicMock | None:
    """Run /bot pack as *interaction*, and where it offers its panel press "📦 Pack" as the admin
    who ran it. Gives the press, or None where the command refused at once, offering none."""
    interaction.edit_original_response = AsyncMock()
    await _unwrap(cog.handle_pack)(cog, interaction)
    await _settle()
    offered = _panel_offered(interaction)
    if offered is None:
        return None
    press = _a_press(cog.bot, "bot pack")
    await offered[1].confirm.callback(press)
    await _settle()
    return press


def test_bot_pack_is_a_league_admin_s_command_in_the_interaction_channel():
    """It releases the settings rather than repairing them, so it takes no setup exemption."""
    from leaguebot.core.cogs.bot_cog import BotCog as Cog
    from leaguebot.core.utils.channel_guard import CHANNEL_EXEMPT_ATTRIBUTE, LEAGUE_ADMIN, TIER_ATTRIBUTE

    callback = Cog.handle_pack.callback
    assert getattr(callback, TIER_ATTRIBUTE) == LEAGUE_ADMIN
    assert getattr(callback, CHANNEL_EXEMPT_ATTRIBUTE) is False


#: The ending a pack's refusal names for a season the abort, cancel or complete command ends at
#: its stage (#867): each names only the command that works there.
_ENDS_BY_ABORT = "Abort it with `/season abort` first."
_ENDS_BY_CANCEL = "Cancel it with `/season cancel` first."
_ENDS_BY_COMPLETE_OR_CANCEL = (
    "Complete it with `/season complete` once every round is finished, or cancel it with "
    "`/season cancel`, first."
)
_ENDS_BY_COMPLETE = "Complete it with `/season complete` first."
_ENDS_UNNAMED = "End it first."


@pytest.mark.parametrize("when", ["command", "press"])
@pytest.mark.parametrize(
    "status, stage, shown, ending",
    [
        pytest.param(
            "SETUP", "CONFIGURATION", "Configuration", _ENDS_BY_ABORT, id="configuration"
        ),
        pytest.param("SETUP", "WAITING", "Waiting", _ENDS_BY_ABORT, id="waiting"),
        pytest.param("SETUP", "SIGNUPS", "Signups", _ENDS_BY_CANCEL, id="signups"),
        pytest.param("SETUP", "PLACEMENTS", "Placements", _ENDS_BY_CANCEL, id="placements"),
        pytest.param("ACTIVE", "ONGOING", "Ongoing", _ENDS_BY_COMPLETE_OR_CANCEL, id="ongoing"),
        pytest.param(
            "ACTIVE", "ONGOING_SIGNUPS", "Ongoing, signups open", _ENDS_BY_COMPLETE_OR_CANCEL,
            id="ongoing-signups-open",
        ),
        pytest.param(
            "ACTIVE", "ONGOING_PLACEMENTS", "Ongoing, placements", _ENDS_BY_COMPLETE_OR_CANCEL,
            id="ongoing-placements",
        ),
        pytest.param(
            "ACTIVE", "PENDING_COMPLETION", "Pending completion", _ENDS_BY_COMPLETE,
            id="pending-completion",
        ),
        pytest.param("SETUP", None, "no stage", _ENDS_UNNAMED, id="no-stage"),
    ],
)
async def test_bot_pack_is_refused_while_a_season_is_current_and_is_recorded(
    tmp_path, status, stage, shown, ending, when
):
    """Season 3 is current: in Configuration, Waiting, in its Signups or Placements, in any of
    the three ongoing stages (Ongoing; Ongoing, signups open; Ongoing, placements), Pending
    completion, or holding no stage at all. The reply names the season and its stage as the
    specification names it ("stage: Waiting", "stage: Ongoing, signups open"; a missing stage
    reads "no stage", #835), then only the command that ends the season at that stage (#867):
    `/season abort` in Configuration or Waiting, `/season cancel` in its Signups or Placements,
    `/season complete` once every round is finished or `/season cancel` in any ongoing stage,
    `/season complete` alone while Pending completion, and no command at all for a season with
    no stage. The refusal is
    recorded in the log channel with the same reason (#482), and nothing is cleared.

    *command*: the season is current when the admin runs /bot pack, which is refused at once,
    before any panel. *press*: no season is current when the admin runs it and is offered its
    panel; season 3 becomes current before the admin presses "📦 Pack", and the press is judged
    again and refused as the command would have been (#830), the one line logged its refusal.

    The schema fills a stage left empty on insert, so the no-stage case drops that trigger
    first: no other way gives a current season with no stage."""
    db_path = await _make_db(tmp_path)
    await _seed_config(db_path)

    async def season_3_becomes_current() -> None:
        async with get_connection(db_path) as db:
            if stage is None:
                await db.execute("DROP TRIGGER seasons_stage_fill_on_insert")
            await db.execute(
                "INSERT INTO seasons (start_date, status, season_number, stage) "
                "VALUES ('2026-01-01', ?, 3, ?)",
                (status, stage),
            )
            await db.commit()

    bot = _packing_bot(db_path)
    cog = BotCog(bot)
    interaction = _refusable(bot, _interaction(channel_id=CONFIGURED_CHANNEL), "bot pack")
    interaction.edit_original_response = AsyncMock()

    if when == "command":
        await season_3_becomes_current()
        assert await _pack(cog, interaction) is None
        reply = interaction.response.send_message.call_args.args[0]
    else:
        await _unwrap(cog.handle_pack)(cog, interaction)
        await _settle()
        offered = _panel_offered(interaction)
        assert offered is not None
        await season_3_becomes_current()
        press = _a_press(bot, "bot pack")
        await offered[1].confirm.callback(press)
        await _settle()
        reply = _outcome(press)

    reason = (
        f"Season 3 is under way (stage: {shown}), so the bot cannot leave this server. {ending}"
    )
    assert reply == f"⛔ {reason}"
    assert await bot.config_service.get_league_server_id() == SERVER_ID
    bot.scheduler_service.cancel_all.assert_not_called()
    assert _log_lines(bot) == [f"⛔ `/bot pack` refused for `admin` (<@7>) — {reason}"]


async def _seed_pending_job(db_path: str, *, stopped: bool) -> int:
    """One member's `/dummy` in the change queue, and the number of the job a pack would wait on.

    Not *stopped*: the change waits its turn, its first job, #12, not yet run. *stopped*: its
    first job, #33, went through; its second, #34, failed on Discord more than an hour ago, its
    stop notice stands in the log channel and the bot no longer tries it on its own.
    """
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "INSERT INTO queued_changes (kind, dedup_key, origin, state, actor_id, actor_name, "
            "actor_display, what) VALUES ('dummy', 'dummy', 'MEMBER', ?, 8, 'member', "
            "'Member', '`/dummy`')",
            ("RUNNING" if stopped else "QUEUED",),
        )
        change_id = cursor.lastrowid
        if stopped:
            await db.execute(
                "INSERT INTO queued_change_steps (id, change_id, position, name, done_at, result) "
                "VALUES (33, ?, 0, 'a', '2026-10-01T12:00:00+00:00', '{}')",
                (change_id,),
            )
            await db.execute(
                "INSERT INTO queued_change_steps (id, change_id, position, name, tries, "
                "failing_since, last_failure, notice_message_id, notice_channel_id) "
                "VALUES (34, ?, 1, 'b', 7, '2026-10-01T12:00:00+00:00', 'Forbidden', 9001, ?)",
                (change_id, CONFIGURED_LOG),
            )
        else:
            await db.execute(
                "INSERT INTO queued_change_steps (id, change_id, position, name) "
                "VALUES (12, ?, 0, 'a')",
                (change_id,),
            )
        await db.commit()
    return 34 if stopped else 12


async def _queue_rows(db_path: str) -> list[tuple]:
    async with get_connection(db_path) as db:
        changes = await (await db.execute("SELECT id, state FROM queued_changes")).fetchall()
        jobs = await (
            await db.execute("SELECT id, done_at FROM queued_change_steps ORDER BY id")
        ).fetchall()
    return [tuple(r) for r in changes] + [tuple(r) for r in jobs]


async def test_bot_pack_is_refused_while_a_job_waits_in_the_queue_and_names_it(tmp_path):
    """A job still to run would go on changing Discord on a server the bot no longer serves, so
    a pack waits for the queue to empty (#439): refused before anything is cleared, naming the
    job and its lane, the queue (the league's), and telling the admin to let it finish, and the refusal recorded in the log channel."""
    db_path = await _make_db(tmp_path)
    await _seed_config(db_path)
    job = await _seed_pending_job(db_path, stopped=False)
    before = await _queue_rows(db_path)
    bot = _packing_bot(db_path)
    cog = BotCog(bot)
    interaction = _refusable(bot, _interaction(channel_id=CONFIGURED_CHANNEL), "bot pack")

    assert await _pack(cog, interaction) is None

    reply = interaction.response.send_message.call_args.args[0]
    assert f"job #{job}" in reply
    assert "on the queue" in reply
    assert "finish" in reply
    assert await bot.config_service.get_league_server_id() == SERVER_ID
    assert await _queue_rows(db_path) == before
    bot.scheduler_service.cancel_all.assert_not_called()
    assert await _audit_rows(db_path) == []
    assert _log_lines(bot) == [f"⛔ `/bot pack` refused for `admin` (<@7>) — {_reason(reply)}"]


async def test_bot_pack_is_refused_while_the_queue_is_stopped_and_names_the_stopped_job(tmp_path):
    """A stopped job holds the queue until a league manager or admin presses Retry, or a league
    admin Discard, on its notice (#439): the pack is refused naming the stopped job, on the queue (the league's lane), and those two
    ways on, and the refusal recorded in the log channel."""
    db_path = await _make_db(tmp_path)
    await _seed_config(db_path)
    job = await _seed_pending_job(db_path, stopped=True)
    before = await _queue_rows(db_path)
    bot = _packing_bot(db_path)
    cog = BotCog(bot)
    interaction = _refusable(bot, _interaction(channel_id=CONFIGURED_CHANNEL), "bot pack")

    assert await _pack(cog, interaction) is None

    reply = interaction.response.send_message.call_args.args[0]
    assert f"job #{job}" in reply
    assert "on the queue" in reply
    assert "Retry" in reply and "Discard" in reply
    assert await bot.config_service.get_league_server_id() == SERVER_ID
    assert await _queue_rows(db_path) == before
    bot.scheduler_service.cancel_all.assert_not_called()
    assert await _audit_rows(db_path) == []
    assert _log_lines(bot) == [f"⛔ `/bot pack` refused for `admin` (<@7>) — {_reason(reply)}"]


async def _seed_job_on_lane(db_path: str, lane: str, *, stopped: bool) -> int:
    """A member's `/dummy` on *lane*, and the number of the job a pack would wait on.

    Not *stopped*: it waits its turn, its one job not yet run. *stopped*: its one job failed
    on Discord more than an hour ago, its stop notice standing in the log channel.
    """
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "INSERT INTO queued_changes (kind, dedup_key, origin, state, actor_id, actor_name, "
            "actor_display, what, lane) VALUES ('dummy', 'dummy', 'MEMBER', ?, 8, 'member', "
            "'Member', '`/dummy`', ?)",
            ("RUNNING" if stopped else "QUEUED", lane),
        )
        cursor = await db.execute(
            "INSERT INTO queued_change_steps (change_id, position, name, tries, failing_since, "
            "last_failure, notice_message_id, notice_channel_id) VALUES (?, 0, 'a', ?, ?, ?, ?, ?)",
            (
                cursor.lastrowid,
                7 if stopped else 0,
                "2026-10-01T12:00:00+00:00" if stopped else None,
                "Forbidden" if stopped else None,
                9001 if stopped else None,
                CONFIGURED_LOG if stopped else None,
            ),
        )
        await db.commit()
        return int(cursor.lastrowid)


@pytest.mark.parametrize("stopped", [False, True], ids=["waiting", "stopped"])
async def test_bot_pack_held_by_a_conversation_s_job_names_the_turns_in_its_channel(
    tmp_path, stopped
):
    """The league's lane is empty, but a turn in channel 7 holds a job on that channel's lane,
    waiting its turn or stopped at a job Discord refused (#439, decision 32). The pack is
    refused all the same, before anything is cleared: the reply names the job and where it
    waits as a league admin reads it, "the turns in <#7>", never "the queue" nor the lane's
    raw key, says to let it finish or, where stopped, to press Retry or Discard on its notice,
    and the refusal is recorded in the log channel."""
    db_path = await _make_db(tmp_path)
    await _seed_config(db_path)
    job = await _seed_job_on_lane(db_path, "channel:7", stopped=stopped)
    before = await _queue_rows(db_path)
    bot = _packing_bot(db_path)
    cog = BotCog(bot)
    interaction = _refusable(bot, _interaction(channel_id=CONFIGURED_CHANNEL), "bot pack")

    assert await _pack(cog, interaction) is None

    reply = interaction.response.send_message.call_args.args[0]
    assert f"job #{job}" in reply
    assert "the turns in <#7>" in reply
    assert "the queue" not in reply
    assert "channel:7" not in reply
    if stopped:
        assert "Retry" in reply and "Discard" in reply
    else:
        assert "finish" in reply
    assert await bot.config_service.get_league_server_id() == SERVER_ID
    assert await _queue_rows(db_path) == before
    bot.scheduler_service.cancel_all.assert_not_called()
    assert await _audit_rows(db_path) == []
    assert _log_lines(bot) == [f"⛔ `/bot pack` refused for `admin` (<@7>) — {_reason(reply)}"]


@pytest.mark.parametrize("when", ["command", "press"])
async def test_bot_pack_with_a_season_and_a_job_both_in_hand_names_the_job(tmp_path, when):
    """Season 3 is Pending completion and a change waits in the queue, its job #12 not yet run,
    as the season's own `/season complete` would. The pack names the job, not the season
    (#867): the season's refusal would name `/season complete`, which would itself be refused
    while its completion waits. The reply is the queue's refusal, telling the admin to let the
    job finish, the refusal is recorded in the log channel, and nothing is cleared.

    *command*: both are in hand when the admin runs /bot pack, which is refused at once, before
    any panel. *press*: neither is when the admin runs it and is offered its panel; both appear
    before the admin presses "📦 Pack", and the press is refused as the command would have
    been."""
    db_path = await _make_db(tmp_path)
    await _seed_config(db_path)

    async def season_and_job_in_hand() -> int:
        async with get_connection(db_path) as db:
            await db.execute(
                "INSERT INTO seasons (start_date, status, season_number, stage) "
                "VALUES ('2026-01-01', 'ACTIVE', 3, 'PENDING_COMPLETION')"
            )
            await db.commit()
        return await _seed_pending_job(db_path, stopped=False)

    bot = _packing_bot(db_path)
    cog = BotCog(bot)
    interaction = _refusable(bot, _interaction(channel_id=CONFIGURED_CHANNEL), "bot pack")
    interaction.edit_original_response = AsyncMock()

    if when == "command":
        job = await season_and_job_in_hand()
        before = await _queue_rows(db_path)
        assert await _pack(cog, interaction) is None
        reply = interaction.response.send_message.call_args.args[0]
    else:
        await _unwrap(cog.handle_pack)(cog, interaction)
        await _settle()
        offered = _panel_offered(interaction)
        assert offered is not None
        job = await season_and_job_in_hand()
        before = await _queue_rows(db_path)
        press = _a_press(bot, "bot pack")
        await offered[1].confirm.callback(press)
        await _settle()
        reply = _outcome(press)

    reason = (
        f"The bot does not leave a server while a lane holds a job: job #{job} on the queue is "
        "still to run. Let it finish, then pack again."
    )
    assert reply == f"⛔ {reason}"
    assert await bot.config_service.get_league_server_id() == SERVER_ID
    assert await _queue_rows(db_path) == before
    bot.scheduler_service.cancel_all.assert_not_called()
    assert await _audit_rows(db_path) == []
    assert _log_lines(bot) == [f"⛔ `/bot pack` refused for `admin` (<@7>) — {reason}"]


async def test_bot_pack_logs_while_the_log_channel_still_exists(tmp_path):
    """The one line a pack writes goes before it, while the log channel is still the league's.

    Once the pack has run there is no log channel to write to, so the line cannot report the
    pack as done (#482): it says the pack is under way and what it will clear. The admin runs
    /bot pack and presses "📦 Pack" on its panel; the line is written as the press packs.
    """
    db_path = await _make_db(tmp_path)
    await _seed_config(db_path)
    bot = _packing_bot(db_path)
    claimed_when_logged = []
    lines = []

    async def post_log(content):
        claimed_when_logged.append(await bot.config_service.get_league_server_id())
        lines.append(content)

    bot.output_router.post_log = AsyncMock(side_effect=post_log)
    cog = BotCog(bot)
    interaction = _refusable(bot, _interaction(channel_id=CONFIGURED_CHANNEL), "bot pack")

    press = await _pack(cog, interaction)

    assert claimed_when_logged == [SERVER_ID]
    [line] = lines
    assert line.startswith("`admin` (<@7>) | /bot pack | ")
    assert "Success" not in line, "the line is written before the pack has succeeded"
    assert re.search(r"under ?way", line), line
    assert "settings" in line and "roles" in line, "the line says what the pack will clear"
    assert await bot.config_service.get_league_server_id() is None
    reply = _outcome(press)
    assert "/bot init" in reply
    assert "buttons now refuse" in reply


def _logging_for_real(bot: MagicMock) -> Any:
    """Give *bot* the real log writer, reading the real configuration, and hand back the
    configured log channel, which records what it is sent."""
    from leaguebot.framework.services.posting.output_router import OutputRouter
    from tests.support.change_queue import text_channel

    channel = text_channel(CONFIGURED_LOG)
    bot.get_channel = MagicMock(side_effect={CONFIGURED_LOG: channel}.get)
    bot.output_router = OutputRouter(bot, bot.config_service, now=lambda: NOW)
    return channel


@pytest.mark.parametrize(
    "fails, served, recorded",
    [
        pytest.param("before its save", SERVER_ID, "the log channel", id="before its save"),
        pytest.param(
            "after its save",
            None,
            "the bot host's log",
            id="after its save",
        ),
    ],
)
async def test_a_bot_pack_that_fails_says_where_its_fault_is_recorded(
    tmp_path, fails, served, recorded
):
    """The admin runs /bot pack and presses "📦 Pack", and the pack fails. Where a module's part of
    it raises, before its save, nothing is cleared: the server is still claimed, and the reply
    names the log channel, which gets the failure's line. Where clearing the scheduled jobs raises,
    after its save, the server is no longer claimed and there is no log channel left: it gets no
    line, and the reply names the bot host's log."""
    db_path = await _make_db(tmp_path)
    await _seed_config(db_path)
    bot = _packing_bot(db_path)
    log_channel = _logging_for_real(bot)
    if fails == "before its save":
        bot.bot_packed.call = AsyncMock(side_effect=RuntimeError("a module's part"))
    else:
        bot.scheduler_service.cancel_all = MagicMock(side_effect=RuntimeError("the job store"))
    cog = BotCog(bot)

    press = await _pack(
        cog, _refusable(bot, _interaction(channel_id=CONFIGURED_CHANNEL), "bot pack")
    )

    assert await bot.config_service.get_league_server_id() == served
    reply = _outcome(press)
    assert reply.startswith("❌ `/bot pack` stopped on a fault in the bot")
    assert reply.endswith(f"The fault is recorded in {recorded}.")
    # The line the pack wrote as it began, then the failure's where there is a channel to take it.
    under_way, *after = log_channel.sent
    assert "Pack under way" in under_way
    assert [line.startswith("❌ `/bot pack` failed for `admin`") for line in after] == (
        [True] if served else []
    )


async def test_a_failure_reply_waits_a_second_at_most_for_the_database(tmp_path, monkeypatch):
    """A command fails on a configured server. The reply is worded by where the log goes, which the
    log writer reads from the settings in the database, and Discord gives an unanswered command
    three seconds: the one read made before the reply waits a second at most for a locked database,
    not the ordinary five."""
    from leaguebot.core.services.settings import config_service
    from leaguebot.framework.db.database import AUTOCOMPLETE_TIMEOUT_SECONDS
    from leaguebot.framework.utils.interaction_errors import report_failure

    db_path = await _make_db(tmp_path)
    await _seed_config(db_path)
    bot = _bot(db_path)
    _logging_for_real(bot)
    interaction = _interaction()
    interaction.client = bot
    waits: list[float | None] = []

    def recorded(path: str, *, timeout: float | None = None) -> Any:
        if not interaction.response.send_message.await_count:
            waits.append(timeout)
        return get_connection(path, timeout=timeout)

    monkeypatch.setattr(config_service, "get_connection", recorded)

    await report_failure(interaction, KeyError("x"), what="`/season approve`")

    assert waits == [AUTOCOMPLETE_TIMEOUT_SECONDS]
    reply = interaction.response.send_message.await_args.args[0]
    assert reply.endswith("The fault is recorded in the log channel.")


async def test_bot_pack_losing_a_race_to_a_new_season_says_so(tmp_path, monkeypatch):
    """The admin runs /bot pack and presses "📦 Pack"; season 4 is set up between the checks and
    the pack's own, and is in its Configuration: the press is told season 4 is under way and to
    abort it with `/season abort` first, the one command that ends it there (#867), and the log
    channel holds the line the pack wrote as it began, then the refusal."""
    from leaguebot.core.models.season import SeasonStage
    from leaguebot.core.services.upkeep import pack_service

    db_path = await _make_db(tmp_path)
    await _seed_config(db_path)

    async def refuse(*_args, **_kwargs):
        raise pack_service.PackRefused(4, SeasonStage.CONFIGURATION)

    monkeypatch.setattr(pack_service, "pack", refuse)
    bot = _packing_bot(db_path)
    cog = BotCog(bot)
    interaction = _refusable(bot, _interaction(channel_id=CONFIGURED_CHANNEL), "bot pack")

    press = await _pack(cog, interaction)

    reply = _outcome(press)
    assert reply == (
        "⛔ Season 4 is under way (stage: Configuration), so the bot cannot leave this server. "
        "Abort it with `/season abort` first."
    )
    # The line the pack wrote as it began, then the standard refusal (#482).
    lines = _log_lines(bot)
    assert len(lines) == 2
    assert lines[1] == f"⛔ `/bot pack` refused for `admin` (<@7>) — {_reason(reply)}"


async def test_bot_pack_losing_a_race_to_a_queued_job_names_the_job_not_a_season(
    tmp_path, monkeypatch
):
    """A change asked for after the command's own check has passed is caught by the pack's
    refusal inside its transaction (#439), and the admin is told of the job it would wait on,
    not of a season the league does not have: the reply names the job, on the queue (the league's lane), and says to let it finish,
    and the log channel records the refusal after the line the pack wrote as it began."""
    from leaguebot.core.services.upkeep import pack_service

    db_path = await _make_db(tmp_path)
    await _seed_config(db_path)
    packed = pack_service.pack
    jobs = []

    async def racing(*args, **kwargs):
        jobs.append(await _seed_pending_job(db_path, stopped=False))
        return await packed(*args, **kwargs)

    monkeypatch.setattr(pack_service, "pack", racing)
    bot = _packing_bot(db_path)
    cog = BotCog(bot)
    interaction = _refusable(bot, _interaction(channel_id=CONFIGURED_CHANNEL), "bot pack")

    press = await _pack(cog, interaction)

    [job] = jobs
    reply = _outcome(press)
    assert f"job #{job}" in reply
    assert "on the queue" in reply
    assert "finish" in reply
    assert "Season" not in reply and "season" not in reply
    assert await bot.config_service.get_league_server_id() == SERVER_ID
    assert [state for _, state in (await _queue_rows(db_path))[:1]] == ["QUEUED"]
    bot.scheduler_service.cancel_all.assert_not_called()
    lines = _log_lines(bot)
    assert len(lines) == 2
    assert lines[1] == f"⛔ `/bot pack` refused for `admin` (<@7>) — {_reason(reply)}"


async def test_bot_pack_is_audited_as_the_member_who_ran_it(tmp_path):
    """Issue #383. What the entry holds is the service's to pin; who it names and when, the change
    queue's time, are the cog's. The
    pack clears what the bot holds in memory through the bot's own hook for it, called once, and
    has each module clear its own rows through the bot's own hook for the pack, called once on the
    pack's connection (#283)."""
    db_path = await _make_db(tmp_path)
    await _seed_config(db_path)
    bot = _packing_bot(db_path)
    cog = BotCog(bot)

    await _pack(cog, _refusable(bot, _interaction(channel_id=CONFIGURED_CHANNEL), "bot pack"))

    (row,) = await _audit_rows(db_path)
    assert (row["change_type"], row["actor_id"]) == ("BOT_PACKED", 7)
    assert row["timestamp"] == NOW.isoformat()
    bot.in_memory_state_cleared.call.assert_called_once_with()
    bot.bot_packed.call.assert_awaited_once()
    (handed,) = bot.bot_packed.call.await_args.args
    assert isinstance(handed, aiosqlite.Connection)
    assert bot.bot_packed.call.await_args.kwargs == {}


async def test_bot_pack_offers_a_panel_and_clears_nothing_until_the_act_s_button(tmp_path):
    """The bot serves the league on server 4242, nothing in the queue and no season current. The
    admin (admin, id 7) runs /bot pack: nothing is cleared and nothing logged yet; the command
    answers with a private panel whose text names this server, the one it frees, and ends
    "**This cannot be undone.**", offering "📦 Pack" beside "Keep it", which lapses after two
    minutes. Another member (other, id 8) presses "📦 Pack" and then "Keep it": each press is
    told "⛔ Not your action.", seen by them alone, and one refusal line is logged for each; the
    panel stays open and the server is still the league's. The admin presses "📦 Pack": the
    panel closes reading "✅ Confirmed. The outcome follows." and the server is no longer the
    league's."""
    db_path = await _make_db(tmp_path)
    await _seed_config(db_path)
    bot = _packing_bot(db_path)
    cog = BotCog(bot)
    interaction = _refusable(bot, _interaction(channel_id=CONFIGURED_CHANNEL), "bot pack")
    interaction.edit_original_response = AsyncMock()

    await _unwrap(cog.handle_pack)(cog, interaction)
    await _settle()

    offered = _panel_offered(interaction)
    assert offered is not None
    text, view = offered
    assert text.endswith("**This cannot be undone.**"), text
    assert "server" in text.lower(), text
    assert view.confirm.label == "📦 Pack"
    assert view.cancel.label == "Keep it"
    assert view.timeout == 120
    assert await bot.config_service.get_league_server_id() == SERVER_ID
    assert _log_lines(bot) == []

    others = [_by_another_member(_a_press(bot, "bot pack")) for _ in range(2)]
    await view.confirm.callback(others[0])
    await view.cancel.callback(others[1])
    await _settle()

    for other in others:
        _refused_as_not_theirs(other)
    assert not view.is_finished()
    assert await bot.config_service.get_league_server_id() == SERVER_ID
    bot.scheduler_service.cancel_all.assert_not_called()
    lines = _log_lines(bot)
    assert len(lines) == 2 and all(
        line.startswith("⛔ ") and "refused for `other` (<@8>) — Not your action." in line
        for line in lines
    ), lines

    press = _a_press(bot, "bot pack")
    await view.confirm.callback(press)
    await _settle()

    assert press.response.edit_message.await_args.kwargs["content"] == (
        "✅ Confirmed. The outcome follows."
    ), press.response.edit_message.await_args
    assert await bot.config_service.get_league_server_id() is None


@pytest.mark.parametrize("ending", ["kept", "lapsed"])
async def test_bot_pack_left_unconfirmed_changes_nothing(tmp_path, ending):
    """The admin (admin, id 7) runs /bot pack and is offered its panel, then presses "Keep it" or
    leaves it to lapse. Kept, the panel closes reading "↩️ Kept. Nothing was done from
    this confirmation." and the log channel records "↩️ `/bot pack` cancelled by `admin` (<@7>)";
    lapsed, it closes saying nothing was done from it and to run `/bot pack` again if it is still
    needed, and the log records "⌛ `/bot pack` lapsed unconfirmed (started by `admin` (<@7>))".
    Beneath either line the log says the same, and claims nothing of how the league stands (#979).
    Either way the server is still the league's, no
    scheduled job is cancelled and nothing is audited."""
    db_path = await _make_db(tmp_path)
    await _seed_config(db_path)
    bot = _packing_bot(db_path)
    cog = BotCog(bot)
    interaction = _refusable(bot, _interaction(channel_id=CONFIGURED_CHANNEL), "bot pack")
    interaction.edit_original_response = AsyncMock()
    await _unwrap(cog.handle_pack)(cog, interaction)
    await _settle()
    offered = _panel_offered(interaction)
    assert offered is not None
    view = offered[1]

    if ending == "kept":
        press = _a_press(bot, "bot pack")
        await view.cancel.callback(press)
        closed = press.response.edit_message.await_args
        expected = "↩️ Kept. Nothing was done from this confirmation."
        line = "↩️ `/bot pack` cancelled by `admin` (<@7>)"
    else:
        await view.on_timeout()
        closed = interaction.edit_original_response.await_args
        expected = (
            "⏱️ This confirmation lapsed. Nothing was done from it. "
            "Run `/bot pack` again if it is still needed."
        )
        line = "⌛ `/bot pack` lapsed unconfirmed (started by `admin` (<@7>))"
    await _settle()

    assert closed.kwargs["content"] == expected, closed
    assert closed.kwargs["view"] is None
    assert await bot.config_service.get_league_server_id() == SERVER_ID
    bot.scheduler_service.cancel_all.assert_not_called()
    assert await _audit_rows(db_path) == []
    lines = _log_lines(bot)
    beneath = (
        "\n  Nothing was done from this confirmation. "
        "Run `/bot pack` again if it is still needed."
    )
    assert lines == [line + beneath]


async def _queue_open_note(
    db_path: str, token: str, *, stopped: bool, started: bool = True
) -> int:
    """A panel's open note, `confirmation.open` keyed by *token*, queued and not yet run, or
    *stopped* at its one job, having *started* or been stopped by its check while still queued;
    gives the job's number."""
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "INSERT INTO queued_changes (kind, dedup_key, origin, state, actor_id, actor_name, "
            "actor_display, what) VALUES ('confirmation.open', ?, 'BOT', ?, 7, 'admin', "
            "'admin', '`/bot pack`''s confirmation')",
            (f"confirmation.open:{token}", "RUNNING" if stopped and started else "QUEUED"),
        )
        cursor = await db.execute(
            "INSERT INTO queued_change_steps (change_id, position, name, tries, failing_since, "
            "last_failure) VALUES (?, 0, 'note_open', ?, ?, ?)",
            (
                cursor.lastrowid,
                7 if stopped else 0,
                "2026-10-01T12:00:00+00:00" if stopped else None,
                "Forbidden" if stopped else None,
            ),
        )
        await db.commit()
        return int(cursor.lastrowid)


@pytest.mark.parametrize(
    "whose, stopped, started, packs",
    [
        pytest.param("own", False, False, True, id="its-own-note-still-queued"),
        pytest.param("own", True, True, False, id="its-own-note-stopped"),
        pytest.param("own", True, False, False, id="its-own-note-stopped-by-its-check"),
        pytest.param("another", False, False, False, id="another-panel-s-note-queued"),
    ],
)
async def test_a_pack_passes_over_only_its_own_panel_s_queued_open_note(
    tmp_path, whose, stopped, started, packs
):
    """The admin (admin, id 7) runs /bot pack, and its panel's open note is asked of the queue,
    where it waits unrun; or the note waiting is another panel's; or the pack's own note stopped
    at its job, Discord having refused it, or stopped by its check while still queued. The admin presses "📦 Pack". Its own note still
    queued is passed over and dropped with the pack: the server is no longer the league's and no
    lane holds a job. Another panel's note, or its own stopped, holds the pack as any job does:
    the press is told the job by number, the server stays the league's and the note stays
    in the queue."""
    from leaguebot.framework.services.posting.open_confirmations import OPEN

    db_path = await _make_db(tmp_path)
    await _seed_config(db_path)
    bot = _packing_bot(db_path)
    jobs: list[int] = []

    async def ask(kind, payload, **_kwargs):
        if kind == OPEN:
            token = payload["token"] if whose == "own" else "another-panel"
            jobs.append(
                await _queue_open_note(db_path, token, stopped=stopped, started=started)
            )
        return 1

    bot.change_queue.ask = AsyncMock(side_effect=ask)
    cog = BotCog(bot)
    interaction = _refusable(bot, _interaction(channel_id=CONFIGURED_CHANNEL), "bot pack")

    press = await _pack(cog, interaction)

    assert press is not None
    [job] = jobs
    async with get_connection(db_path) as db:
        held = await (
            await db.execute(
                "SELECT COUNT(*) FROM queued_changes WHERE state IN ('QUEUED', 'RUNNING')"
            )
        ).fetchone()
    if packs:
        assert await bot.config_service.get_league_server_id() is None
        assert held[0] == 0
    else:
        assert await bot.config_service.get_league_server_id() == SERVER_ID
        assert f"job #{job}" in _outcome(press)
        assert held[0] == 1


async def test_a_pack_s_own_panel_is_not_noted_ended(tmp_path):
    """The admin (admin, id 7) runs /bot pack and presses "📦 Pack", and the pack goes through.
    Its panel's open note was asked of the queue; its end is never asked, the pack having
    cleared the queue and left the server: nothing of the old server is noted after a pack."""
    from leaguebot.framework.services.posting.open_confirmations import END, OPEN

    db_path = await _make_db(tmp_path)
    await _seed_config(db_path)
    bot = _packing_bot(db_path)
    cog = BotCog(bot)

    await _pack(cog, _refusable(bot, _interaction(channel_id=CONFIGURED_CHANNEL), "bot pack"))

    assert await bot.config_service.get_league_server_id() is None
    kinds = [call.args[0] for call in bot.change_queue.ask.await_args_list]
    assert OPEN in kinds
    assert END not in kinds


# ── /bot factory-reset ─────────────────────────────────────────────────────

OWNER_ID = 77


def _owner_interaction(user_id: int = OWNER_ID) -> MagicMock:
    """The server owner's command. Each direct message sent to the owner is a fresh message;
    every send, edit and delete of one is noted in order on `user.dm_log`, as (what, which, text),
    *which* counting the messages sent from 0."""
    interaction = _deferred(_interaction())
    interaction.user.id = user_id
    dm_log: list[tuple[str, int, str | None]] = []
    interaction.user.dm_log = dm_log

    async def send(content: str, **_kwargs: Any) -> MagicMock:
        which = sum(1 for what, _, _ in dm_log if what == "sent")
        dm_log.append(("sent", which, content))

        async def edit(*, content: str, **_kwargs: Any) -> None:
            dm_log.append(("edited", which, content))

        async def delete(**_kwargs: Any) -> None:
            dm_log.append(("deleted", which, None))

        return MagicMock(edit=AsyncMock(side_effect=edit), delete=AsyncMock(side_effect=delete))

    interaction.user.send = AsyncMock(side_effect=send)
    interaction.guild = MagicMock()
    interaction.guild.owner_id = OWNER_ID
    interaction.guild.get_channel = MagicMock(return_value=None)
    return interaction


def _resetting_bot(db_path: str, tmp_path) -> MagicMock:
    bot = _packing_bot(db_path)
    bot.scheduler_service._scheduler.running = False
    bot.scheduler_service.jobstore_path = str(tmp_path / "scheduler.db")
    bot.user.id = 1000
    # Asked before the wipe where the reset's closing line goes (#482): the configured log
    # channel, as the router reads it while the configuration is still there.
    bot.output_router.log_destination = AsyncMock(return_value=CONFIGURED_LOG)
    # The reset asks each module for every channel its settings hold, through the bot's own hook.
    sign_up_setting_channels_read(bot)
    # The hub's channel is checked against each module's, through the bot's own hook.
    sign_up_channel_uses_read(bot)
    return bot


def _owner_press(bot: MagicMock, interaction: MagicMock) -> MagicMock:
    """The press of a button on the panel *interaction* was offered, by the same member on the
    same server, not yet answered, answered by editing the panel as a panel closes in place."""
    press = _refusable(bot, _owner_interaction(), "bot factory-reset")
    press.user = interaction.user
    press.guild = interaction.guild
    press.response.edit_message = AsyncMock(side_effect=press.response.defer.side_effect)
    press.edit_original_response = AsyncMock()
    return press


async def _offer_reset(cog, interaction: MagicMock) -> Any | None:
    """Run /bot factory-reset as *interaction*, the guard kept: who may run this is the point of
    half these tests. Gives the view of the private panel it offered, or None where it refused at
    once, offering none."""
    interaction.edit_original_response = AsyncMock()
    await BotCog.handle_factory_reset.callback(cog, interaction)
    await _settle()
    offered = _panel_offered(interaction)
    return None if offered is None else offered[1]


async def _run(cog, interaction) -> MagicMock | None:
    """Run /bot factory-reset as *interaction*, and where it offers its panel press "💥 Erase
    everything" as the member who ran it, then wait for the clean-up to end. Gives the press, or
    None where the command refused at once."""
    view = await _offer_reset(cog, interaction)
    if view is None:
        return None
    press = _owner_press(cog.bot, interaction)
    await view.confirm.callback(press)
    await _settle()
    if cog._clean_up is not None:
        await cog._clean_up
    return press


def test_bot_factory_reset_is_the_server_owner_s_from_any_channel():
    from leaguebot.core.utils.channel_guard import CHANNEL_EXEMPT_ATTRIBUTE, SERVER_OWNER, TIER_ATTRIBUTE

    callback = BotCog.handle_factory_reset.callback
    assert getattr(callback, TIER_ATTRIBUTE) == SERVER_OWNER
    assert getattr(callback, CHANNEL_EXEMPT_ATTRIBUTE) is True


async def test_bot_factory_reset_refuses_an_administrator_who_is_not_the_owner(tmp_path):
    """Whatever roles or permissions they hold: the owner is the only way in."""
    db_path = await _make_db(tmp_path)
    await _seed_config(db_path)
    cog = BotCog(_resetting_bot(db_path, tmp_path))
    interaction = _owner_interaction(user_id=OWNER_ID + 1)
    interaction.user.guild_permissions = discord.Permissions(administrator=True)
    interaction.user.roles = [_role(CONFIGURED_ADMIN_ROLE)]
    # The guard answers before the command defers: the interaction is still unanswered, and
    # its client is the bot, whose log channel a refusal is recorded in.
    interaction.response.is_done = MagicMock(return_value=False)
    interaction.client = cog.bot

    assert await _run(cog, interaction) is None

    assert "owner" in interaction.response.send_message.call_args.args[0]
    assert await ConfigService(db_path).get_league_server_id() == SERVER_ID


@pytest.mark.parametrize(
    "configured",
    [
        pytest.param(True, id="configured"),
        pytest.param(False, id="never set up"),
    ],
)
async def test_bot_factory_reset_erases_nothing_without_a_backup(
    tmp_path, monkeypatch, configured
):
    """A backup that cannot be taken is a fault in the bot, so the reset is a failure, not a
    refusal (owner, 2026-09-29): the standard failure reply stating that nothing was erased, with
    no raw error in Discord, and a failure line in the log channel, whose configuration is still
    there to find it (#482). The owner runs /bot factory-reset and presses "💥 Erase everything";
    the failure answers the press. On a bot never set up there is no log channel, and the reply
    names the bot host's log instead."""
    from leaguebot.core.services.upkeep import backup_service, factory_reset_service
    from leaguebot.framework.utils.interaction_errors import failure_reply

    def fail(*_args, **_kwargs):
        raise backup_service.BackupFault("the disk is full")

    monkeypatch.setattr(factory_reset_service, "take_backup", fail)
    db_path = await _make_db(tmp_path)
    if configured:
        await _seed_config(db_path)
    bot = _resetting_bot(db_path, tmp_path)
    if not configured:
        bot.output_router.log_destination = AsyncMock(return_value=None)
    cog = BotCog(bot)
    interaction = _refusable(bot, _owner_interaction(), "bot factory-reset")

    press = await _run(cog, interaction)

    reply = _outcome(press)
    assert reply == failure_reply(
        "`/bot factory-reset`",
        "Nothing was erased: the backup could not be taken.",
        recorded="the log channel" if configured else "the bot host's log",
    )
    assert "the disk is full" not in reply
    [line] = _log_lines(bot)
    assert line.startswith(
        f"❌ `/bot factory-reset` failed for `admin` (<@{OWNER_ID}>) — the bot hit an internal fault."
    )
    assert "the disk is full" not in line
    assert await ConfigService(db_path).get_league_server_id() == (
        SERVER_ID if configured else None
    )
    assert cog._clean_up is None
    interaction.user.send.assert_not_awaited()


async def test_bot_factory_reset_backs_up_then_wipes_then_reports_by_dm(tmp_path):
    """The owner runs /bot factory-reset and presses "💥 Erase everything". The backup is named by
    the change queue's time. The wipe clears what the bot holds in memory through the bot's own
    hook for it, called once. The press is told the backup's name and that progress comes by
    direct message. Once the clean-up ends, its closing report reaches the owner as a new direct
    message, which notifies, and only then is the progress message deleted (#872). The log
    channel's closing line, "Clean-up finished", is posted once, after the closing report."""
    db_path = await _make_db(tmp_path)
    await _seed_config(db_path)
    bot = _resetting_bot(db_path, tmp_path)
    cog = BotCog(bot)
    interaction = _owner_interaction()
    bot.output_router.post_log = AsyncMock(
        side_effect=lambda line, **_kwargs: interaction.user.dm_log.append(("logged", -1, line))
        or True
    )

    press = await _run(cog, interaction)

    backups = sorted(p.name for p in tmp_path.iterdir() if ".factory-" in p.name)
    assert backups == ["test.factory-20261022T120000Z.db"]
    assert await ConfigService(db_path).get_league_server_id() is None
    bot.scheduler_service.cancel_all.assert_called_once_with()
    reply = _outcome(press)
    assert backups[0] in reply
    assert "direct message" in reply
    bot.in_memory_state_cleared.call.assert_called_once_with()
    dm_log = interaction.user.dm_log
    sent = [(which, text) for what, which, text in dm_log if what == "sent"]
    assert [which for which, _ in sent] == [0, 1]
    assert sent[0][1] == "🧹 Factory reset: starting the Discord clean-up."
    assert sent[1][1].startswith("✅ Factory reset: Discord cleaned up")
    assert [entry for entry in dm_log if entry[0] == "deleted"] == [("deleted", 0, None)]
    assert dm_log.index(("deleted", 0, None)) > dm_log.index(("sent", 1, sent[1][1]))
    assert not any(
        what == "edited" and str(text).startswith("✅") for what, _, text in dm_log
    )
    [logged] = [i for i, (what, _, _) in enumerate(dm_log) if what == "logged"]
    assert "/bot factory-reset | Clean-up finished\n" in str(dm_log[logged][2])
    assert logged > dm_log.index(("sent", 1, sent[1][1]))


@pytest.mark.parametrize(
    "test_mode",
    [
        pytest.param(1, id="on"),
        pytest.param(0, id="off"),
    ],
)
async def test_the_factory_reset_reply_names_the_restart_for_driver_under_test_mode(
    tmp_path, test_mode
):
    """The league's test mode is *test_mode* as the owner factory-resets it. The `/driver` and
    `/signup` commands are not swapped after a reset (#600, D9): with test mode on, the reply ends
    saying they will show correctly once the bot is restarted; with it off, the reply says nothing
    of them."""
    db_path = await _make_db(tmp_path)
    await _seed_config(db_path, test_mode=test_mode)
    cog = BotCog(_resetting_bot(db_path, tmp_path))
    interaction = _owner_interaction()

    press = await _run(cog, interaction)

    reply = _outcome(press)
    assert reply.endswith("\n" + _DRIVER_RESTART) is bool(test_mode)
    assert ("/driver" in reply) is ("/signup" in reply) is bool(test_mode)


async def test_bot_factory_reset_reports_to_the_log_where_dms_are_closed(tmp_path, caplog):
    """The owner, whose direct messages are closed, runs /bot factory-reset and presses "💥 Erase
    everything": the press is told progress goes to the host's log, and the league is erased.
    The closing report goes to the host's log too, and no direct message is tried for it: the
    owner was messaged once, at the start, and refused (#872)."""
    caplog.set_level(logging.INFO, logger="leaguebot.core.cogs.bot_cog")
    db_path = await _make_db(tmp_path)
    await _seed_config(db_path)
    cog = BotCog(_resetting_bot(db_path, tmp_path))
    interaction = _owner_interaction()
    interaction.user.send = AsyncMock(
        side_effect=discord.Forbidden(MagicMock(status=403, reason="Forbidden"), "closed")
    )

    press = await _run(cog, interaction)

    assert "host's log" in _outcome(press)
    assert await ConfigService(db_path).get_league_server_id() is None
    assert any(
        record.getMessage().startswith("factory reset: ✅ Factory reset: Discord cleaned up")
        for record in caplog.records
        if record.name == "leaguebot.core.cogs.bot_cog"
    ), [record.getMessage() for record in caplog.records]
    interaction.user.send.assert_awaited_once()


async def test_a_clean_up_that_breaks_says_where_it_stopped(tmp_path, monkeypatch):
    """The clean-up breaks on a fault in the bot while deleting #race-control. The progress
    message was edited to name #race-control before the fault; the closing report then reaches
    the owner as a new direct message saying it stopped, at that channel, and the kind of fault
    in plain words, never the error's own text; and the progress message is deleted after it
    (#872). The log channel's closing line, "Clean-up stopped part-way", is posted once, after
    the closing report."""
    from leaguebot.core.services.upkeep import factory_reset_service
    from leaguebot.framework.utils.interaction_errors import describe_fault

    clean_discord = factory_reset_service.clean_discord
    fault = RuntimeError("gateway lost")
    channel = MagicMock()
    channel.name = "race-control"
    channel.delete = AsyncMock(side_effect=fault)

    async def broken(guild, bot_user_id, _targets, report, *, now):
        guild.get_channel = MagicMock(return_value=channel)
        await clean_discord(
            guild, bot_user_id, factory_reset_service.DiscordTargets(created=(40,), channels=()),
            report, now=now,
        )

    monkeypatch.setattr(factory_reset_service, "clean_discord", broken)
    db_path = await _make_db(tmp_path)
    await _seed_config(db_path)
    bot = _resetting_bot(db_path, tmp_path)
    cog = BotCog(bot)
    interaction = _owner_interaction()
    bot.output_router.post_log = AsyncMock(
        side_effect=lambda line, **_kwargs: interaction.user.dm_log.append(("logged", -1, line))
        or True
    )

    await _run(cog, interaction)

    dm_log = interaction.user.dm_log
    [logged] = [i for i, (what, _, _) in enumerate(dm_log) if what == "logged"]
    assert "/bot factory-reset | Clean-up stopped part-way\n" in str(dm_log[logged][2])
    del dm_log[logged]
    assert logged == len(dm_log), "the closing line is posted after the closing report"
    edits = [text for what, which, text in dm_log if what == "edited" and which == 0]
    assert edits and "#race-control" in str(edits[-1])
    assert not str(edits[-1]).startswith("⛔")
    sent = [text for what, _, text in dm_log if what == "sent"]
    assert len(sent) == 2
    last = str(sent[-1])
    assert dm_log[-2:] == [("sent", 1, last), ("deleted", 0, None)]
    assert last.startswith("⛔")
    assert "stopped" in last
    assert "#race-control" in last
    assert describe_fault(fault) in last
    assert "gateway lost" not in last


async def test_a_clean_up_cut_short_leaves_the_progress_message_naming_where_it_stopped(
    tmp_path, monkeypatch
):
    """The owner runs /bot factory-reset and presses "💥 Erase everything". The clean-up edits
    the progress direct message to name #race-control, and is cut short while deleting it, as
    when the bot is shut down mid-clean-up. No closing report is sent and the progress message is
    not deleted: it still names #race-control, the one record of where the clean-up stopped
    (#872)."""
    import asyncio
    import contextlib

    from leaguebot.core.services.upkeep import factory_reset_service

    clean_discord = factory_reset_service.clean_discord
    deleting = asyncio.Event()

    async def held(**_kwargs: Any) -> None:
        deleting.set()
        await asyncio.Event().wait()

    channel = MagicMock()
    channel.name = "race-control"
    channel.delete = AsyncMock(side_effect=held)

    async def cut_short(guild, bot_user_id, _targets, report, *, now):
        guild.get_channel = MagicMock(return_value=channel)
        return await clean_discord(
            guild, bot_user_id, factory_reset_service.DiscordTargets(created=(40,), channels=()),
            report, now=now,
        )

    monkeypatch.setattr(factory_reset_service, "clean_discord", cut_short)
    db_path = await _make_db(tmp_path)
    await _seed_config(db_path)
    cog = BotCog(_resetting_bot(db_path, tmp_path))
    interaction = _owner_interaction()
    view = await _offer_reset(cog, interaction)
    assert view is not None
    await view.confirm.callback(_owner_press(cog.bot, interaction))
    await asyncio.wait_for(deleting.wait(), timeout=5)

    cog._clean_up.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await cog._clean_up
    await _settle()

    dm_log = interaction.user.dm_log
    assert [text for what, _, text in dm_log if what == "sent"] == [
        "🧹 Factory reset: starting the Discord clean-up."
    ]
    assert not any(what == "deleted" for what, _, _ in dm_log)
    edits = [text for what, which, text in dm_log if what == "edited" and which == 0]
    assert edits and "now deleting #race-control." in str(edits[-1])


@pytest.mark.parametrize(
    "refused",
    [
        pytest.param("closing-dm", id="closing-dm-refused"),
        pytest.param("delete", id="progress-delete-refused"),
        pytest.param("already-gone", id="progress-already-deleted"),
    ],
)
async def test_a_factory_reset_closing_report_discord_refuses_still_leaves_the_owner_told(
    tmp_path, caplog, refused
):
    """The owner runs /bot factory-reset, presses "💥 Erase everything", and the progress direct
    message opens. As the clean-up ends, Discord refuses one step of the closing report (#872):

    *closing-dm*: the new direct message carrying the `✅` report is refused. The progress message
    is edited to the report instead and kept, and the host's log carries a warning.
    *delete*: the progress message cannot be deleted. The `✅` report still arrives as a new
    direct message, the progress message is left as it is, and the host's log carries a warning.
    *already-gone*: the owner deleted the progress message already. The `✅` report arrives as a
    new direct message and no warning is logged.

    Either way the league is erased and the closing line is posted in the log channel."""
    caplog.set_level(logging.INFO, logger="leaguebot.core.cogs.bot_cog")
    db_path = await _make_db(tmp_path)
    await _seed_config(db_path)
    bot = _resetting_bot(db_path, tmp_path)
    cog = BotCog(bot)
    interaction = _owner_interaction()
    send = interaction.user.send.side_effect
    messages: list[MagicMock] = []

    async def refusing(content: str, **kwargs: Any) -> MagicMock:
        if refused == "closing-dm" and content.startswith("✅"):
            raise discord.Forbidden(MagicMock(status=403, reason="Forbidden"), "closed")
        message = await send(content, **kwargs)
        messages.append(message)
        if refused == "delete":
            message.delete.side_effect = discord.Forbidden(
                MagicMock(status=403, reason="Forbidden"), "Missing Access"
            )
        elif refused == "already-gone":
            message.delete.side_effect = discord.NotFound(
                MagicMock(status=404, reason="Not Found"), "Unknown Message"
            )
        return message

    interaction.user.send.side_effect = refusing

    await _run(cog, interaction)

    dm_log = interaction.user.dm_log
    edits = [text for what, which, text in dm_log if what == "edited" and which == 0]
    sent = [text for what, _, text in dm_log if what == "sent"]
    warnings = [
        record.getMessage()
        for record in caplog.records
        if record.name == "leaguebot.core.cogs.bot_cog"
        and record.levelno == logging.WARNING
        and "the league was erased" not in record.getMessage()
    ]
    assert interaction.user.send.await_count == 2
    assert not any(what == "deleted" for what, _, _ in dm_log)
    if refused in ("delete", "already-gone"):
        assert messages[0].delete.await_count == 1
    if refused == "closing-dm":
        assert sent == ["🧹 Factory reset: starting the Discord clean-up."]
        assert str(edits[-1]).startswith("✅ Factory reset: Discord cleaned up")
    else:
        assert len(sent) == 2 and str(sent[1]).startswith("✅ Factory reset: Discord cleaned up")
        assert not any(str(text).startswith("✅") for text in edits)
    if refused == "already-gone":
        assert warnings == []
    else:
        assert warnings, "the refusal is warned of on the host"
    assert await ConfigService(db_path).get_league_server_id() is None
    [call] = bot.output_router.post_log.await_args_list
    assert "/bot factory-reset | Clean-up finished" in str(call.args[0])


@pytest.mark.parametrize(
    ("ending", "closing_line"),
    [
        pytest.param("finished", "Clean-up finished", id="clean-up-finished"),
        pytest.param("stopped", "Clean-up stopped part-way", id="clean-up-stopped-part-way"),
    ],
)
async def test_a_closing_report_lost_to_a_dropped_connection_still_leaves_the_closing_line(
    tmp_path, monkeypatch, caplog, ending, closing_line
):
    """The owner runs /bot factory-reset, presses "💥 Erase everything", and the progress direct
    message opens. The clean-up *ending* (finishes, or is stopped part-way by a fault it
    catches), and sending the owner's closing report fails on a dropped connection, a fault that
    is not Discord's refusal (#872). The log channel still gets its closing line, *closing_line*,
    the reset's one audit record; the dropped connection reaches the host's log; and the
    progress message is left as it was, neither edited to the report nor deleted."""
    import aiohttp

    caplog.set_level(logging.INFO)
    db_path = await _make_db(tmp_path)
    await _seed_config(db_path)
    bot = _resetting_bot(db_path, tmp_path)
    _clean_up_ending(monkeypatch, bot, ending)
    cog = BotCog(bot)
    interaction = _owner_interaction()
    send = interaction.user.send.side_effect
    dropped = aiohttp.ServerDisconnectedError()

    async def dropping(content: str, **kwargs: Any) -> MagicMock:
        if content.startswith(("✅", "⛔")):
            raise dropped
        return await send(content, **kwargs)

    interaction.user.send.side_effect = dropping

    await _run(cog, interaction)

    assert interaction.user.send.await_count == 2
    assert interaction.user.dm_log == [
        ("sent", 0, "🧹 Factory reset: starting the Discord clean-up.")
    ]
    [call] = bot.output_router.post_log.await_args_list
    assert f"/bot factory-reset | {closing_line}\n" in str(call.args[0])
    assert any(
        record.levelno >= logging.ERROR and record.exc_info and record.exc_info[1] is dropped
        for record in caplog.records
    ), [record.getMessage() for record in caplog.records]
    assert await ConfigService(db_path).get_league_server_id() is None


@pytest.mark.parametrize("when", ["command", "press"])
async def test_a_second_factory_reset_waits_for_the_first_clean_up(tmp_path, when):
    """The league is set up on server 4242, and a first reset's clean-up is still running.

    *command*: it is running when the owner (admin, id 77) runs /bot factory-reset again, which
    is refused at once, offering no panel. *press*: none is running when the owner runs it and is
    offered its panel; one begins before the owner presses "💥 Erase everything", and the press
    is judged again and refused as the command would have been (#830).

    Either way the reply says it is still cleaning up, the refusal is the one line in the log
    channel, no backup is taken and the server is still the league's."""
    import asyncio

    db_path = await _make_db(tmp_path)
    await _seed_config(db_path)
    bot = _resetting_bot(db_path, tmp_path)
    cog = BotCog(bot)
    interaction = _refusable(bot, _owner_interaction(), "bot factory-reset")
    clean_up = asyncio.get_running_loop().create_future()

    try:
        if when == "command":
            cog._clean_up = clean_up
            assert await _offer_reset(cog, interaction) is None
            reply = interaction.response.send_message.call_args.args[0]
        else:
            view = await _offer_reset(cog, interaction)
            assert view is not None
            cog._clean_up = clean_up
            press = _owner_press(bot, interaction)
            await view.confirm.callback(press)
            await _settle()
            reply = _outcome(press)
    finally:
        clean_up.cancel()

    assert reply == "⛔ A factory reset is still cleaning up Discord. Wait for it to finish."
    assert _backups(tmp_path) == []
    assert await ConfigService(db_path).get_league_server_id() == SERVER_ID
    assert _log_lines(bot) == [
        f"⛔ `/bot factory-reset` refused for `admin` (<@{OWNER_ID}>) — {_reason(reply)}"
    ]


def _backups(tmp_path) -> list[str]:
    """The names of the factory reset's backups beside the live database."""
    return sorted(p.name for p in tmp_path.iterdir() if ".factory-" in p.name)


async def test_bot_factory_reset_offers_a_panel_and_erases_nothing_until_the_act_s_button(
    tmp_path,
):
    """The league is set up on server 4242. Its owner (admin, id 77) runs /bot factory-reset:
    no backup is taken, nothing is erased and nothing logged yet; the command answers with a
    private panel whose text says the league will be erased, every team but Reserve, and ends
    "**This cannot be undone.**", offering "💥 Erase everything" beside "Keep it", which lapses after two minutes;
    its open note is asked of the queue, so a restart before it is answered records it lapsed.
    Another member (other, id 8) presses "💥 Erase everything" and then "Keep it": each press is
    told "⛔ Not your action.", seen by them alone, and one refusal line is logged for each; no
    backup is taken, nothing is erased and the panel stays open. The owner presses "💥 Erase
    everything": the panel closes reading "✅ Confirmed. The outcome follows.", a backup is taken and the
    league is erased."""
    from leaguebot.framework.services.posting.open_confirmations import OPEN

    db_path = await _make_db(tmp_path)
    await _seed_config(db_path)
    bot = _resetting_bot(db_path, tmp_path)
    cog = BotCog(bot)
    interaction = _owner_interaction()

    view = await _offer_reset(cog, interaction)

    assert view is not None
    text, _view = _panel_offered(interaction)
    assert text.endswith("**This cannot be undone.**"), text
    assert "erase" in text.lower() and "league" in text.lower(), text
    assert "every team but Reserve" in text, text
    assert view.confirm.label == "💥 Erase everything"
    assert view.cancel.label == "Keep it"
    assert view.timeout == 120
    assert OPEN in [call.args[0] for call in bot.change_queue.ask.await_args_list]
    assert _backups(tmp_path) == []
    assert await ConfigService(db_path).get_league_server_id() == SERVER_ID
    assert _log_lines(bot) == []

    others = [_by_another_member(_owner_press(bot, interaction)) for _ in range(2)]
    await view.confirm.callback(others[0])
    await view.cancel.callback(others[1])
    await _settle()

    for other in others:
        _refused_as_not_theirs(other)
    assert not view.is_finished()
    assert cog._clean_up is None
    assert _backups(tmp_path) == []
    assert await ConfigService(db_path).get_league_server_id() == SERVER_ID
    lines = _log_lines(bot)
    assert len(lines) == 2 and all(
        line.startswith("⛔ ") and "refused for `other` (<@8>) — Not your action." in line
        for line in lines
    ), lines

    press = _owner_press(bot, interaction)
    await view.confirm.callback(press)
    await _settle()
    if cog._clean_up is not None:
        await cog._clean_up

    assert press.response.edit_message.await_args.kwargs["content"] == (
        "✅ Confirmed. The outcome follows."
    ), press.response.edit_message.await_args
    assert _backups(tmp_path) == ["test.factory-20261022T120000Z.db"]
    assert await ConfigService(db_path).get_league_server_id() is None


@pytest.mark.parametrize("ending", ["kept", "lapsed"])
async def test_bot_factory_reset_left_unconfirmed_changes_nothing(tmp_path, ending):
    """The owner (admin, id 77) runs /bot factory-reset and is offered its panel, then presses
    "Keep it" or leaves it to lapse. Kept, the panel closes reading "↩️ Kept. Nothing was
    done from this confirmation." and the log channel records "↩️ `/bot factory-reset` cancelled
    by `admin` (<@77>)"; lapsed, it closes saying nothing was done from it and to run `/bot
    factory-reset` again if it is still needed, and the log records "⌛ `/bot factory-reset` lapsed
    unconfirmed (started by `admin` (<@77>))". Beneath either line the log says the same, and
    claims nothing of how the league stands (#979). Either way no backup is taken, the league is still configured and no scheduled job is cancelled."""
    db_path = await _make_db(tmp_path)
    await _seed_config(db_path)
    bot = _resetting_bot(db_path, tmp_path)
    cog = BotCog(bot)
    interaction = _owner_interaction()
    view = await _offer_reset(cog, interaction)
    assert view is not None

    if ending == "kept":
        press = _owner_press(bot, interaction)
        await view.cancel.callback(press)
        closed = press.response.edit_message.await_args
        expected = "↩️ Kept. Nothing was done from this confirmation."
        line = f"↩️ `/bot factory-reset` cancelled by `admin` (<@{OWNER_ID}>)"
    else:
        await view.on_timeout()
        closed = interaction.edit_original_response.await_args
        expected = (
            "⏱️ This confirmation lapsed. Nothing was done from it. "
            "Run `/bot factory-reset` again if it is still needed."
        )
        line = f"⌛ `/bot factory-reset` lapsed unconfirmed (started by `admin` (<@{OWNER_ID}>))"
    await _settle()

    assert closed.kwargs["content"] == expected, closed
    assert closed.kwargs["view"] is None
    assert _backups(tmp_path) == []
    assert await ConfigService(db_path).get_league_server_id() == SERVER_ID
    bot.scheduler_service.cancel_all.assert_not_called()
    assert cog._clean_up is None
    lines = _log_lines(bot)
    beneath = (
        "\n  Nothing was done from this confirmation. "
        "Run `/bot factory-reset` again if it is still needed."
    )
    assert lines == [line + beneath]


@pytest.mark.parametrize("ending", ["kept", "lapsed"])
async def test_a_factory_reset_cancel_with_no_configuration_goes_to_the_host_log(
    tmp_path, caplog, ending
):
    """Nothing is configured: the bot was packed, or never set up. The server's owner (admin, id
    77) runs /bot factory-reset and is offered its panel, then presses "Keep it" or leaves it to
    lapse. Nothing is erased and no backup is taken; with no log channel of the league's to
    write to, nothing is written to any channel, and the host's log records the cancel or the
    lapse, naming the command and the owner."""
    caplog.set_level(logging.INFO)
    db_path = await _make_db(tmp_path)
    bot = _resetting_bot(db_path, tmp_path)
    bot.output_router.log_destination = AsyncMock(return_value=None)
    cog = BotCog(bot)
    interaction = _owner_interaction()
    view = await _offer_reset(cog, interaction)
    assert view is not None

    if ending == "kept":
        await view.cancel.callback(_owner_press(bot, interaction))
    else:
        await view.on_timeout()
    await _settle()

    assert _backups(tmp_path) == []
    bot.output_router.post_log.assert_not_awaited()
    owner = re.compile(rf"(?<!\d){OWNER_ID}(?!\d)")
    word = "cancelled" if ending == "kept" else "lapsed"
    assert any(
        record.levelno >= logging.INFO
        and "/bot factory-reset" in record.getMessage()
        and word in record.getMessage()
        and owner.search(record.getMessage())
        for record in caplog.records
    ), [record.getMessage() for record in caplog.records]


@pytest.mark.parametrize(
    "claimed,button",
    [
        pytest.param(False, "confirm", id="unclaimed-erase"),
        pytest.param(
            False,
            "cancel",
            id="unclaimed-keep",
        ),
        pytest.param(True, "confirm", id="another-server"),
    ],
)
async def test_a_factory_reset_panel_answers_a_press_while_no_server_is_claimed(
    tmp_path, caplog, claimed, button
):
    """Each press goes through the panel's own `interaction_check`, as discord.py runs it, before
    its button's callback.

    No server is claimed: the bot was packed. The server's owner (admin, id 77) runs /bot
    factory-reset and is offered its panel. A press of "💥 Erase everything" is admitted, and a
    backup is taken and the league erased; a press of "Keep it" is admitted, nothing is erased,
    nothing is written to any channel, and the host's log records the cancel, naming the command
    and the owner.

    Server 4242 is the league's: the same press, made from server 5555, is refused by the check,
    told "⛔ This bot serves another server's league and takes no commands here." seen by its
    member alone; no backup is taken, the panel stays open and the server is still the league's.
    """
    from leaguebot.framework.utils.league_server import REFUSAL

    caplog.set_level(logging.INFO)
    db_path = await _make_db(tmp_path)
    if claimed:
        await _seed_config(db_path)
    bot = _resetting_bot(db_path, tmp_path)
    bot.league_settings = bot.config_service
    if not claimed:
        bot.output_router.log_destination = AsyncMock(return_value=None)
    cog = BotCog(bot)
    interaction = _owner_interaction()
    view = await _offer_reset(cog, interaction)
    assert view is not None
    press = _owner_press(bot, interaction)
    if claimed:
        press.guild_id = 5555

    admitted = await view.interaction_check(press)

    if claimed:
        assert admitted is False
        said = press.response.send_message.await_args
        assert said is not None and said.args[0] == REFUSAL, said
        assert said.kwargs.get("ephemeral") is True
        assert not view.is_finished()
        assert _backups(tmp_path) == []
        assert await ConfigService(db_path).get_league_server_id() == SERVER_ID
        return

    assert admitted is True
    await getattr(view, button).callback(press)
    await _settle()
    if cog._clean_up is not None:
        await cog._clean_up

    if button == "confirm":
        assert press.response.edit_message.await_args.kwargs["content"] == (
            "✅ Confirmed. The outcome follows."
        ), press.response.edit_message.await_args
        assert _backups(tmp_path) == ["test.factory-20261022T120000Z.db"]
        bot.scheduler_service.cancel_all.assert_called_once_with()
    else:
        closed = press.response.edit_message.await_args
        assert closed.kwargs["content"] == (
            "↩️ Kept. Nothing was done from this confirmation."
        ), closed
        assert _backups(tmp_path) == []
        bot.output_router.post_log.assert_not_awaited()
        owner = re.compile(rf"(?<!\d){OWNER_ID}(?!\d)")
        assert any(
            record.levelno >= logging.INFO
            and "/bot factory-reset" in record.getMessage()
            and "cancelled" in record.getMessage()
            and owner.search(record.getMessage())
            for record in caplog.records
        ), [record.getMessage() for record in caplog.records]


@pytest.mark.parametrize(
    "command",
    [
        "pack",
        "factory-reset",
    ],
)
async def test_a_panel_held_for_the_start_up_catch_up_comes_as_a_follow_up_and_closes_there(
    tmp_path, command
):
    """The bot has just restarted and is still catching up, so the command waits out the hold,
    Discord showing "thinking…". The league admin (admin, id 7) runs /bot pack, or the server's
    owner (admin, id 77) /bot factory-reset: once the hold ends, the private panel comes as a
    follow-up to the deferred command, posted so that it can be edited later, and nothing is
    sent through the command's own response. Left to lapse, that follow-up is the message that
    closes, saying nothing was done from it and to run the command again if it is still needed,
    with its buttons gone, and the server is still the league's."""
    from tests.support.change_queue import response_in_its_slot

    db_path = await _make_db(tmp_path)
    await _seed_config(db_path)
    if command == "pack":
        bot = _packing_bot(db_path)
        interaction = _refusable(bot, _interaction(channel_id=CONFIGURED_CHANNEL), "bot pack")
        # The tier guard stripped, the wait for the catch-up kept.
        callback = BotCog.handle_pack.callback.__wrapped__
    else:
        bot = _resetting_bot(db_path, tmp_path)
        interaction = _refusable(bot, _owner_interaction(), "bot factory-reset")
        callback = BotCog.handle_factory_reset.callback
    bot.change_queue.wait_out_the_hold = AsyncMock(return_value=True)
    panel = MagicMock(edit=AsyncMock())
    interaction.followup.send = AsyncMock(return_value=panel)
    interaction.edit_original_response = AsyncMock()
    cog = BotCog(bot)

    await callback(cog, response_in_its_slot(interaction))
    await _settle()

    interaction.response.send_message.assert_not_awaited()
    sent = interaction.followup.send.await_args
    assert sent.kwargs.get("view") is not None, sent
    assert sent.kwargs.get("ephemeral") is True, sent
    assert sent.kwargs.get("wait") is True, sent

    await sent.kwargs["view"].on_timeout()
    await _settle()

    closed = panel.edit.await_args
    assert closed.kwargs["content"] == (
        "⏱️ This confirmation lapsed. Nothing was done from it. "
        f"Run `/bot {command}` again if it is still needed."
    ), closed
    assert closed.kwargs["view"] is None
    interaction.edit_original_response.assert_not_awaited()
    assert await ConfigService(db_path).get_league_server_id() == SERVER_ID


# ── /bot factory-reset's closing line (#482) ───────────────────────────────
#
# A reset that goes ahead leaves one line in the log channel, posted once its clean-up has
# ended, however it ended (owner, 2026-09-29: "One line after clean-up"). The wipe takes the
# configuration with it, so the cog asks the router where the log goes before the wipe and
# hands that back with the line.


def _clean_up_ending(monkeypatch, bot: MagicMock, ending: str) -> dict:
    """Make the Discord clean-up end as *ending* says, noting how many log lines stood as it ran.

    "finished" cleans everything, "faults" finishes with a channel it could not clear, and
    "stopped" breaks part-way on something it did not expect.
    """
    from leaguebot.core.services.upkeep import factory_reset_service

    seen: dict = {}

    async def clean(guild, bot_user_id, targets, report, **kwargs):
        seen["lines_while_cleaning"] = bot.output_router.post_log.await_count
        seen["now"] = kwargs.get("now")
        if ending == "stopped":
            raise RuntimeError("gateway lost")
        outcome = factory_reset_service.CleanOutcome(
            total=2, done=2, channels_deleted=1, messages_deleted=5
        )
        if ending == "faults":
            outcome.faults.append("#race-log could not be cleared: 403 Forbidden")
        return outcome

    monkeypatch.setattr(factory_reset_service, "clean_discord", clean)
    return seen


def _asked_before_the_wipe(bot: MagicMock, db_path: str, answer: int | None) -> dict:
    """Answer where the log goes with *answer*, noting whether the league was still configured."""
    seen: dict = {}

    async def destination():
        seen["configured_when_asked"] = await ConfigService(db_path).get_league_server_id()
        return answer

    bot.output_router.log_destination = AsyncMock(side_effect=destination)
    return seen


async def _pending_rows(db_path: str) -> int:
    async with get_connection(db_path) as db:
        cursor = await db.execute("SELECT COUNT(*) FROM pending_messages")
        (count,) = await cursor.fetchone()
    return count


@pytest.mark.parametrize(
    "ending",
    [
        pytest.param(
            "finished",
            id="clean-up-finished",
        ),
        pytest.param(
            "faults",
            id="clean-up-finished-with-faults",
        ),
        pytest.param(
            "stopped",
            id="clean-up-stopped-part-way",
        ),
    ],
)
async def test_a_factory_reset_that_goes_ahead_posts_one_line_once_its_clean_up_ends(
    tmp_path, monkeypatch, ending
):
    """One line, to the log channel found before the wipe, posted after the clean-up has ended
    and so left standing by it: it names the server owner, has what was erased beneath it, and
    says how the clean-up ended, a clean-up that stopped naming its kind of fault and never the
    error itself (#482). The clean-up is handed the change queue's time, which it judges a
    message's age by."""
    db_path = await _make_db(tmp_path)
    await _seed_config(db_path)
    bot = _resetting_bot(db_path, tmp_path)
    asked = _asked_before_the_wipe(bot, db_path, CONFIGURED_LOG)
    cleaning = _clean_up_ending(monkeypatch, bot, ending)
    cog = BotCog(bot)
    interaction = _owner_interaction()

    await _run(cog, interaction)

    assert asked["configured_when_asked"] == SERVER_ID
    assert cleaning["lines_while_cleaning"] == 0
    assert cleaning["now"] == NOW
    [call] = bot.output_router.post_log.await_args_list
    assert call.kwargs["channel"] == CONFIGURED_LOG
    line = str(call.args[0])
    first, *beneath = line.splitlines()
    assert f"`admin` (<@{OWNER_ID}>)" in first and "/bot factory-reset" in first
    assert beneath, "what was erased goes beneath the line"
    if ending == "finished":
        assert "stopped" not in line.lower() and "could not" not in line
    elif ending == "faults":
        assert "#race-log could not be cleared" in line
    else:
        # The kind of fault, in plain words; the error itself stays in the host's log.
        assert "stopped" in line.lower()
        assert "the bot hit an internal fault" in line
        assert "gateway lost" not in line


@pytest.mark.parametrize(
    "where",
    [
        pytest.param(
            "not-found",
            id="log-channel-not-found",
        ),
        pytest.param(
            "not-written",
            id="log-channel-refuses-or-is-gone",
        ),
    ],
)
async def test_a_factory_reset_line_that_cannot_be_posted_goes_to_the_host_log(
    tmp_path, monkeypatch, caplog, where
):
    """Where the log channel cannot be found before the wipe, or cannot take the line after the
    clean-up, the line goes to the host's log, and nothing is queued to retry it: the fresh
    database belongs to a bot serving no server (#482)."""
    caplog.set_level(logging.INFO, logger="leaguebot.core.cogs.bot_cog")
    db_path = await _make_db(tmp_path)
    await _seed_config(db_path)
    bot = _resetting_bot(db_path, tmp_path)
    _asked_before_the_wipe(bot, db_path, None if where == "not-found" else CONFIGURED_LOG)
    bot.output_router.post_log = AsyncMock(return_value=None)
    _clean_up_ending(monkeypatch, bot, "finished")
    cog = BotCog(bot)
    interaction = _owner_interaction()

    await _run(cog, interaction)

    if where == "not-found":
        bot.output_router.post_log.assert_not_awaited()
    else:
        [call] = bot.output_router.post_log.await_args_list
        assert call.kwargs["channel"] == CONFIGURED_LOG
    assert any(
        record.name == "leaguebot.core.cogs.bot_cog"
        and record.levelno >= logging.INFO
        and f"`admin` (<@{OWNER_ID}>)" in record.getMessage()
        and "/bot factory-reset" in record.getMessage()
        for record in caplog.records
    ), [record.getMessage() for record in caplog.records]
    assert await _pending_rows(db_path) == 0


async def test_a_bot_pack_run_again_replaces_the_older_panel(tmp_path):
    """The bot serves the league on server 4242. The admin runs /bot pack, then Sam does,
    neither answering: the admin's panel closes in place saying a newer confirmation has replaced
    it, and Sam's stays live, the server still the league's (#922)."""
    from tests.support.change_queue import another_manager, assert_only_the_newer_stands

    db_path = await _make_db(tmp_path)
    await _seed_config(db_path)
    bot = _packing_bot(db_path)
    cog = BotCog(bot)
    ran = []
    for user in (None, another_manager()):
        interaction = _refusable(bot, _interaction(channel_id=CONFIGURED_CHANNEL), "bot pack")
        interaction.user = user or interaction.user
        interaction.edit_original_response = AsyncMock()
        await _unwrap(cog.handle_pack)(cog, interaction)
        await _settle()
        ran.append(interaction)

    older, newer = (_panel_offered(interaction)[1] for interaction in ran)
    assert_only_the_newer_stands(older, newer, ran[0].edit_original_response)
    assert await bot.config_service.get_league_server_id() == SERVER_ID


@pytest.mark.parametrize("configured", [True, False], ids=["configured", "no_configuration"])
async def test_a_factory_reset_run_again_replaces_the_older_panel(tmp_path, caplog, configured):
    """The server's owner (admin, id 77) runs /bot factory-reset twice, answering neither: the
    first panel closes in place saying a newer confirmation has replaced it, the second stays
    live, and nothing is erased. One line says the first was replaced, naming the owner: in the
    log channel; or, where the bot was packed or never set up and there is no log channel of the
    league's, in the host's log alone (#922)."""
    from tests.support.change_queue import assert_only_the_newer_stands

    caplog.set_level(logging.INFO)
    db_path = await _make_db(tmp_path)
    if configured:
        await _seed_config(db_path)
    bot = _resetting_bot(db_path, tmp_path)
    cog = BotCog(bot)
    ran = [_owner_interaction(), _owner_interaction()]
    older, newer = [await _offer_reset(cog, interaction) for interaction in ran]
    await _settle()

    assert_only_the_newer_stands(older, newer, ran[0].edit_original_response)
    assert _backups(tmp_path) == []
    owner = f"`admin` (<@{OWNER_ID}>)"
    said = f"`/bot factory-reset` started by {owner} was replaced by a newer one from {owner}"
    on_the_host = [r.getMessage() for r in caplog.records if said in r.getMessage()]
    in_the_channel = [line for line in _log_lines(bot) if said in line]
    assert (len(in_the_channel), len(on_the_host)) == ((1, 0) if configured else (0, 1))


# ── #482: every refusal of the bot cog's own checks is recorded ────────────


def _unconfigured_channel(channel_id: int = 905) -> MagicMock:
    """A channel the bot may manage, holding no job of the bot's."""
    channel = _channel(channel_id)
    perms = MagicMock(manage_channels=True, manage_roles=True)
    channel.permissions_for = MagicMock(return_value=perms)
    return channel


def _grantable_role(role_id: int = 903, *, managed: bool = False) -> MagicMock:
    """A role the bot can grant, unless it is *managed* by an integration."""
    role = MagicMock(spec=discord.Role)
    role.id = role_id
    role.name = "Drivers"
    role.mention = f"<@&{role_id}>"
    role.is_default.return_value = False
    role.managed = managed
    role.guild.me.guild_permissions.manage_roles = True
    role.guild.me.top_role.__gt__ = lambda _self, _other: True
    return role


async def _seed_ongoing_season(db_path: str) -> None:
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO seasons (start_date, status, season_number, stage) "
            "VALUES ('2026-01-01', 'ACTIVE', 3, 'ONGOING')"
        )
        await db.commit()


async def _init(cog, interaction):
    await _unwrap(cog.handle_bot_init)(
        cog, interaction, _role(900), _role(903), _channel(901), _channel(902)
    )


async def _refused_site(case: str, tmp_path) -> tuple[MagicMock, MagicMock, str, str]:
    """Set up the refusal *case* and run it: the bot, the interaction, the command as the log
    names it, and a phrase of today's reply: for a setting's refusal, the whole of it."""
    db_path = await _make_db(tmp_path)
    # Every case but these runs on the league's configured server.
    if not case.endswith("before init"):
        await _seed_config(db_path)
    queued = case.startswith(("log-channel", "interaction-channel")) or case in (
        "init already configured", "base-role fixed for the season", "driver-role cannot be granted",
        "hub-channel already another job", "hub-channel already this setting",
        "hub-channel lacks permissions",
    )
    if queued:
        # A setting asks the change queue, whose check refuses at the ask: the bot the entry
        # point builds, its log channel's lines read where every refusal records one.
        bot = await _queued_bot(db_path)
        bot.output_router.post_log = AsyncMock()
    else:
        bot = _resetting_bot(db_path, tmp_path)
    cog = BotCog(bot)
    command = {
        "init": "bot init", "log": "bot log-channel",
        "interaction": "bot interaction-channel", "base": "bot base-role",
        "driver": "bot driver-role", "hub": "bot hub-channel", "factory": "bot factory-reset",
    }[case.split("-")[0].split(" ")[0]]
    interaction = _refusable(bot, _owner_interaction(), command)
    if queued:
        # The league's server, found by the bot and the interaction alike, finds the role a
        # league role case sets, 903.
        role = _grantable_role(managed=case == "driver-role cannot be granted")
        interaction.guild.id = SERVER_ID
        interaction.guild.get_role = MagicMock(side_effect={role.id: role}.get)
        bot.get_guild = MagicMock(return_value=interaction.guild)

    if case == "init already configured":
        await _init(cog, interaction)
        return bot, interaction, command, "runs once"
    if case == "log-channel already another job":
        await _unwrap(cog.handle_log_channel)(cog, interaction, _channel(CONFIGURED_CHANNEL))
        return bot, interaction, command, (
            f"❌ <#{CONFIGURED_CHANNEL}> is already the bot command channel. A channel does one "
            f"job — pick one that is not in use, or clear the other setting first."
        )
    if case == "log-channel already this setting":
        await _unwrap(cog.handle_log_channel)(cog, interaction, _channel(CONFIGURED_LOG))
        return bot, interaction, command, (
            f"ℹ️ <#{CONFIGURED_LOG}> is already the bot log channel. Nothing was changed."
        )
    if case == "interaction-channel already another job":
        await _unwrap(cog.handle_interaction_channel)(cog, interaction, _channel(CONFIGURED_LOG))
        return bot, interaction, command, (
            f"❌ <#{CONFIGURED_LOG}> is already the bot log channel. A channel does one job — "
            f"pick one that is not in use, or clear the other setting first."
        )
    if case == "interaction-channel already this setting":
        await _unwrap(cog.handle_interaction_channel)(
            cog, interaction, _channel(CONFIGURED_CHANNEL)
        )
        return bot, interaction, command, (
            f"ℹ️ <#{CONFIGURED_CHANNEL}> is already the bot command channel. Nothing was changed."
        )
    if case == "base-role fixed for the season":
        await _seed_ongoing_season(db_path)
        await _unwrap(cog.handle_base_role)(cog, interaction, role)
        return bot, interaction, command, (
            "❌ The league's roles are fixed for Season 3 now that its configuration has been "
            "confirmed. `/bot base-role` is available again once the season has ended, or while "
            "a new season is in configuration — or at once, should the role be deleted from the "
            "server."
        )
    if case == "driver-role cannot be granted":
        await _unwrap(cog.handle_driver_role)(cog, interaction, role)
        return bot, interaction, command, (
            "❌ <@&903> is managed by Discord or a bot, so it can't be given to the league's "
            "drivers."
        )
    if case == "hub-channel already another job":
        await _unwrap(cog.handle_hub_channel)(cog, interaction, _unconfigured_channel(CONFIGURED_LOG))
        return bot, interaction, command, (
            f"❌ <#{CONFIGURED_LOG}> is already the bot log channel. A channel does one job — "
            f"pick one that is not in use, or clear the other setting first."
        )
    if case == "hub-channel already this setting":
        async with get_connection(db_path) as db:
            await db.execute("UPDATE server_configs SET hub_channel_id = 905")
            await db.commit()
        await _unwrap(cog.handle_hub_channel)(cog, interaction, _unconfigured_channel(905))
        return bot, interaction, command, (
            "ℹ️ <#905> is already the hub channel. Nothing was changed."
        )
    if case == "hub-channel lacks permissions":
        league_server(bot, unusable={905: ("manage_channels",)})
        await _unwrap(cog.handle_hub_channel)(cog, interaction, _unconfigured_channel())
        return bot, interaction, command, _cannot_use(905, "hub channel", "Manage Channel")
    if case == "log-channel lacks permissions":
        league_server(bot, unusable={905: ("send_messages",)})
        await _unwrap(cog.handle_log_channel)(cog, interaction, _channel(905))
        return bot, interaction, command, _cannot_use(905, "bot log channel", "Send Messages")
    if case == "log-channel lacks view channel":
        league_server(bot, unusable={905: ("view_channel",)})
        await _unwrap(cog.handle_log_channel)(cog, interaction, _channel(905))
        return bot, interaction, command, _cannot_use(905, "bot log channel", "View Channel")
    if case == "interaction-channel lacks permissions":
        answer_attachments(bot.image_drawing, "calendar")
        league_server(bot, unusable={905: ("attach_files",)})
        await _unwrap(cog.handle_interaction_channel)(cog, interaction, _channel(905))
        return bot, interaction, command, _cannot_use(905, "bot command channel", "Attach Files")
    if case == "interaction-channel lacks view channel":
        answer_attachments(bot.image_drawing)
        league_server(bot, unusable={905: ("view_channel",)})
        await _unwrap(cog.handle_interaction_channel)(cog, interaction, _channel(905))
        return bot, interaction, command, _cannot_use(905, "bot command channel", "View Channel")
    if case == "log-channel already this setting, lacking permissions":
        league_server(bot, unusable={CONFIGURED_LOG: ("send_messages",)})
        await _unwrap(cog.handle_log_channel)(cog, interaction, _channel(CONFIGURED_LOG))
        return bot, interaction, command, (
            f"ℹ️ <#{CONFIGURED_LOG}> is already the bot log channel. Nothing was changed."
        )
    # The host-only cases.
    if case == "init channel lacks permissions before init":
        answer_attachments(bot.image_drawing)
        guild = server_holding(unusable={902: ("send_messages",)})
        guild.owner_id = OWNER_ID
        interaction.guild = guild
        # A claim asked of the queue is recorded, not run: the refusal is the ask's.
        bot.change_queue.ask = AsyncMock()
        await _init(cog, interaction)
        return bot, interaction, command, _cannot_use(902, "bot log channel", "Send Messages")
    if case == "init on another server":
        # Both channels named are ones the bot cannot use: the server is refused first.
        answer_attachments(bot.image_drawing)
        guild = server_holding(unusable={901: ("send_messages",), 902: ("send_messages",)})
        guild.owner_id = OWNER_ID
        guild.id = SERVER_ID + 1
        interaction.guild = guild
        interaction.guild_id = SERVER_ID + 1
        await _init(cog, interaction)
        return bot, interaction, command, "another server"
    if case == "log-channel before init":
        await _unwrap(cog.handle_log_channel)(cog, interaction, _channel(905))
        return bot, interaction, command, "not configured yet"
    if case == "base-role before init":
        await _unwrap(cog.handle_base_role)(cog, interaction, _grantable_role())
        return bot, interaction, command, "not configured yet"
    if case == "hub-channel before init":
        await _unwrap(cog.handle_hub_channel)(cog, interaction, _unconfigured_channel())
        return bot, interaction, command, "not configured yet"
    if case == "factory-reset while cleaning up before init":
        import asyncio

        cog._clean_up = asyncio.get_running_loop().create_future()
        try:
            await _unwrap(cog.handle_factory_reset)(cog, interaction)
        finally:
            cog._clean_up.cancel()
        return bot, interaction, command, "still cleaning"
    raise AssertionError(case)


def _replied(interaction: MagicMock) -> str:
    calls = (
        interaction.response.send_message.await_args_list
        + interaction.followup.send.await_args_list
    )
    return "\n".join(str(call.args[0]) for call in calls)


@pytest.mark.parametrize(
    "case",
    [
        "init already configured",
        "log-channel already another job",
        "log-channel already this setting",
        "interaction-channel already another job",
        "interaction-channel already this setting",
        "base-role fixed for the season",
        "driver-role cannot be granted",
        "hub-channel already another job",
        "hub-channel already this setting",
        pytest.param("hub-channel lacks permissions"),
        pytest.param("log-channel lacks permissions"),
        pytest.param("log-channel lacks view channel"),
        pytest.param("interaction-channel lacks permissions"),
        pytest.param("interaction-channel lacks view channel"),
        "log-channel already this setting, lacking permissions",
    ],
)
async def test_a_refusal_of_the_bot_cog_is_recorded_in_the_log_channel(tmp_path, case):
    """A member the bot cog's own checks turn away on the league's configured server is
    answered as today, seen by them alone, and one standard line records it (#482).

    `/bot pack`'s two refusals are pinned by the pack tests above.
    """
    bot, interaction, command, phrase = await _refused_site(case, tmp_path)

    reply = _replied(interaction)
    assert phrase in reply
    if case == "driver-role cannot be granted":
        # A managed role is refused in the one plain sentence, with no remedy after it (#742).
        assert reply.endswith(phrase)
    sent = (
        interaction.response.send_message.await_args_list
        + interaction.followup.send.await_args_list
    )
    assert sent and all(call.kwargs.get("ephemeral") is True for call in sent)
    assert _log_lines(bot) == [
        f"⛔ `/{command}` refused for `admin` (<@{OWNER_ID}>) — {_reason(reply)}"
    ]


@pytest.mark.parametrize(
    "case",
    [
        "init on another server",
        pytest.param("init channel lacks permissions before init"),
        "log-channel before init",
        "base-role before init",
        "hub-channel before init",
        "factory-reset while cleaning up before init",
    ],
)
async def test_a_refusal_outside_the_league_goes_to_the_host_log_alone(tmp_path, caplog, case):
    """A refusal given on another server, or before the bot is set up, answers the member as
    today and writes nothing to a log channel: there is none of the league's to write to. The
    host's log records it, naming the command and the member (owner, #482: "Host log only").
    """
    caplog.set_level(logging.INFO, logger="leaguebot.core.cogs.bot_cog")

    bot, interaction, command, phrase = await _refused_site(case, tmp_path)

    assert phrase in _replied(interaction)
    if case == "init on another server":
        # Its channels are unusable too, but the server is refused alone, never its channels.
        assert "missing permissions" not in _replied(interaction)
    bot.output_router.post_log.assert_not_awaited()
    member = re.compile(rf"(?<!\d){OWNER_ID}(?!\d)")
    assert any(
        record.name == "leaguebot.core.cogs.bot_cog"
        and record.levelno >= logging.INFO
        and command in record.getMessage()
        and member.search(record.getMessage())
        for record in caplog.records
    ), [record.getMessage() for record in caplog.records]
