"""`/test-mode set-former-driver` on the change queue (#283).

The command is a change on the league's lane: the driver named at the ask by the text the league
admin typed, a mention of any account the driver has held (#593), so that a fake driver, which no
Discord member field can carry, is named as a real one is (#600); text naming no driver is refused
at the ask, naming what was typed. The value is carried with it, the queue's acknowledgement its first reply, and
one save setting the driver's former-driver flag and writing its `TEST_FORMER_DRIVER_FLAG_SET`
audit entry, stamped with the queue's clock, then the reply and the line in the words the command
used before the queue. Test mode, and a profile for the account named, are judged at the ask and
again as the change starts. A driver's flag is not a league's setting, so a fault in the save
stops the league's lane, as any change's does, with nothing saved; once a league admin discards
the stopped job, the reply says nothing was changed and to run the command again.

These run on the bot the entry point builds, its configuration read from the database, with the
real queue and "now" pinned: the server in test mode, Racer (4242) a driver holding a profile and a
member of the server, and, where a case says so, Ghost (9000000000000000001) a fake driver.
"""
from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

# Imported as a module: pytest tries to collect a bare `TestModeCog` name as a test class.
from leaguebot.core.cogs import test_mode_cog
from leaguebot.framework.db.database import get_connection, run_migrations
from tests.support.change_queue import (
    Clock,
    change_rows,
    league_bot,
    league_queue,
    member,
    run_queue,
    seed_server,
    step_rows,
    stopped_job,
)
from tests.support.driver_transitions import reassigned
from tests.support.settings_league import audit_rows, last_said, said, unruled
from tests.support.settings_league import interaction as member_asks
from tests.support.setup_rounds import acknowledged
from tests.support.undecorate import undecorate

ACTOR_ID = 77
_NAMED = f"Admin (`<@{ACTOR_ID}>`)"
NOW = datetime(2026, 10, 1, 12, 0, tzinfo=timezone.utc)

RACER = "4242"
#: The account Racer moved to, in the case naming them by the one they left.
RACER_NOW = "5353"
#: A fake driver, which no member field can name.
GHOST = "9000000000000000001"

_AUDIT_TYPE = "TEST_FORMER_DRIVER_FLAG_SET"
_NOT_IN_TEST_MODE = "⛔ This command is only available when test mode is enabled."

#: Why a test fails until #593 is built.
_MENTION_ONLY = "#593: set-former-driver still takes a driver by a bare ID, and asks for one"


def _no_driver(text: str) -> str:
    """The refusal of text naming no driver, naming what was typed, as the test-mode `/driver`
    group words it."""
    return (
        f"⛔ No driver found for `{text}`. Give a mention of any account the driver has held."
    )


@pytest.fixture
async def league(tmp_path):
    """The league's server in test mode, on the bot the entry point builds, its real change
    queue's "now" pinned to `NOW`; `cog` is the test-mode cog on it."""
    db_path = str(tmp_path / "former_driver.db")
    await run_migrations(db_path)
    await seed_server(db_path)
    async with get_connection(db_path) as db:
        await db.execute("UPDATE server_configs SET test_mode_active = 1")
        await db.commit()
    bot = await league_bot(db_path, real_config=True)
    league_queue(bot, db_path, now=Clock(NOW))
    cog = test_mode_cog.TestModeCog.__new__(test_mode_cog.TestModeCog)
    cog.bot = bot
    return SimpleNamespace(bot=bot, cog=cog, db_path=db_path)


async def _seed_racer(db_path: str, *, former: bool) -> None:
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO driver_profiles (discord_user_id, current_state, former_driver) "
            "VALUES (?, 'UNASSIGNED', ?)",
            (RACER, int(former)),
        )
        await db.commit()


async def _seed_ghost(db_path: str, *, former: bool) -> None:
    """Ghost, a fake driver as the roster creates one: Not Signed Up, no member behind it."""
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO driver_profiles (discord_user_id, current_state, former_driver, "
            "is_test_driver, test_display_name) VALUES (?, 'NOT_SIGNED_UP', ?, 1, 'Ghost')",
            (GHOST, int(former)),
        )
        await db.commit()


def _server():
    """The league's server as the interaction gives it: Racer a member under either account he
    has held, and no other account a member."""
    members = {
        int(account): SimpleNamespace(id=int(account), display_name="Racer", mention=f"<@{account}>")
        for account in (RACER, RACER_NOW)
    }
    guild = MagicMock()
    guild.get_member = MagicMock(side_effect=members.get)
    guild.fetch_member = AsyncMock(
        side_effect=discord.NotFound(MagicMock(status=404, reason="Not Found"), "Unknown Member")
    )
    return guild


def _asks(league):
    """Admin's (77) interaction for `/test-mode set-former-driver`, on the league's server,
    recording every word they are told."""
    interaction = member_asks(
        league.bot, "test-mode set-former-driver",
        user=member(ACTOR_ID, "Admin", "Admin#0001"),
    )
    interaction.guild = _server()
    return interaction


async def _ask(league, interaction, value: bool, user: str = f"<@{RACER}>") -> None:
    """Admin runs the command with *value*, naming the driver by the text *user* (Racer's mention
    unless said otherwise), and nothing more: the queue is not run."""
    await undecorate(test_mode_cog.TestModeCog.set_former_driver)(
        league.cog, interaction, user, value
    )


async def _flags(db_path: str) -> list[bool]:
    """The former-driver flag of every profile, by id."""
    async with get_connection(db_path) as db:
        cursor = await db.execute("SELECT former_driver FROM driver_profiles ORDER BY id")
        return [bool(row["former_driver"]) for row in await cursor.fetchall()]


def _lines(league) -> list[str]:
    """Every line the log channel took, without the rule drawn beneath each."""
    return [unruled(str(line)) for line in league.bot.log_channel.sent]


#: The former-driver flag in the log line's words (#803).
_YES_NO = {True: "yes", False: "no"}


def _doing(value: bool, name: str = "Racer") -> str:
    """The queue's acknowledgement of the change, naming the driver and the flag asked for as
    "yes" or "no", never True or False (#803)."""
    return f"Setting **{name}**'s former-driver flag to **{_YES_NO[value]}**"


@pytest.mark.parametrize(
    "former, value, named_by",
    [
        pytest.param(False, True, "racer", id="set"),
        pytest.param(True, False, "racer", id="cleared"),
        pytest.param(False, True, "past account", id="through an account Racer has left"),
        pytest.param(False, False, "racer", id="unchanged"),
        pytest.param(False, True, "fake driver", id="a fake driver by its mention"),
    ],
)
async def test_the_flag_and_its_audit_entry_and_line_are_one_save(
    league, former, value, named_by
):
    """The core specification's former-driver flag set by hand under test mode, and its record of
    what changed. The server is in test mode; Racer holds a profile whose flag is *former*, and
    Admin names him by his mention; in the third case Racer has since moved to another account,
    and Admin names him by the mention of the account he left; in the fourth the flag already
    reads *value*, and the change is saved, audited and answered all the same, as the command
    always has; in the fifth the driver is instead Ghost, a fake driver at Not Signed Up with no
    member behind it, named by its mention. Admin (77) runs
    `/test-mode set-former-driver` for the driver with *value*. They are answered at once with the
    queue's acknowledgement, "Setting **<name>**'s former-driver flag to **<value>**", the value
    as "yes" or "no", never True or False (#803), naming its first job, and nothing is written until the queue runs the change, of kind
    `core.test_mode_former_driver`. Once it has, the driver's flag reads *value*; one audit entry,
    `TEST_FORMER_DRIVER_FLAG_SET`, by Admin, on no division, stamped with the queue's clock, names
    the driver (Ghost by its test name) and the account the driver holds now (the one moved to, in
    the third case) and records the flag before and after; the reply reads
    "✅ former-driver flag updated.", in words, never the column's name "former_driver", naming the
    driver and both values as "yes" or "no", never True or False; and the log channel holds the success line once, naming
    the driver and mentioning the account the driver holds now, and giving the flag in words,
    "yes" or "no", with the value it replaced, or alone where it already read *value* (#803)."""
    fake = named_by == "fake driver"
    if fake:
        await _seed_ghost(league.db_path, former=former)
    else:
        await _seed_racer(league.db_path, former=former)
    if named_by == "past account":
        await reassigned(league.db_path, RACER, RACER_NOW)
    held = GHOST if fake else RACER_NOW if named_by == "past account" else RACER
    name = "Ghost" if fake else "Racer"
    typed = f"<@{GHOST}>" if fake else f"<@{RACER}>"
    interaction = _asks(league)

    await _ask(league, interaction, value, user=typed)

    first_job = (await step_rows(league.db_path))[0]["id"]
    assert said(interaction)[0] == (
        f"{acknowledged(_doing(value, name))} It begins with job #{first_job}."
    )
    assert [row["kind"] for row in await change_rows(league.db_path)] == [
        "core.test_mode_former_driver"
    ]
    assert await _flags(league.db_path) == [former]
    assert await audit_rows(league.db_path) == []
    await run_queue(league.bot)

    assert await _flags(league.db_path) == [value]
    assert [
        (row["change_type"], row["old_value"], row["new_value"],
         row["actor_id"], row["division_id"], row["timestamp"])
        for row in await audit_rows(league.db_path)
    ] == [(
        _AUDIT_TYPE,
        {"driver": name, "user_id": held, "former_driver": former},
        {"driver": name, "user_id": held, "former_driver": value},
        ACTOR_ID, None, NOW.isoformat(),
    )]
    assert last_said(interaction) == (
        "✅ former-driver flag updated.\n"
        f"   User     : {name}\n"
        f"   Old value: {_YES_NO[former]}\n"
        f"   New value: {_YES_NO[value]}"
    )
    was = "" if former == value else f" (was {_YES_NO[former]})"
    assert _lines(league) == [
        f"{_NAMED} | /test-mode set-former-driver | Success\n"
        f"  user: {name} (`<@{held}>`)\n"
        f"  former driver: {_YES_NO[value]}{was}"
    ]


def test_the_command_and_its_value_name_the_former_driver_flag_in_words():
    """The help Discord shows a manager beside `/test-mode set-former-driver` names the flag as
    its reply does, "former-driver flag", in words, never by the column's name "former_driver"
    (#803). The command's description reads "Manually set the former-driver flag on a driver
    profile (test mode only).", and its `value` option's "The new value for the former-driver
    flag."; the `user` option's help names no flag and is left as it is."""
    command = test_mode_cog.TestModeCog.set_former_driver
    described = {parameter.name: parameter.description for parameter in command.parameters}

    assert command.description == (
        "Manually set the former-driver flag on a driver profile (test mode only)."
    )
    assert described["value"] == "The new value for the former-driver flag."
    assert all("former_driver" not in text for text in [command.description, *described.values()])


async def _test_mode_off(league) -> None:
    async with get_connection(league.db_path) as db:
        await db.execute("UPDATE server_configs SET test_mode_active = 0")
        await db.commit()


@pytest.mark.parametrize(
    "racer_held, meanwhile, typed, refusal",
    [
        pytest.param(False, None, f"<@{RACER}>", _no_driver(f"<@{RACER}>"), id="no profile",
                     marks=pytest.mark.xfail(strict=True, reason=_MENTION_ONLY)),
        pytest.param(True, None, "nobody", _no_driver("nobody"), id="text that is no account",
                     marks=pytest.mark.xfail(strict=True, reason=_MENTION_ONLY)),
        pytest.param(True, None, RACER, _no_driver(RACER), id="a bare ID",
                     marks=pytest.mark.xfail(strict=True, reason=_MENTION_ONLY)),
        pytest.param(True, _test_mode_off, f"<@{RACER}>", _NOT_IN_TEST_MODE, id="test mode off"),
    ],
)
async def test_it_is_refused_at_the_ask(league, racer_held, meanwhile, typed, refusal):
    """The server is in test mode and Racer holds no profile, Admin naming him by his mention; or
    Racer holds a profile whose flag is false and Admin types "nobody", which is no mention, or
    Racer's bare ID, which names nobody since #593; or Racer holds one, test mode is switched off,
    and Admin names him by his mention. Admin (77) runs the command with true: they are refused at
    once, seen by them alone, for text naming no driver with "No driver found for `<what was
    typed>`. Give a mention of any account the driver has held.", and with test mode off in the words the command has always used;
    nothing is queued or audited, Racer's flag is untouched, and the log channel takes the
    refusal line."""
    if racer_held:
        await _seed_racer(league.db_path, former=False)
    if meanwhile is not None:
        await meanwhile(league)
    interaction = _asks(league)

    await _ask(league, interaction, True, user=typed)

    assert said(interaction) == [refusal]
    [reply] = interaction.response.send_message.await_args_list
    assert reply.kwargs.get("ephemeral") is True
    assert await change_rows(league.db_path) == []
    assert await _flags(league.db_path) == ([False] if racer_held else [])
    assert await audit_rows(league.db_path) == []
    assert _lines(league) == [
        f"⛔ `/test-mode set-former-driver` refused for {_NAMED} — {refusal[2:]}"
    ]


@pytest.mark.parametrize(
    "test_mode",
    [
        pytest.param(True, id="test mode on",
                     marks=pytest.mark.xfail(strict=True, reason=_MENTION_ONLY)),
        pytest.param(False, id="test mode off"),
    ],
)
async def test_the_driver_field_offers_drivers_only_in_test_mode(league, test_mode):
    """Racer holds a profile, and Ghost, a fake driver, is kept. Admin (77) starts typing in the
    `user` field of the command, "gH" and nothing alike. With test mode on it offers the drivers
    by name, "gH" offering Ghost alone by his test name, picking him filling in his mention; with it off, the command still shown as
    every `/test-mode` command is, it offers no driver at all, so that a kept fake driver is named
    nowhere."""
    from leaguebot.core.services.drivers.driver_reference import driver_choices

    await _seed_racer(league.db_path, former=False)
    await _seed_ghost(league.db_path, former=False)
    if not test_mode:
        await _test_mode_off(league)

    [group] = [c for c in test_mode_cog.TestModeCog(league.bot).get_app_commands()
               if c.name == "test-mode"]
    command = group.get_command("set-former-driver")
    assert command.get_parameter("user").autocomplete
    for typed in ("", "gH"):
        asked = _asks(league)
        asked.response.is_done = MagicMock(return_value=False)
        asked.response.autocomplete = AsyncMock()
        await command._invoke_autocomplete(asked, "user", SimpleNamespace(user=typed))
        [offered] = asked.response.autocomplete.await_args.args
        if not test_mode:
            assert offered == []
            continue
        listed = await driver_choices(league.db_path, league.bot.driver_names_read, typed)
        assert [(c.name, c.value) for c in offered] == [(c.name, c.value) for c in listed]
        if typed:
            assert [(c.name, c.value) for c in offered] == [("Ghost", f"<@{GHOST}>")]


@pytest.mark.parametrize(
    "meanwhile",
    [
        "test mode turned off",
        pytest.param("profile deleted",
                     marks=pytest.mark.xfail(strict=True, reason=_MENTION_ONLY)),
    ],
)
async def test_it_is_judged_again_as_it_starts(league, meanwhile):
    """The server is in test mode; Racer holds a profile whose flag is false. Admin (77) runs the
    command for Racer with true and is acknowledged; before the queue runs it, test mode is
    switched off, or Racer's profile is deleted. The change judges again as it starts and is
    refused: nothing is saved or audited, Admin's reply becomes the refusal the command gives at
    the ask, word for word (with the profile gone, "No driver found for `<@4242>`. Give a mention
    of any account the driver has held.", naming Racer by the mention typed, the one wording the
    league sees for that fault), the log channel takes that refusal as its only line, and the
    queue is not stopped."""
    await _seed_racer(league.db_path, former=False)
    interaction = _asks(league)

    await _ask(league, interaction, True)
    assert said(interaction)[0].startswith("⏳ ")
    async with get_connection(league.db_path) as db:
        if meanwhile == "test mode turned off":
            await db.execute("UPDATE server_configs SET test_mode_active = 0")
        else:
            await db.execute("DELETE FROM driver_profiles")
        await db.commit()
    await run_queue(league.bot)

    refusal = _NOT_IN_TEST_MODE if meanwhile == "test mode turned off" else _no_driver(f"<@{RACER}>")
    assert last_said(interaction) == refusal
    assert await _flags(league.db_path) == ([False] if meanwhile == "test mode turned off" else [])
    assert await audit_rows(league.db_path) == []
    assert _lines(league) == [
        f"⛔ `/test-mode set-former-driver` refused for {_NAMED} — {refusal[2:]}"
    ]
    assert await stopped_job(league.db_path) is None


async def test_a_fault_in_the_save_saves_neither_the_flag_nor_its_audit(league):
    """The server is in test mode; Racer holds a profile whose flag is false. Admin (77) runs the
    command for Racer with true, and the audit entry's write fails on the database as the queue
    runs the change. The flag is not saved either, the flag and its audit entry being one save: it
    is still false, no audit entry stands and the log channel holds no success line. The league's
    lane stops at the job. Once a league admin discards the stopped job, Admin's reply says
    "Nothing was changed: **Racer**'s former-driver flag is still **no**. Run
    `/test-mode set-former-driver` again.", the flag in words, never True or False; and the lane
    is clear."""
    from tests.support.change_queue import discard_job
    from tests.support.settings_league import fault_in

    await _seed_racer(league.db_path, former=False)
    interaction = _asks(league)

    await _ask(league, interaction, True)
    with fault_in("leaguebot.framework.services.queue.change_queue.record_change_on"):
        await run_queue(league.bot)

    assert await _flags(league.db_path) == [False]
    assert await audit_rows(league.db_path) == []
    assert not any("| Success" in line for line in _lines(league))
    assert await stopped_job(league.db_path) is not None

    await discard_job(league.bot)

    assert last_said(interaction) == (
        "Nothing was changed: **Racer**'s former-driver flag is still **no**. "
        "Run `/test-mode set-former-driver` again."
    )
    assert await _flags(league.db_path) == [False]
    assert await stopped_job(league.db_path) is None


async def test_the_same_ask_while_the_first_waits_is_refused_as_a_repeat(league):
    """The core specification's "How a change is carried out": a request repeating a change that
    has not started, with nothing else asked for since on its lane, is refused, saying so. The
    server is in test mode; Racer holds a profile whose flag is false. Admin (77) runs
    `/test-mode set-former-driver` for Racer with true and is acknowledged, the flag named "yes",
    never True (#803); before the queue runs it, they run it again, the same. The second is
    refused at once, seen by them alone, in the queue's words ("... has already been asked for and has not started yet, so it was not asked
    for again."), and the log channel takes that refusal as a line; only the one change is
    queued. The queue runs it: Racer's flag is true, with one audit entry, and the log channel
    holds the refusal and then the one success line."""
    from leaguebot.framework.utils.log_lines import reply_reason
    from tests.support.setup_rounds import repeated

    await _seed_racer(league.db_path, former=False)
    first, repeat = _asks(league), _asks(league)

    await _ask(league, first, True)
    await _ask(league, repeat, True)

    assert said(first)[0].startswith(acknowledged(_doing(True)))
    assert said(repeat) == [repeated(_doing(True))]
    calls = repeat.response.send_message.await_args_list + repeat.followup.send.await_args_list
    assert calls and all(call.kwargs.get("ephemeral") is True for call in calls)
    assert len(await change_rows(league.db_path)) == 1
    await run_queue(league.bot)

    assert await _flags(league.db_path) == [True]
    assert [row["change_type"] for row in await audit_rows(league.db_path)] == [_AUDIT_TYPE]
    refusal, success = _lines(league)
    assert refusal == (
        f"⛔ `/test-mode set-former-driver` refused for {_NAMED} — "
        f"{reply_reason(repeated(_doing(True)))}"
    )
    assert success.startswith(f"{_NAMED} | /test-mode set-former-driver | Success")
