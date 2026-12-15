"""Switching the signup module off, and everything that has to be stood down with it.

Issue #208. `ModuleCog._disable_signup` was uncovered. It is the most far-reaching of the
module toggles, because signup is the only module that holds a *channel's permissions*, an
in-flight wizard per driver, and scheduled jobs against each of them.

**The switch-off is a change on the queue** (#439 slice 6b, C71). `/module disable signup` is
acknowledged at once and asks `module.off:signup`, defined in signup's services as results' own
switch-off is in results': where the window is open, the close's jobs come first (each driver
returned and told, the button deleted, the closed notice posted); its last job, `switch_off`,
disarms every wizard's timers, closes the kept configuration's window, turns the module off and
audits it, in one save. Nothing changes until the queue reaches it, and a step Discord refuses stops the queue
rather than being named and stepped over. The window's own close is pinned in
`tests/signup/test_window_changes.py`.

**Everything the module armed has to be disarmed, and nothing else.** A close timer, two
timers per open wizard, the Send Messages the league's two roles hold on the signup channel. A
timer left armed
fires days later against a module that is switched off: the inactivity timeout would
transition a driver whose signup no longer exists, and the channel-delete job would remove a
channel a league has since repurposed.

**The switch-off narrows the overwrites, by a job after it** (`narrow_overwrites`, planned by
`switch_off`, so a switch-off that is refused or discarded leaves the channel as the module needs
it; #800, decided 2026-12-05). `/signup channel` sets five: everyone, the bot, the base role, the
manager role and, since #116, the league admin role. Only the last two change: each keeps View
Channel and Use Application Commands and is no longer given Send Messages. @everyone's deny, the
bot's own view and the base role's overwrite stand, so the channel stays hidden and the bot can
still see it when the module comes back on. Anything a league set by hand on the channel stays,
because the bot did not put it there.

**A permissions failure does not fail the disable.** Discord refuses an overwrite change for
reasons that have nothing to do with the toggle, and a module left half-disabled is worse than
a channel with a stale overwrite: one is repairable by hand, the other needs the toggle run
again in a state it may refuse.

**The channel, the time slots and the question settings are kept** (issues #127, #449). The
permissions `/signup channel` sets go back on with the module, as a step of the switch-on before
its save, the bot's own first so that it never hides the channel from itself (#800): a switch-on
that cannot put them all back takes back what it put, in the reverse order, stays off and says what
it could not take back. The switch-on checks the kept channel first, as every module's
(`tests/core/test_module_enable_disable.py`).

**The league's two roles are not the module's configuration** (issue #276). The base role and
the driver role are core's, read from the server configuration, and survive the disable, as does
the base role's overwrite on the signup channel. A base role changed while the module is off moves
that overwrite to the new role on the kept channel, as when it is on, unless another setting has
taken the channel meanwhile (#800).

The tests run the switch-off on `tests.support.season_league`'s league, its signup module on and
its season in Configuration: `/module disable signup` is refused at every other stage of a live
season, as it asks and again as it runs, so a switch-off runs only there or with no live season.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from leaguebot.core.cogs.module_cog import ModuleCog
from leaguebot.framework.db.database import get_connection, run_migrations
from tests.support.change_queue import (
    acknowledgement,
    change_rows,
    http_error,
    member_interaction,
    league_bot,
    league_queue,
    queued_log_lines,
    run_queue,
    step_rows,
    tier_member,
    updated_reply,
)
from tests.support.season_league import (
    SIGNING_UP,
    SeasonLeague,
    setup_league,
    signing_up,
)
from tests.support.season_league import SIGNUP_CHANNEL as LEAGUE_SIGNUP_CHANNEL
from tests.support.switches import answer_switch

SERVER_ID = 12208
SIGNUP_CHANNEL = 700
BASE_ROLE = 3001
MANAGER_ROLE = 900
ACTOR_ID = 77

#: Why a test of what the switch-off says fails until #828 is built.
NOT_YET_MANAGER_ROLE = "#828: the switch-off still calls the manager role the interaction role"

#: The change `/module disable signup` asks.
MODULE_OFF_KIND = "module.off:signup"
#: The two timers each open wizard holds.
INACTIVITY_TIMER = "signup_inactivity"
DELETE_TIMER = "signup_channel_delete"
#: A second driver part-way through signing up.
OTHER = 107


# ---------------------------------------------------------------------------
# The league's bot with its services' reads doubled, for the command's own work
# ---------------------------------------------------------------------------


async def _make_db(tmp_path, *, name: str = "disable_signup") -> str:
    db_path = os.path.join(str(tmp_path), f"{name}.db")
    await run_migrations(db_path)
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO server_configs (server_id, manager_role_id, "
            "interaction_channel_id, log_channel_id) VALUES (?, ?, 100, 101)",
            (SERVER_ID, MANAGER_ROLE),
        )
        await db.commit()
    return db_path


def _config(*, signups_open: bool = False, channel=SIGNUP_CHANNEL):
    return SimpleNamespace(
        server_id=SERVER_ID,
        signups_open=signups_open,
        signup_channel_id=channel,
    )


def _server_config(*, base_role=BASE_ROLE):
    return SimpleNamespace(manager_role_id=MANAGER_ROLE, base_role_id=base_role)


def _channel(*, set_permissions_fails: bool = False):
    channel = MagicMock(spec=discord.TextChannel)
    channel.id = SIGNUP_CHANNEL
    channel.set_permissions = AsyncMock(
        side_effect=RuntimeError("missing permissions") if set_permissions_fails else None
    )
    return channel


def _role(role_id: int, name: str = "role"):
    role = MagicMock(spec=discord.Role)
    role.id = role_id
    role.name = name
    return role


def _guild(*, channel=None, roles=None, missing_channel: bool = False):
    roles = roles if roles is not None else {BASE_ROLE: _role(BASE_ROLE, "Drivers"),
                                             MANAGER_ROLE: _role(MANAGER_ROLE, "Admins")}
    guild = MagicMock()
    guild.default_role = _role(1, "@everyone")
    guild.me = MagicMock()
    guild.get_channel = MagicMock(return_value=None if missing_channel else channel)
    guild.get_role = MagicMock(side_effect=lambda rid: roles.get(rid))
    return guild


_UNSET = object()


async def _make_cog(
    db_path: str,
    *,
    enabled: bool = True,
    config=_UNSET,
    wizards=None,
    guild=_UNSET,
    server_config=_UNSET,
) -> ModuleCog:
    """The command on the league's bot (`league_bot`), the reads the command makes of its
    services doubled over them, with its real change queue attached that nothing runs: what
    these tests read is the command's own work."""
    bot = await league_bot(db_path)
    answer_switch(bot.module_service, "signup", enabled)
    bot.signup_module_service.get_config = AsyncMock(
        return_value=_config() if config is _UNSET else config
    )
    bot.signup_module_service.get_all_active_wizards = AsyncMock(
        return_value=wizards if wizards is not None else []
    )
    bot.config_service.get_league_server_id = AsyncMock(return_value=SERVER_ID)
    bot.config_service.get_server_config = AsyncMock(
        return_value=_server_config() if server_config is _UNSET else server_config
    )
    bot.get_guild = MagicMock(
        return_value=_guild(channel=_channel()) if guild is _UNSET else guild
    )
    bot.output_router.post_log = AsyncMock(return_value=None)
    league_queue(bot, db_path, now=datetime(2026, 10, 13, 12, 0, tzinfo=timezone.utc))

    cog = ModuleCog.__new__(ModuleCog)
    cog.bot = bot
    return cog


def _interaction():
    interaction = MagicMock()
    interaction.guild_id = SERVER_ID
    interaction.user = MagicMock()
    interaction.user.id = ACTOR_ID
    interaction.user.display_name = "Admin"
    interaction.user.__str__ = lambda self: "Admin#0001"  # type: ignore[assignment]
    interaction.response = MagicMock()
    interaction.response.send_message = AsyncMock()
    interaction.response.defer = AsyncMock()
    interaction.response.is_done = MagicMock(return_value=False)
    interaction.followup = MagicMock()
    interaction.followup.send = AsyncMock()
    interaction.edit_original_response = AsyncMock()
    return interaction


def _replied(interaction) -> str:
    return "\n".join(
        str(call.args[0]) if call.args else str(call.kwargs.get("content", ""))
        for call in interaction.response.send_message.await_args_list
        + interaction.followup.send.await_args_list
        + interaction.edit_original_response.await_args_list
    )


async def _disable(cog, interaction) -> None:
    await cog._disable_signup(interaction)


async def _audit(db_path) -> list[dict]:
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT change_type, old_value FROM audit_entries",
        )
        return [dict(r) for r in await cursor.fetchall()]


# ---------------------------------------------------------------------------
# The league, for the switch-off the queue runs
# ---------------------------------------------------------------------------


async def _league(tmp_path: Any, *drivers: int, open_window: bool = False,
                  configured: bool = True) -> SeasonLeague:
    """`setup_league` in Configuration, the one stage of a live season at which `/module` switches
    signup, with the signup module on. *open_window*: the window open in the signup
    channel (620), its Sign Up button standing; otherwise, where *configured*, the module's
    configuration names the signup channel with the window closed, and where not it holds no
    configuration at all. Each of *drivers* is part-way through signing up (Pending Signup
    Completion, their wizard at its notes question), their own signup channel standing."""
    os.makedirs(str(tmp_path), exist_ok=True)
    league = await setup_league(tmp_path, stage="CONFIGURATION", signups_open=open_window)
    if not open_window:
        await league.switch("signup", True)
        if configured:
            await league.write(
                "INSERT OR REPLACE INTO signup_module_config (id, signup_channel_id, "
                "signups_open) VALUES (1, ?, 0)",
                LEAGUE_SIGNUP_CHANNEL,
            )
    for user_id in drivers:
        await signing_up(league, user_id, state="PENDING_SIGNUP_COMPLETION")
        await league.write(
            "UPDATE signup_wizard_records SET wizard_state = 'COLLECTING_NOTES' "
            "WHERE discord_user_id = ?",
            str(user_id),
        )
    return league


def _manager(league: SeasonLeague) -> Any:
    interaction = member_interaction(league.bot, user=tier_member("manager", member_id=ACTOR_ID))
    interaction.guild = league.guild
    interaction.command = MagicMock(qualified_name="module disable")
    return interaction


async def _switch_off(league: SeasonLeague) -> Any:
    """League manager 77 runs `/module disable signup`; gives his interaction."""
    cog = ModuleCog.__new__(ModuleCog)
    cog.bot = league.bot
    interaction = _manager(league)
    await cog._disable_signup(interaction)
    return interaction


async def _off_jobs(league: SeasonLeague) -> list[dict[str, Any]]:
    [change] = [row for row in await change_rows(league.db_path)
                if row["kind"] == MODULE_OFF_KIND]
    return await step_rows(league.db_path, change["id"])


async def _disables(league: SeasonLeague) -> list[dict[str, Any]]:
    return await league.rows(
        "SELECT change_type, old_value FROM audit_entries WHERE change_type = 'MODULE_DISABLE'"
    )


async def _log_lines(league: SeasonLeague) -> list[str]:
    return [str(line) for line in league.bot.log_channel.sent] + await queued_log_lines(
        league.db_path
    )


# ---------------------------------------------------------------------------
# The module goes off
# ---------------------------------------------------------------------------


async def test_the_module_is_disabled(tmp_path):
    """Manager 77 runs `/module disable signup` with the window closed. He is answered at once
    with an under-way line and the module is still on; when the queue runs, the module is off and
    his acknowledgement is updated to say it is disabled. The module's configuration names the
    signup channel (620), which has since been deleted from the server, and that does not stop
    the disable."""
    league = await _league(tmp_path)

    interaction = await _switch_off(league)

    assert acknowledgement(interaction).startswith("⏳")
    assert await league.bot.module_service.is_enabled("signup")

    await run_queue(league.bot)

    assert league.guild.get_channel(LEAGUE_SIGNUP_CHANNEL) is None
    assert not await league.bot.module_service.is_enabled("signup")
    assert updated_reply(interaction).startswith("✅")
    assert "disabled" in updated_reply(interaction)


async def test_disabling_twice_does_no_work(tmp_path):
    """The second call would close signups that are already closed and audit an event that did
    not happen: the manager is told the module is already disabled, and nothing is done or
    audited."""
    db_path = await _make_db(tmp_path, name="disable_twice")
    cog = await _make_cog(db_path, enabled=False)
    interaction = _interaction()

    await _disable(cog, interaction)

    assert "already disabled" in _replied(interaction)
    assert await _audit(db_path) == []
    assert [row for row in await change_rows(db_path)
            if row["kind"] == MODULE_OFF_KIND and row["state"] == "DONE"] == []


async def test_the_disable_is_audited(tmp_path):
    """Nothing is audited until the queue runs; then one MODULE_DISABLE row names the module."""
    league = await _league(tmp_path)

    await _switch_off(league)

    assert await _disables(league) == []

    await run_queue(league.bot)

    rows = await _disables(league)
    assert len(rows) == 1
    assert json.loads(rows[0]["old_value"]) == {"module": "signup"}


async def test_the_disable_is_logged(tmp_path):
    """Kimi is part-way through signing up when the module is disabled with the window open. Once
    the queue has run the switch-off, closing the window as its jobs, a line in the log channel
    names `/module disable signup`; until it runs, the module is still on."""
    league = await _league(tmp_path, SIGNING_UP, open_window=True)

    await _switch_off(league)

    assert await league.bot.module_service.is_enabled("signup")

    await run_queue(league.bot)

    assert not await league.bot.module_service.is_enabled("signup")
    assert any("/module disable signup" in line for line in await _log_lines(league))


@pytest.mark.xfail(strict=True, reason=NOT_YET_MANAGER_ROLE)
async def test_the_channel_is_kept_and_its_permissions_narrowed(tmp_path):
    """The configuration row names the signup channel (620) with the window closed. Once the
    switch-off has run, the row still stands and still names 620, and the acknowledgement says the
    channel, time slots and question settings are kept, that the channel stays hidden as it was,
    and that the manager role and the league admin role are no longer given Send Messages
    there until the module is switched on again. Which permissions change is pinned by
    `test_the_switch_off_leaves_the_channel_hidden_and_stops_the_league_roles_posting`."""
    league = await _league(tmp_path)

    interaction = await _switch_off(league)
    await run_queue(league.bot)

    assert [row["signup_channel_id"] for row in
            await league.rows("SELECT signup_channel_id FROM signup_module_config")] == [
        LEAGUE_SIGNUP_CHANNEL
    ]
    reply = updated_reply(interaction)
    assert "Its channel, time slots and question settings are kept" in reply
    assert (
        "The channel stays hidden as it was; the manager role and the league admin role are no "
        "longer given Send Messages there, which switching the module on again gives back."
    ) in reply


async def test_disabling_signup_keeps_both_roles(tmp_path):
    """They are the league's, not the module's (issue #276). Disabling signup deleted them
    with its configuration row, and a league that ran on without signups lost the base role
    another module reads and the driver role its season's end revokes. The base role (3001) and
    the driver role (3002) are set; once the switch-off has run both stand, and the
    acknowledgement says the two roles are kept. That the configuration and its channel stand too
    is `test_the_channel_is_kept_and_its_permissions_narrowed`'s."""
    league = await _league(tmp_path)
    await league.write("UPDATE server_configs SET base_role_id = ?, driver_role_id = 3002",
                       BASE_ROLE)

    interaction = await _switch_off(league)

    assert await league.bot.signup_module_service.get_config() is not None

    await run_queue(league.bot)

    config = await league.bot.config_service.get_server_config()
    assert (config.base_role_id, config.driver_role_id) == (BASE_ROLE, 3002)
    assert "base role and driver role" in updated_reply(interaction)


async def test_time_slots_and_settings_stand_again_after_a_re_enable(tmp_path):
    """Nothing the league configured goes (issue #127, #449). The slots and the three question
    settings live in tables no key joins to the configuration row, so nothing but the rule keeps
    them: a disable that cleared them too would pass every other test here. Every setting is away
    from its default, two slots are saved and the signup channel (620) is on the server, usable;
    the module is switched off through the queue (still on until it runs) and then enabled again
    through the queue: the settings and slots are as they were, the configuration still names 620,
    and the switch-on has set each permission `/signup channel` sets on it
    (`signup_channel_overwrites`) again."""
    from leaguebot.signup.services.signup_module_service import signup_channel_overwrites

    league = await _league(tmp_path)
    channel = _signup_channel(league)
    signup = league.bot.signup_module_service
    # Every setting away from its default, so a reset to defaults cannot pass for kept.
    await league.write(
        "INSERT OR REPLACE INTO signup_module_settings "
        "(id, nationality_required, time_type, time_image_required) "
        "VALUES (1, 0, 'SHORT_QUALIFICATION', 0)"
    )
    for day, time_hhmm in ((3, "19:00"), (6, "21:30")):
        await league.write(
            "INSERT INTO signup_availability_slots (day_of_week, time_hhmm) VALUES (?, ?)",
            day, time_hhmm,
        )
    settings, slots = await signup.get_settings(), await signup.get_slots()

    await _switch_off(league)
    assert await league.bot.module_service.is_enabled("signup")
    await run_queue(league.bot)
    assert not await league.bot.module_service.is_enabled("signup")
    cog = ModuleCog.__new__(ModuleCog)
    cog.bot = league.bot
    await cog._enable_signup(_manager(league))
    await run_queue(league.bot)

    assert await league.bot.module_service.is_enabled("signup")
    assert await signup.get_settings() == settings
    assert await signup.get_slots() == slots
    config = await signup.get_config()
    assert config is not None and config.signup_channel_id == LEAGUE_SIGNUP_CHANNEL
    wanted = signup_channel_overwrites(
        league.guild, await league.bot.config_service.get_server_config()
    )
    assert set(_put_back(channel)) == set(wanted)


async def test_a_window_closed_since_the_ask_refuses_the_switch_off(tmp_path):
    """`/module disable signup` is asked with the window open, left open by a season's end whose
    close was discarded, and before it runs the window is closed (`/signup close` has no stage
    gate): the jobs the change was asked with no longer fit, so it is refused as it starts, the
    module stays on, nothing is audited as disabled, the signup channel keeps the overwrites it
    needs while the module is on, and the member is told the window changed and to run the command
    again, word for word.

    The opposite case, a window opened since the ask, cannot arise: `/signup open` opens a window
    only from Waiting or Ongoing, and `/module disable signup` is refused at every stage a window
    opens into."""
    league = await _league(tmp_path, open_window=True)
    channel = _signup_channel(league)

    interaction = await _switch_off(league)
    await league.write("UPDATE signup_module_config SET signups_open = 0")
    await run_queue(league.bot)

    assert await league.bot.module_service.is_enabled("signup")
    assert await _disables(league) == []
    assert channel.set_permissions.await_count == 0
    assert updated_reply(interaction) == (
        "⛔ The signup window changed since this was asked. Nothing was changed. "
        "Run `/module disable signup` again."
    )


# ---------------------------------------------------------------------------
# Open signups, and the timers behind them
# ---------------------------------------------------------------------------


async def test_closed_signups_are_not_force_closed_again(tmp_path):
    """Closing transitions every in-progress driver and posts into their channels; running it
    over an already-closed signup would notice nobody and post nothing. With the window closed,
    the switch-off has no close job: only `switch_off`, and the `disarm_timers` and
    `narrow_overwrites` it plans."""
    league = await _league(tmp_path)

    await _switch_off(league)
    await run_queue(league.bot)

    assert [job["name"] for job in await _off_jobs(league)] == [
        "switch_off", "disarm_timers", "narrow_overwrites",
    ]


async def test_the_close_timer_is_cancelled(tmp_path):
    """A scheduled automatic close firing against a disabled module would close the window over
    a league that has already stood the module down: once the switch-off has run, the close
    timer is cancelled."""
    league = await _league(tmp_path)

    await _switch_off(league)
    await run_queue(league.bot)

    assert [c.args[0] for c in league.bot.scheduler_service.disarm.call_args_list
            ].count("signup.close_timer") == 1


async def test_every_open_wizards_jobs_are_cancelled(tmp_path):
    """Two timers per driver. Left armed, the inactivity timeout would transition a driver whose
    signup no longer exists, and the delete timer would remove a channel a league has since
    repurposed. Kimi (105) and driver 107 are part-way through signing up, the window closed:
    once the switch-off has run, each one's inactivity and channel-deletion timers are
    disarmed."""
    league = await _league(tmp_path, SIGNING_UP, OTHER)

    await _switch_off(league)
    await run_queue(league.bot)

    disarmed = {call.args[:2] for call in league.bot.scheduler_service.disarm.call_args_list}
    assert disarmed >= {
        (INACTIVITY_TIMER, str(SIGNING_UP)),
        (DELETE_TIMER, str(SIGNING_UP)),
        (INACTIVITY_TIMER, str(OTHER)),
        (DELETE_TIMER, str(OTHER)),
    }


async def test_switching_signup_off_keeps_a_held_channel_s_deletion(tmp_path):
    """Kimi (105) presses Cancel Signup part-way through signing up and the queue runs: his
    signup channel is held, its deletion armed a day on, as he is told. Within that day league
    manager 77 runs `/module disable signup` and the queue runs: the switch-off disarms no
    deletion of Kimi's channel, so it is still deleted on time."""
    from leaguebot.signup.services.signup_views import WithdrawButtonView
    from tests.support.season_league import SIGNUP_CHANNEL_BASE

    league = await _league(tmp_path, SIGNING_UP)
    press = member_interaction(league.bot, user=league._member(SIGNING_UP))
    press.guild = league.guild
    press.channel_id = SIGNUP_CHANNEL_BASE + SIGNING_UP
    press.channel = league.channel(SIGNUP_CHANNEL_BASE + SIGNING_UP)
    view = WithdrawButtonView(str(SIGNING_UP), league.bot.change_queue)
    await view.withdraw_button.callback(press)
    await run_queue(league.bot)
    assert [call.args[:2] for call in league.bot.scheduler_service.arm_once.call_args_list
            if call.args and call.args[0] == DELETE_TIMER] == [(DELETE_TIMER, str(SIGNING_UP))]

    disarms_before = len(league.bot.scheduler_service.disarm.call_args_list)

    await _switch_off(league)
    await run_queue(league.bot)

    assert await _disables(league) != []
    disarmed = {call.args[:2] for call
                in league.bot.scheduler_service.disarm.call_args_list[disarms_before:]}
    assert (DELETE_TIMER, str(SIGNING_UP)) not in disarmed


async def test_a_league_with_no_configuration_still_disables(tmp_path):
    """A module toggled on and never configured: there are no wizards, no channel and no timers,
    and the flag still has to come down. The switch-off's only job is `switch_off`, the module is
    off and one MODULE_DISABLE is audited."""
    league = await _league(tmp_path, configured=False)

    await _switch_off(league)
    await run_queue(league.bot)

    assert [job["name"] for job in await _off_jobs(league)] == ["switch_off"]
    assert not await league.bot.module_service.is_enabled("signup")
    assert len(await _disables(league)) == 1


# ---------------------------------------------------------------------------
# The channel's permissions
# ---------------------------------------------------------------------------


def _signup_channel(league: SeasonLeague, *, set_permissions_fails: bool = False) -> Any:
    """The signup channel (620) as a double that records its permission edits, on the server
    with every permission the bot needs there held, and with no overwrite standing on it."""
    channel = _channel(set_permissions_fails=set_permissions_fails)
    channel.id = LEAGUE_SIGNUP_CHANNEL
    channel.guild = league.guild
    channel.overwrites = {}
    channel.overwrites_for = MagicMock(side_effect=lambda _target: discord.PermissionOverwrite())
    channel.permissions_for = MagicMock(return_value=discord.Permissions.all())
    finding = league.guild.get_channel.side_effect
    league.guild.get_channel = MagicMock(
        side_effect=lambda cid: channel if int(cid) == LEAGUE_SIGNUP_CHANNEL else finding(cid)
    )
    return channel


def _put_back(channel: Any) -> list[Any]:
    """Every target the channel was given an overwrite for, in order."""
    return [
        call.args[0] for call in channel.set_permissions.await_args_list
        if call.kwargs.get("overwrite") is not None
    ]


def _cleared(channel: Any) -> list[Any]:
    return [
        call.args[0] for call in channel.set_permissions.await_args_list
        if call.kwargs.get("overwrite") is None
    ]


def _narrowed(*, league_own: bool = False) -> discord.PermissionOverwrite:
    """What the switch-off leaves the manager role and the league admin role on the signup
    channel: View Channel and Use Application Commands allowed, Send Messages unset, and, where
    *league_own*, the Add Reactions the league set by hand beside them."""
    overwrite = _league_own() if league_own else discord.PermissionOverwrite()
    overwrite.update(view_channel=True, use_application_commands=True)
    return overwrite


async def test_the_switch_off_leaves_the_channel_hidden_and_stops_the_league_roles_posting(
    tmp_path
):
    """The base role is 3001, and the signup channel (620) stands as `/signup channel` set it, with
    the Add Reactions the league set by hand for its manager role beside the bot's. Manager 77
    switches signup off: nothing on 620 changes until the queue runs. Once the switch-off's
    `narrow_overwrites` job has run, after `switch_off` and not before, @everyone's, the bot's and
    the base role's overwrites are untouched; the manager role is left View Channel and Use
    Application Commands allowed with Send Messages unset and its Add Reactions kept, and the
    league admin role the same without Add Reactions."""
    from leaguebot.signup.services.signup_module_service import signup_channel_overwrites

    league = await _league(tmp_path)
    await league.write("UPDATE server_configs SET base_role_id = ?", BASE_ROLE)
    channel = _signup_channel(league)
    config = await league.bot.config_service.get_server_config()
    guild = league.guild
    manager_role = guild.get_role(config.manager_role_id)
    admin_role = guild.get_role(config.league_admin_role_id)
    standing = signup_channel_overwrites(guild, config)
    standing[manager_role].update(add_reactions=True)
    _standing(channel, standing)

    await _switch_off(league)

    assert channel.set_permissions.await_count == 0

    await run_queue(league.bot)

    edits = _last_edits(channel)
    assert {guild.default_role, guild.me, guild.get_role(BASE_ROLE)}.isdisjoint(edits)
    assert edits == {
        manager_role: _narrowed(league_own=True),
        admin_role: _narrowed(),
    }
    assert [job["name"] for job in await _off_jobs(league)] == [
        "switch_off", "disarm_timers", "narrow_overwrites",
    ]


async def test_a_league_admin_role_that_has_been_deleted_is_stepped_over(tmp_path):
    """The league's admin role has been deleted from the server, its overwrite on the signup
    channel (620) with it. Manager 77 switches signup off and the queue runs: the manager role
    alone is narrowed, to View Channel and Use Application Commands allowed with Send Messages
    unset, and nothing else on 620 is changed."""
    league = await _league(tmp_path)
    config = await league.bot.config_service.get_server_config()
    league.roles_gone.add(config.league_admin_role_id)
    channel = _signup_channel(league)

    await _switch_off(league)
    await run_queue(league.bot)

    assert _last_edits(channel) == {
        league.guild.get_role(config.manager_role_id): _narrowed(),
    }


async def test_a_server_with_no_configuration_row_narrows_nothing(tmp_path):
    """The manager role and the league admin role come from the server config, and a server
    without one is a broken state that must not stop the module being disabled: the switch-off
    runs, nothing on the signup channel (620) is changed, and the module is off."""
    league = await _league(tmp_path)
    channel = _signup_channel(league)
    league.bot.config_service.get_server_config = AsyncMock(return_value=None)

    await _switch_off(league)
    await run_queue(league.bot)

    assert channel.set_permissions.await_count == 0
    assert not await league.bot.module_service.is_enabled("signup")


async def test_a_discarded_switch_off_leaves_the_overwrites_standing(tmp_path, monkeypatch):
    """The switch-off's save fails, the queue stops at it and a league admin discards it: the
    module is still on, the reply says so and the signup channel keeps its overwrites."""
    from tests.support.change_queue import discard_job, stopped_job

    league = await _league(tmp_path)
    channel = _signup_channel(league)
    monkeypatch.setattr(
        type(league.bot.signup_module_service), "switch_off_on",
        AsyncMock(side_effect=RuntimeError("the save failed")),
    )
    interaction = await _switch_off(league)
    await run_queue(league.bot)
    assert (await stopped_job(league.db_path) or {}).get("name") == "switch_off"

    await discard_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert await league.bot.module_service.is_enabled("signup")
    assert channel.set_permissions.await_count == 0
    assert "still on" in updated_reply(interaction)


@pytest.mark.xfail(strict=True, reason=NOT_YET_MANAGER_ROLE)
@pytest.mark.parametrize("open_window", [False, True], ids=["window-closed", "window-open"])
async def test_a_permissions_failure_does_not_fail_the_disable(tmp_path, open_window):
    """A module left half-disabled is worse than a channel with a stale overwrite: one is
    repairable by hand, the other needs the toggle run again in a state it may refuse. Discord
    refuses every overwrite change on the signup channel, with the window closed and with it open:
    the manager is answered with an under-way line, the module still on; once the queue has run,
    the module is off and the acknowledgement says it is disabled; the acknowledgement and a log
    line name the signup channel (620) and say to remove Send Messages there by hand, the
    acknowledgement's notice saying that Send Messages could not be taken off the manager role
    or the league admin role there. That line is a notice beside the switch-off's Success line,
    never an Incomplete of its own: after the Success line with the window closed, and before it
    with the window open, where narrowing the permissions runs ahead of the line that records the
    switch-off."""
    league = await _league(tmp_path, open_window=open_window)
    # An open window's channel already stands, holding the Sign Up button the close takes down.
    refusing = (
        league.guild.get_channel(LEAGUE_SIGNUP_CHANNEL) if open_window else _signup_channel(league)
    )
    refusing.set_permissions = AsyncMock(side_effect=RuntimeError("missing permissions"))
    refusing.overwrites_for = MagicMock(side_effect=lambda _target: discord.PermissionOverwrite())

    interaction = await _switch_off(league)

    assert acknowledgement(interaction).startswith("⏳")
    assert await league.bot.module_service.is_enabled("signup")

    await run_queue(league.bot)

    assert not await league.bot.module_service.is_enabled("signup")
    assert "disabled" in updated_reply(interaction)
    named = f"<#{LEAGUE_SIGNUP_CHANNEL}>"
    assert named in updated_reply(interaction) and "by hand" in updated_reply(interaction)
    assert (
        "\n⚠️ Send Messages could not be taken off the manager role or the league admin role "
        f"on the signup channel {named}: remove it by hand." in updated_reply(interaction)
    )
    lines = await _log_lines(league)
    notices = [
        index for index, line in enumerate(lines)
        if f"| /module disable signup | Send Messages left on the signup channel {named}: remove "
        "it by hand." in line
    ]
    successes = [
        index for index, line in enumerate(lines) if "| /module disable signup | Success" in line
    ]
    assert len(notices) == 1 and len(successes) == 1
    assert not any("Incomplete" in line for line in lines)
    assert not any("\n  not done: " in line for line in lines)
    assert (notices[0] < successes[0]) == open_window


async def test_a_league_with_no_signup_channel_reverts_nothing(tmp_path):
    """Nothing was ever applied, so there is nothing to revert, and asking Discord for
    channel `None` would raise: the module's configuration names no channel, and the
    switch-off's jobs are `switch_off` and the `disarm_timers` after it, with no
    `narrow_overwrites`."""
    league = await _league(tmp_path, configured=False)
    await league.write(
        "INSERT INTO signup_module_config (id, signup_channel_id, signups_open) "
        "VALUES (1, NULL, 0)"
    )
    channel = _signup_channel(league)

    await _switch_off(league)
    await run_queue(league.bot)

    assert [job["name"] for job in await _off_jobs(league)] == ["switch_off", "disarm_timers"]
    assert channel.set_permissions.await_count == 0
    assert not await league.bot.module_service.is_enabled("signup")


async def test_a_guild_the_bot_has_left_does_not_stop_the_disable(tmp_path):
    """The database half can be put right without Discord: with the league's server out of
    the bot's reach, the module is still on until the queue runs, and the switch-off then turns
    it off and audits it."""
    league = await _league(tmp_path)
    league.bot.get_guild = MagicMock(return_value=None)

    await _switch_off(league)

    assert await league.bot.module_service.is_enabled("signup")

    await run_queue(league.bot)

    assert not await league.bot.module_service.is_enabled("signup")
    assert len(await _disables(league)) == 1


# ---------------------------------------------------------------------------
# The bot's permissions put back as signup comes on again
# ---------------------------------------------------------------------------

#: What the switch-on tells the league where it cannot take back the permissions it put on the
#: signup channel (620).
LEFT = (
    f"Permissions the bot put on the signup channel <#{LEAGUE_SIGNUP_CHANNEL}> were left there: "
    "run `/module enable signup` again, or remove them by hand."
)
#: What the switch-on tells the league where it took back all it put and stayed off.
STILL_OFF = "The module is still off. Run `/module enable signup` again once the fault is cleared."
#: A new base role, set while signup is off.
NEW_BASE_ROLE = 3005


async def _off_with_the_channel_kept(tmp_path: Any) -> tuple[SeasonLeague, Any]:
    """`_league`, its base role 3001, signup switched off with its configuration kept as the
    switch-off keeps it (the signup channel 620, the window closed), and 620 on the server, usable
    and with no overwrite standing on it. Gives the league and the channel."""
    league = await _league(tmp_path)
    await league.write("UPDATE server_configs SET base_role_id = ?", BASE_ROLE)
    await league.switch("signup", False)
    return league, _signup_channel(league)


async def _switch_on(league: SeasonLeague) -> Any:
    """League manager 77 runs `/module enable signup`; gives his interaction."""
    cog = ModuleCog.__new__(ModuleCog)
    cog.bot = league.bot
    interaction = _manager(league)
    interaction.command = MagicMock(qualified_name="module enable")
    await cog._enable_signup(interaction)
    return interaction


async def _wanted(league: SeasonLeague) -> dict[Any, Any]:
    """Every permission `/signup channel` sets on the signup channel, by target, as the server's
    roles stand now."""
    from leaguebot.signup.services.signup_module_service import signup_channel_overwrites

    return signup_channel_overwrites(
        league.guild, await league.bot.config_service.get_server_config()
    )


def _refusing(channel: Any, *, put_on: Any = None, taken_off: Any = None) -> None:
    """Discord refuses the bot's permissions put on the channel for *put_on*, and taking off
    *taken_off*'s; every other edit is recorded and goes through."""

    async def _edit(target: Any, **kwargs: Any) -> None:
        putting = kwargs.get("overwrite") is not None
        if (putting and target is put_on) or (not putting and target is taken_off):
            raise http_error(discord.Forbidden, status=403, text="Missing Permissions")

    channel.set_permissions = AsyncMock(side_effect=_edit)


def _set_before(channel: Any, refused: Any) -> list[Any]:
    """The targets the switch-on put permissions on before Discord refused *refused*'s."""
    put = _put_back(channel)
    assert refused in put, "the refused target's permissions were never put on the channel"
    return put[: put.index(refused)]


#: A role the bot sets nothing for on the signup channel, which the league gave an overwrite there.
LEAGUE_ROLE = 3009


def _league_own() -> discord.PermissionOverwrite:
    """The permission a league set by hand on 620 for a target the bot sets too: Add Reactions."""
    return discord.PermissionOverwrite(add_reactions=True)


def _league_role_own() -> discord.PermissionOverwrite:
    """The overwrite the league set by hand on 620 for its own role 3009."""
    return discord.PermissionOverwrite(view_channel=True, send_messages=True)


def _standing(channel: Any, overwrites: dict[Any, discord.PermissionOverwrite]) -> None:
    """620 holding *overwrites*, by target, as Discord reads them back: a fresh copy each time."""

    def _copy(overwrite: discord.PermissionOverwrite) -> discord.PermissionOverwrite:
        return discord.PermissionOverwrite.from_pair(*overwrite.pair())

    channel.overwrites = {target: _copy(overwrite) for target, overwrite in overwrites.items()}
    channel.overwrites_for = MagicMock(
        side_effect=lambda target: _copy(overwrites.get(target, discord.PermissionOverwrite()))
    )


def _last_edits(channel: Any) -> dict[Any, Any]:
    """Each target's last permission edit on the channel: the overwrite it was given, or None
    where it was cleared."""
    return {
        call.args[0]: call.kwargs.get("overwrite")
        for call in channel.set_permissions.await_args_list
    }


async def _enables(league: SeasonLeague) -> list[dict[str, Any]]:
    return await league.rows(
        "SELECT change_type FROM audit_entries WHERE change_type = 'MODULE_ENABLE'"
    )


@pytest.mark.parametrize("league_own", [False, True],
                         ids=["nothing standing", "the league's own standing"])
async def test_switching_signup_back_on_puts_the_permissions_back_with_the_current_base_role(
    tmp_path, league_own
):
    """Signup is off with the signup channel (620) kept, and while it is off the league's base role
    is changed from 3001 to 3005. Where *league_own*, the league has also set by hand, on 620,
    Add Reactions for 3005 and an overwrite for its own role 3009, which the bot sets nothing for,
    and has granted the bot Mention @everyone, @here and All Roles there. Manager 77 switches
    signup on and the queue runs: signup is on, and the bot's permissions are put on 620 for each
    target `/signup channel` sets as the roles stand now: 3005 is given the base role's
    permissions, alongside the league's Add Reactions where it set one, 3001 is given none, 3009's
    overwrite is not touched, and the bot keeps the mention permission where it was granted and is
    not given it where it was not."""
    league, channel = await _off_with_the_channel_kept(tmp_path)
    await league.write("UPDATE server_configs SET base_role_id = ?", NEW_BASE_ROLE)
    new_role = league.guild.get_role(NEW_BASE_ROLE)
    league_role = league.guild.get_role(LEAGUE_ROLE)
    if league_own:
        _standing(channel, {
            new_role: _league_own(), league_role: _league_role_own(),
            league.guild.me: discord.PermissionOverwrite(mention_everyone=True),
        })

    await _switch_on(league)
    await run_queue(league.bot)

    assert await league.bot.module_service.is_enabled("signup")
    wanted = await _wanted(league)
    assert set(_put_back(channel)) == set(wanted)
    assert league.guild.get_role(BASE_ROLE) not in _put_back(channel)
    assert league_role not in _last_edits(channel)
    [given] = [call.kwargs["overwrite"] for call in channel.set_permissions.await_args_list
               if call.args[0] is new_role]
    expected = _league_own() if league_own else discord.PermissionOverwrite()
    expected.update(**{name: value for name, value in wanted[new_role] if value is not None})
    assert given == expected
    [bot_own] = [call.kwargs["overwrite"] for call in channel.set_permissions.await_args_list
                 if call.args[0] is league.guild.me]
    assert bot_own.mention_everyone is (True if league_own else None)


async def test_a_restore_discord_refuses_part_way_leaves_signup_off_and_takes_back_what_it_set(
    tmp_path
):
    """Signup is off with 620 kept. Manager 77 switches it on; putting the bot's permissions back,
    the bot's own go on before @everyone's, and Discord refuses the third target's (the base role,
    3001). Each target put on before it is taken off again, in the reverse of the order they went
    on, so @everyone's deny comes off before the bot's view; the refused one is not touched again,
    signup stays off, nothing is audited as enabled, nothing stops the queue, and the reply says
    the module is still off and to run the command again, with nothing said to be left on the
    channel."""
    from tests.support.change_queue import stopped_job

    league, channel = await _off_with_the_channel_kept(tmp_path)
    refused = list(await _wanted(league))[2]
    _refusing(channel, put_on=refused)

    interaction = await _switch_on(league)
    await run_queue(league.bot)

    set_before = _set_before(channel, refused)
    assert set_before == [league.guild.me, league.guild.default_role]
    assert _cleared(channel) == list(reversed(set_before))
    assert not await league.bot.module_service.is_enabled("signup")
    assert await _enables(league) == []
    assert await stopped_job(league.db_path) is None
    reply = updated_reply(interaction)
    assert STILL_OFF in reply
    assert "were left there" not in reply


async def test_a_restore_that_cannot_take_back_what_it_set_says_so(tmp_path):
    """As above, Discord refuses the third target's permissions, and refuses too to take off the
    first's (@everyone's). Signup stays off; the reply, and the failure line beneath its ❌, name
    the signup channel and say to run `/module enable signup` again or remove them by hand."""
    league, channel = await _off_with_the_channel_kept(tmp_path)
    targets = list(await _wanted(league))
    _refusing(channel, put_on=targets[2], taken_off=targets[0])

    interaction = await _switch_on(league)
    await run_queue(league.bot)

    assert not await league.bot.module_service.is_enabled("signup")
    assert LEFT in updated_reply(interaction)
    assert any(line.startswith("❌") and LEFT in line for line in await _log_lines(league))


@pytest.mark.parametrize(
    "take_back, league_own",
    [("goes through", False), ("is refused", False), ("goes through", True)],
    ids=["goes through", "is refused", "goes through over the league's own"],
)
async def test_a_save_that_faults_after_the_restore_takes_the_permissions_back(
    tmp_path, take_back, league_own
):
    """Signup is off with 620 kept. Where *league_own*, the league has set by hand, on 620, Add
    Reactions for the base role 3001 and an overwrite for its own role 3009, which the bot sets
    nothing for. Manager 77 switches it on; every permission is put back, then the save fails (the
    database refuses the flag). Every target put on is taken back to what stood before, 3001 to the
    league's Add Reactions exactly and every other to no overwrite, 3009 is never touched, and
    signup stays off. Where Discord takes them all back, the reply says the module is still off and
    nothing is said to be left; where it refuses to take off @everyone's, the reply and the failure
    line name the signup channel and what to do, and no log line names `StepFailedOnDiscord`."""
    league, channel = await _off_with_the_channel_kept(tmp_path)
    targets = list(await _wanted(league))
    base_role = league.guild.get_role(BASE_ROLE)
    standing = {base_role: _league_own()} if league_own else {}
    if league_own:
        _standing(channel, {**standing, league.guild.get_role(LEAGUE_ROLE): _league_role_own()})
    _refusing(channel, taken_off=targets[0] if take_back == "is refused" else None)
    await league.write(
        "CREATE TRIGGER refuse_signup_on BEFORE UPDATE OF signup_module_enabled ON server_configs "
        "WHEN NEW.signup_module_enabled = 1 BEGIN SELECT RAISE(ABORT, 'the save failed'); END"
    )

    interaction = await _switch_on(league)
    await run_queue(league.bot)

    assert set(_put_back(channel)) == set(targets)
    assert _last_edits(channel) == {target: standing.get(target) for target in targets}
    assert not await league.bot.module_service.is_enabled("signup")
    reply = updated_reply(interaction)
    if take_back == "goes through":
        assert STILL_OFF in reply
        assert "were left there" not in reply
    else:
        assert LEFT in reply
        lines = await _log_lines(league)
        assert any(line.startswith("❌") and LEFT in line for line in lines)
        assert not any("StepFailedOnDiscord" in line for line in lines)


async def test_a_restore_run_again_after_a_stop_takes_back_to_the_first_record(tmp_path):
    """Signup is off with 620 kept, no overwrite standing on it. Manager 77 switches it on and the
    queue runs until the bot's permissions on 620 have been recorded. The bot then stops part-way
    through putting them back, leaving the first two targets' permissions on 620, and is started
    again: the switch-on carries on, putting them back again, and Discord refuses the third
    target's. Each target it put on is taken back to what the first record found, no overwrite at
    all, not to the permissions the stop left, and signup stays off."""
    from leaguebot.signup.services.module_switch_settings import RECORD_PERMISSIONS
    from tests.support.change_queue import maybe_await, restart_queue

    recorded = getattr(RECORD_PERMISSIONS, "name", RECORD_PERMISSIONS)
    league, channel = await _off_with_the_channel_kept(tmp_path)
    wanted = await _wanted(league)
    targets = list(wanted)
    _refusing(channel, put_on=targets[2])

    await _switch_on(league)
    for _ in range(12):
        if any(row["name"] == recorded and row["done_at"] is not None
               for row in await step_rows(league.db_path)):
            break
        await run_queue(league.bot, steps=1)
    assert _put_back(channel) == []
    # The stop part-way through: the first two targets' permissions are on the channel.
    channel.overwrites = {target: wanted[target] for target in targets[:2]}
    channel.overwrites_for = MagicMock(
        side_effect=lambda target: channel.overwrites.get(target, discord.PermissionOverwrite())
    )

    await restart_queue(league.bot)
    try:
        await run_queue(league.bot)
    finally:
        await maybe_await(league.bot.change_queue.stop())

    set_before = _set_before(channel, targets[2])
    assert set_before
    assert set(_cleared(channel)) == set(set_before)
    assert not await league.bot.module_service.is_enabled("signup")


def _hiding(channel: Any, standing: dict[Any, discord.PermissionOverwrite]) -> dict[Any, Any]:
    """620 as Discord keeps it, holding *standing* to begin with: each permission edit changes what
    stands, and Discord refuses any edit (403 Missing Access) made while @everyone is denied View
    Channel and the bot is not allowed it, the channel then being hidden from the bot. Gives what
    stands, by target, which each edit keeps up to date."""
    guild = channel.guild

    def _copy(overwrite: discord.PermissionOverwrite) -> discord.PermissionOverwrite:
        return discord.PermissionOverwrite.from_pair(*overwrite.pair())

    held = {target: _copy(overwrite) for target, overwrite in standing.items()}

    def _hidden() -> bool:
        everyone = held.get(guild.default_role, discord.PermissionOverwrite())
        bot = held.get(guild.me, discord.PermissionOverwrite())
        return everyone.view_channel is False and bot.view_channel is not True

    async def _edit(target: Any, *, overwrite: Any = None, **permissions: Any) -> None:
        if _hidden():
            raise http_error(discord.Forbidden, status=403, text="Missing Access", code=50001)
        if permissions:
            overwrite = discord.PermissionOverwrite(**permissions)
        if overwrite is None or overwrite.is_empty():
            held.pop(target, None)
        else:
            held[target] = _copy(overwrite)
        channel.overwrites = {each: _copy(kept) for each, kept in held.items()}

    channel.overwrites = {each: _copy(kept) for each, kept in held.items()}
    channel.overwrites_for = MagicMock(
        side_effect=lambda target: _copy(held.get(target, discord.PermissionOverwrite()))
    )
    channel.set_permissions = AsyncMock(side_effect=_edit)
    return held


@pytest.mark.parametrize(
    "switched_off",
    [
        pytest.param(True, id="as the switch-off leaves it"),
        pytest.param(False, id="cleared by hand"),
    ],
)
async def test_signup_switched_off_and_on_again_comes_back_on_with_the_bot_still_seeing_its_channel(
    tmp_path, switched_off
):
    """The league's base role is 3001 and its signup channel (620) is kept, Discord refusing any
    edit on 620 while it hides the channel from the bot (@everyone denied View Channel, the bot not
    allowed it). Where *switched_off*, 620 stands as `/signup channel` set it and manager 77
    switches signup off through the queue; otherwise signup is already off and the league has
    cleared every overwrite on 620 by hand. Manager 77 then switches signup on and the queue runs:
    signup is on at the first attempt, and 620 holds each permission `/signup channel` sets on top
    of what stood: as the switch-off left it, the manager role and the league admin role keep
    the Use Application Commands it gave them beside the View Channel and Send Messages the
    switch-on gives back; cleared by hand, exactly what `/signup channel` sets."""
    league = await _league(tmp_path)
    await league.write("UPDATE server_configs SET base_role_id = ?", BASE_ROLE)
    channel = _signup_channel(league)
    wanted = await _wanted(league)
    config = await league.bot.config_service.get_server_config()
    league_roles = (
        league.guild.get_role(config.manager_role_id),
        league.guild.get_role(config.league_admin_role_id),
    )
    if switched_off:
        held = _hiding(channel, wanted)
        await _switch_off(league)
        await run_queue(league.bot)
        assert not await league.bot.module_service.is_enabled("signup")
    else:
        await league.switch("signup", False)
        held = _hiding(channel, {})

    await _switch_on(league)
    await run_queue(league.bot)

    assert await league.bot.module_service.is_enabled("signup")
    expected = {target: discord.PermissionOverwrite.from_pair(*overwrite.pair())
                for target, overwrite in wanted.items()}
    if switched_off:
        for role in league_roles:
            expected[role].update(use_application_commands=True)
    assert held == expected


def _given(call: Any) -> Any:
    """The overwrite a permission edit gave its target, from `overwrite=` or from the permissions
    named one by one; None where it cleared the target's overwrite."""
    if call.kwargs.get("overwrite") is not None:
        return call.kwargs["overwrite"]
    named = {name: value for name, value in call.kwargs.items() if name != "overwrite"}
    return discord.PermissionOverwrite(**named) if named else None


async def _base_role_changed_while_off(league: SeasonLeague) -> None:
    """The league's base role changed from 3001 to 3005, and the "base role changed" hook signup
    subscribes to called as `/bot base-role` calls it."""
    from leaguebot.framework.utils.hooks import AwaitedHook
    from leaguebot.signup.wiring import sign_up_to_base_role_changed

    league.bot.base_role_changed = AwaitedHook()
    sign_up_to_base_role_changed(league.bot)
    await league.write("UPDATE server_configs SET base_role_id = ?", NEW_BASE_ROLE)
    await league.bot.base_role_changed.call(
        league.guild, BASE_ROLE, league.guild.get_role(NEW_BASE_ROLE)
    )


async def test_a_base_role_changed_while_signup_is_off_moves_the_kept_channel_s_base_role_permissions(
    tmp_path
):
    """Signup is off with 620 kept and held by no other setting. The league's base role is changed
    from 3001 to 3005 through the hook `/bot base-role` calls: 3001's overwrite on 620 is cleared,
    and 3005 is given View Channel and Use Application Commands allowed and Send Messages denied,
    as when signup is on; nothing else on 620 is changed."""
    league, channel = await _off_with_the_channel_kept(tmp_path)

    await _base_role_changed_while_off(league)

    assert {call.args[0]: _given(call) for call in channel.set_permissions.await_args_list} == {
        league.guild.get_role(BASE_ROLE): None,
        league.guild.get_role(NEW_BASE_ROLE): discord.PermissionOverwrite(
            view_channel=True, send_messages=False, use_application_commands=True
        ),
    }


async def test_a_base_role_changed_while_signup_is_off_leaves_a_kept_channel_another_setting_took_alone(
    tmp_path
):
    """Signup is off with 620 kept, and the league has since made 620 its hub channel, a setting
    of core's. The league's base role is changed from 3001 to 3005 through the hook `/bot
    base-role` calls: no permission on 620 is changed, the channel being the hub's now."""
    league, channel = await _off_with_the_channel_kept(tmp_path)
    await league.write("UPDATE server_configs SET hub_channel_id = ?", LEAGUE_SIGNUP_CHANNEL)

    await _base_role_changed_while_off(league)

    assert channel.set_permissions.await_count == 0


# ---------------------------------------------------------------------------
# A close that went wrong, and a switch-off discarded after it
# ---------------------------------------------------------------------------


async def _season_stage(league: SeasonLeague) -> str:
    [row] = await league.rows("SELECT stage FROM seasons")
    return str(row["stage"])


def _failed_steps(lines: list[str]) -> list[str]:
    """The steps the switch-off's one line names as not done, each from its `not done:` key."""
    [line] = {each for each in lines if "drivers returned to Not Signed Up" in each}
    return [step.split("\n")[0] for step in line.split("\n  not done: ")[1:]]


async def test_a_discarded_closed_notice_is_named_and_the_season_stays_in_configuration(tmp_path):
    """Kimi is still signing up, the window is open (left open by an earlier season's end whose
    close was discarded) and the new season is in Configuration. Manager 77 disables signup;
    Discord refuses "Signups are now closed" in the signup channel, and a league admin discards
    that job. The module goes off, the season stays in Configuration, a window closed by the
    switch-off belonging to no stage, and the reply and the line both say the closed notice could
    not be posted."""
    from tests.support.change_queue import discard_job

    league = await _league(tmp_path, SIGNING_UP, open_window=True)
    league.channel(LEAGUE_SIGNUP_CHANNEL).fail_when = (
        lambda content, _kwargs: "Signups are now closed" in str(content)
    )
    interaction = await _switch_off(league)
    await run_queue(league.bot)

    await discard_job(league.bot)

    assert not await league.bot.module_service.is_enabled("signup")
    assert await _season_stage(league) == "CONFIGURATION"
    assert "closed notice could not be posted" in updated_reply(interaction)
    assert "The module is off, but not every step succeeded" in updated_reply(interaction)
    assert _failed_steps(await _log_lines(league)) == [
        "The closed notice could not be posted in the signup channel."
    ]


async def test_a_discarded_return_of_the_drivers_says_the_button_was_left_standing(tmp_path, monkeypatch):
    """The first job of the close, returning the drivers still signing up, fails and is discarded.
    Nothing after it was planned, so the Sign Up button stands and no closed notice was posted:
    the reply and the line say so, the module goes off, the season stays in Configuration, and the
    window is not said to be closed. The configuration kept through the switch-off reads the
    window closed, with no Sign Up button and no close time, so signup comes back on closed."""
    from leaguebot.signup.services.signup_module_service import SignupModuleService
    from tests.support.change_queue import discard_job

    league = await _league(tmp_path, SIGNING_UP, open_window=True)
    monkeypatch.setattr(
        SignupModuleService, "end_wizard_on", AsyncMock(side_effect=RuntimeError("the save failed"))
    )
    interaction = await _switch_off(league)
    await run_queue(league.bot)

    await discard_job(league.bot)

    assert not await league.bot.module_service.is_enabled("signup")
    assert await _season_stage(league) == "CONFIGURATION"
    reply = updated_reply(interaction)
    assert "Sign Up button was left standing" in reply
    assert "The window is closed" not in reply
    assert any("Sign Up button was left standing" in step
               for step in _failed_steps(await _log_lines(league)))
    assert await league.rows(
        "SELECT signup_channel_id, signups_open, signup_button_message_id, close_at "
        "FROM signup_module_config"
    ) == [{"signup_channel_id": LEAGUE_SIGNUP_CHANNEL, "signups_open": 0,
           "signup_button_message_id": None, "close_at": None}]


async def test_a_switch_off_discarded_after_the_close_says_what_the_close_did(tmp_path, monkeypatch):
    """The window is open and Kimi still signing up. The close's jobs run, then the switch-off's
    save fails and a league admin discards it. The module is still on, but the window was
    closed and Kimi returned: the reply says so rather than that nothing was changed, and the one
    line records the close and the discard."""
    from tests.support.change_queue import discard_job

    league = await _league(tmp_path, SIGNING_UP, open_window=True)
    monkeypatch.setattr(
        type(league.bot.signup_module_service), "switch_off_on",
        AsyncMock(side_effect=RuntimeError("the save failed")),
    )
    interaction = await _switch_off(league)
    await run_queue(league.bot)

    await discard_job(league.bot)

    assert await league.bot.module_service.is_enabled("signup")
    reply = updated_reply(interaction)
    assert "Nothing was changed" not in reply
    assert "Signups were closed first, returning 1 driver(s)" in reply
    [line] = {each for each in await _log_lines(league)
              if "drivers returned to Not Signed Up" in each}
    assert "Incomplete" in line and "drivers returned to Not Signed Up: 1" in line
    assert "drivers_returned_to_not_signed_up" not in line
    assert "could not be turned off" in line
