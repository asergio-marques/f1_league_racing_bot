"""Every `/signup …` command a manager is turned away from is recorded in the log channel (#482).

The core specification's "The record of what changed": a refusal is one line naming the member,
what was refused and why, and the member is answered exactly as before. A view or a list changes
nothing and records nothing, a refusal included.

The module-off gate used to be `SignupCog.interaction_check`, which answered the member and then
raised `CheckFailure`, so the error handler answered a second time and wrote a failure line for
what was only a refusal. It now runs in each command's body, after the tier guard, as the results
cog's does: one reply, one refusal line for a command that acts, none for a list.
"""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from leaguebot.framework.db.database import get_connection
from leaguebot.signup.cogs.signup_cog import SignupCog
from tests.support.change_queue import run_queue
from tests.support.settings_league import (
    interaction,
    last_said,
    log_lines,
    said,
    settings_league,
)
from tests.support.undecorate import undecorate
from tests.support.switches import answer_switch

SERVER_ID = 7731
MANAGER = 42
NOT_ENABLED = "Signup module is not enabled"
#: The member a settings league's interaction is, as a refusal line names them.
NAMED = "Admin"


def _interaction(bot, command: str):
    """An interaction whose response knows whether it has been used, as Discord's does, and
    whose client is *bot*, so a refusal's line lands where the test reads it."""
    interaction = MagicMock()
    interaction.guild_id = SERVER_ID
    interaction.user.id = MANAGER
    interaction.user.display_name = "Manager"
    interaction.client = bot
    interaction.command.qualified_name = command
    state = {"done": False}

    async def _answer(*_args, **_kwargs):
        state["done"] = True

    interaction.response.is_done = MagicMock(side_effect=lambda: state["done"])
    interaction.response.send_message = AsyncMock(side_effect=_answer)
    interaction.response.defer = AsyncMock(side_effect=_answer)
    interaction.followup.send = AsyncMock()
    return interaction


def _replies(interaction) -> list[str]:
    return [
        str(call.args[0])
        for call in interaction.response.send_message.await_args_list
        + interaction.followup.send.await_args_list
        if call.args
    ]


def _lines(bot) -> list[str]:
    return [str(call.args[0]) for call in bot.output_router.post_log.await_args_list]


# ── The module-off gate ─────────────────────────────────────────────────


def _module_off_bot(tmp_path):
    """Signups disabled. Its database is an empty file under *tmp_path*, so a command that runs
    past a missing gate fails there rather than leaving a file in the working directory."""
    bot = MagicMock()
    bot.db_path = str(tmp_path / "untouched.db")
    answer_switch(bot.module_service, "signup", False)
    bot.output_router.post_log = AsyncMock()
    return bot


def _day():
    day = MagicMock()
    day.value = "1"
    day.name = "Monday"
    return day


# (method, qualified name, the arguments after the interaction)
_ACTING = [
    ("signup_channel", "signup channel", lambda: [MagicMock()]),
    ("nationality", "signup nationality", list),
    ("time_type", "signup time-type", list),
    ("time_image", "signup time-image", list),
    ("time_slot_add", "signup time-slot add", lambda: [_day(), "20:00"]),
    ("time_slot_remove", "signup time-slot remove", lambda: [1]),
    ("close_time_add", "signup close-time add", lambda: ["2099-06-15T20:00:00"]),
    ("close_time_cancel", "signup close-time cancel", list),
    ("close_time_modify", "signup close-time modify", lambda: ["2099-06-15T20:00:00"]),
    ("signup_open", "signup open", list),
    ("signup_close", "signup close", list),
    pytest.param(
        "signup_cancel", "signup cancel", lambda: [MagicMock()], id="signup cancel",
    ),
]


def _name(case) -> str:
    """The command a case of `_ACTING` runs, as its test is named: a case marked through
    `pytest.param` holds its values apart."""
    return getattr(case, "values", case)[1]


_LISTS = [
    ("time_slot_list", "signup time-slot list"),
    ("signup_unassigned_list", "signup unassigned list"),
    ("signup_unassigned_export", "signup unassigned export"),
]


@pytest.mark.parametrize("method, name, args", _ACTING, ids=[_name(case) for case in _ACTING])
async def test_a_command_refused_while_the_module_is_off_is_answered_once_and_recorded(
    tmp_path, method, name, args
):
    """Signups disabled, a manager runs a `/signup` command that would change something: they
    are told once that the module is not enabled, and one refusal line names the command.
    Nothing else runs, and no failure line is written."""
    league = await settings_league(tmp_path, modules=())
    asked = interaction(league.bot, name)

    await undecorate(getattr(SignupCog, method))(SignupCog(league.bot), asked, *args())
    await run_queue(league.bot)

    assert NOT_ENABLED in last_said(asked)
    assert not any(NOT_ENABLED in word for word in said(asked)[:-1])
    [line] = await log_lines(league)
    assert line.startswith(f"⛔ `/{name}` refused for {NAMED} (")
    assert NOT_ENABLED in line


@pytest.mark.parametrize("method, name", _LISTS, ids=[n for _, n in _LISTS])
async def test_a_list_refused_while_the_module_is_off_is_answered_and_not_recorded(
    tmp_path, method, name
):
    """A list changes nothing, so the module-off refusal is answered and writes no line."""
    bot = _module_off_bot(tmp_path)
    cog = SignupCog.__new__(SignupCog)
    cog.bot = bot
    interaction = _interaction(bot, name)

    await undecorate(getattr(SignupCog, method))(cog, interaction)

    [reply] = _replies(interaction)
    assert NOT_ENABLED in reply
    bot.output_router.post_log.assert_not_awaited()


@pytest.mark.xfail(strict=True, reason="#831: /signup config view still answers as an embed, not as text")
async def test_the_configuration_view_still_answers_while_the_module_is_off(tmp_path):
    """Signups disabled, a manager runs `/signup config view`: it is left outside the module
    gate, as it always was, so the manager sees the configuration, as text under its heading
    rather than an embed (#831), rather than a refusal, and a view writes no line."""
    from leaguebot.core.services.settings.config_service import ConfigService
    from leaguebot.signup.services.signup_module_service import SignupModuleService

    db_path = (
        await _seed(tmp_path, signups_open=False, close_at=None, stage="CONFIGURATION")
    ).db_path
    bot = _module_off_bot(tmp_path)
    bot.db_path = db_path
    bot.signup_module_service = SignupModuleService(db_path)
    bot.config_service = ConfigService(db_path)
    cog = SignupCog.__new__(SignupCog)
    cog.bot = bot
    interaction = _interaction(bot, "signup config view")

    await undecorate(SignupCog.config_view)(cog, interaction)

    [call] = interaction.response.send_message.await_args_list
    assert "embed" not in call.kwargs
    text = call.args[0] if call.args else call.kwargs["content"]
    assert text.startswith("**Signup module configuration**\n")
    assert not any(NOT_ENABLED in reply for reply in _replies(interaction))
    bot.output_router.post_log.assert_not_awaited()


async def test_the_cog_no_longer_gates_through_interaction_check():
    """A cog-wide `interaction_check` that returns False raises `CheckFailure`, which answers a
    second time and writes a failure line; the gate is in each command's body instead."""
    assert "interaction_check" not in SignupCog.__dict__


async def test_a_command_run_in_a_dm_writes_no_league_line(tmp_path):
    """A DM reaches the tier guard before the module gate, and the guard sends it to the host
    log: the member is answered and the league's log channel is not written."""
    bot = _module_off_bot(tmp_path)
    bot.config_service.get_server_config = AsyncMock(
        return_value=MagicMock(interaction_channel_id=100)
    )
    cog = SignupCog.__new__(SignupCog)
    cog.bot = bot
    interaction = _interaction(bot, "signup close")
    interaction.guild_id = None
    interaction.guild = None
    interaction.channel_id = 555

    await SignupCog.signup_close.callback(cog, interaction)

    assert _replies(interaction), "the member was not answered"
    bot.output_router.post_log.assert_not_awaited()


# ── The commands' own refusals ──────────────────────────────────────────


async def _seed(tmp_path, *, signups_open: bool, close_at: str | None, stage: str,
                slots: int = 0):
    """The settings league with signup on, its window open or not and closing at *close_at*,
    one season at *stage*, and the first *slots* of Monday to Friday at 20:00, 18:00, 19:00,
    21:00 and 22:00 saved, Monday 20:00 first."""
    league = await settings_league(tmp_path, modules=("signup",))
    async with get_connection(league.db_path) as db:
        await db.execute(
            "INSERT INTO signup_module_config (id, signups_open, close_at) VALUES (?, ?, ?)",
            (1, 1 if signups_open else 0, close_at),
        )
        await db.execute(
            "INSERT INTO seasons (start_date, status, season_number, stage) "
            "VALUES ('2026-09-17', 'SETUP', 1, ?)",
            (stage,),
        )
        every = [(day, f"{hour}:00") for day in range(1, 6) for hour in (20, 18, 19, 21, 22)]
        for day, time_hhmm in every[:slots]:
            await db.execute(
                "INSERT INTO signup_availability_slots (day_of_week, time_hhmm) VALUES (?, ?)",
                (day, time_hhmm),
            )
        await db.commit()
    return league


ARMED = "2099-06-08T20:00:00+00:00"
LATER = "2099-06-15T20:00:00+00:00"

# (case id, command, how the window stands, the arguments, what the reply says)
_REFUSALS = [
    ("time-slot add, 25 slots", "signup time-slot add", "configuration", "full",
     lambda: [_day(), "20:00"], "Maximum of 25 time slots reached."),
    ("time-slot add, bad time", "signup time-slot add", "configuration", None,
     lambda: [_day(), "banana"], "Could not parse time 'banana'."),
    ("time-slot add, duplicate", "signup time-slot add", "configuration", "one slot",
     lambda: [_day(), "20:00"], "That time slot already exists."),
    ("time-slot remove, no slots", "signup time-slot remove", "configuration", None,
     lambda: [1], "No slots configured."),
    ("time-slot remove, no such slot", "signup time-slot remove", "configuration", "one slot",
     lambda: [9], "Slot #9 does not exist."),
    ("close-time add, window closed", "signup close-time add", "closed", None,
     lambda: [LATER], "Signups are not currently open"),
    ("close-time add, already armed", "signup close-time add", "armed", None,
     lambda: [LATER], "Signups already auto-close at"),
    ("close-time add, bad time", "signup close-time add", "open", None,
     lambda: ["next Tuesday-ish"], "not a valid ISO 8601 datetime"),
    ("close-time cancel, nothing armed", "signup close-time cancel", "open", None,
     list, "No auto-close time is set."),
    ("close-time modify, nothing armed", "signup close-time modify", "open", None,
     lambda: [LATER], "No auto-close time is set, so there is nothing to change."),
    ("close-time modify, bad time", "signup close-time modify", "armed", None,
     lambda: ["the Thursday after next"], "not a valid ISO 8601 datetime"),
    ("close, window closed", "signup close", "closed", None,
     list, "Signups are not currently open."),
    ("close, close time armed", "signup close", "armed", None,
     list, "Signups will auto-close at"),
]

_METHODS = {
    "signup time-slot add": "time_slot_add",
    "signup time-slot remove": "time_slot_remove",
    "signup close-time add": "close_time_add",
    "signup close-time cancel": "close_time_cancel",
    "signup close-time modify": "close_time_modify",
    "signup close": "signup_close",
}


@pytest.mark.parametrize(
    "name, window, slots, args, said",
    [case[1:] for case in _REFUSALS],
    ids=[case[0] for case in _REFUSALS],
)
async def test_a_signup_command_refusal_is_answered_as_before_and_recorded(
    tmp_path, monkeypatch, name, window, slots, args, said
):
    """A manager's `/signup time-slot`, `/signup close-time` or `/signup close` command is turned
    away by its own check: the reply is today's, seen by them alone, and exactly one refusal line
    names the command, the manager and the reply's first line."""
    stage = "CONFIGURATION" if window == "configuration" else "SIGNUPS"
    league = await _seed(
        tmp_path,
        signups_open=window in ("open", "armed"),
        close_at=ARMED if window == "armed" else None,
        stage=stage,
        slots={"one slot": 1, "full": 25}.get(slots, 0),
    )
    asked = interaction(league.bot, name)

    await undecorate(getattr(SignupCog, _METHODS[name]))(SignupCog(league.bot), asked, *args())
    await run_queue(league.bot)

    assert said in last_said(asked)
    for call in asked.response.send_message.await_args_list + asked.followup.send.await_args_list:
        assert call.kwargs.get("ephemeral") is True
    [line] = await log_lines(league)
    assert line.startswith(f"⛔ `/{name}` refused for {NAMED} (")
    assert said in line
