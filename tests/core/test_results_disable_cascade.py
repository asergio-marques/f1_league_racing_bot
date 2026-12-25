"""Disabling results & standings warns before it takes attendance with it — issue #114.

Attendance depends on results & standings, so `/module disable results` disables attendance
too. The cascade used to be silent: the reply named results alone, and a league could switch
attendance off — losing every division's check-in and attendance channels, and with no way to
switch it back on until the season ended — without ever being told it had happened.

The command now warns first wherever attendance is enabled, writes nothing until the league
confirms, and names both modules in the reply that follows. Where attendance is already off
there is nothing to warn about and the command behaves exactly as it always did. Either way the
disable is carried out on the change queue (#439): the manager is told at once that it is under
way, and that reply is updated with what went once it is done.

`core_specification.md` — "Where a module's specification states that another module depends
upon it, disabling it shall disable the dependent module too, and that cascade shall be
reported."

Every test here is `async def`: they construct a `discord.ui.View`, and apt's discord.py 2.5.0
calls `asyncio.get_running_loop()` in `View.__init__` where the pinned 2.7.1 defers it.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest

from leaguebot.framework.db.database import get_connection, run_migrations
from leaguebot.core.cogs.module_cog import ModuleCog, _ConfirmDisableResultsView
from leaguebot.core.services.seasons.season_service import SeasonService
from tests.support.change_queue import (
    INTERACTION_CHANNEL_ID,
    LOG_CHANNEL_ID,
    acknowledgement,
    league_bot,
    league_queue,
    member,
    member_interaction,
    queued_log_lines,
    run_queue,
    updated_reply,
)
from tests.support.switches import answer_switch

SERVER_ID = 6611
ACTOR_ID = 4242
NOW = datetime(2026, 10, 1, 12, 0, tzinfo=timezone.utc)
#: The opening of the line the queue writes when a job stops it.
STOPPED_AT = "❌ The queue is stopped at job #"
#: The admin who ran `/module disable results`, handed to its confirmation as the member it names.
ADMIN = member(ACTOR_ID, "Admin")

CONFIRMED = "✅ Confirmed. The outcome follows."
#: The panel's text once its "Keep it" is pressed, and once it is left for its two minutes, with
#: attendance going with results or not: nothing was done from it, and no module "remains enabled".
KEPT = "↩️ Kept. Nothing was done from this confirmation."
LAPSED = (
    "⏱️ This confirmation lapsed. Nothing was done from it. "
    "Run `/module disable results` again if it is still needed."
)
#: What the log channel says beneath the cancel or the lapse.
BENEATH = (
    "  Nothing was done from this confirmation. "
    "Run `/module disable results` again if it is still needed."
)


def _acknowledges(text: str) -> bool:
    """Whether *text* is the admin's acknowledgement: the switch-off under way, to be updated when
    it is done. The job number it also names is pinned in `test_change_queue.py`."""
    return (
        text.startswith("⏳ Turning Results & Standings off")
        and "This message will be updated when it is done" in text
        and "the log channel will say so." in text
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


async def _make_db(
    tmp_path, *, attendance_enabled: bool, season_status: str = "SETUP"
) -> str:
    db_path = os.path.join(str(tmp_path), "cascade.db")
    await run_migrations(db_path)
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO server_configs "
            "(server_id, manager_role_id, interaction_channel_id, log_channel_id) "
            "VALUES (?, 900, ?, ?)",
            (SERVER_ID, INTERACTION_CHANNEL_ID, LOG_CHANNEL_ID),
        )
        await db.execute(
            "INSERT INTO results_module_config (id, module_enabled) VALUES (?, 1)",
            (1,),
        )
        await db.execute(
            "INSERT INTO attendance_config (id, module_enabled) VALUES (?, ?)",
            (1, int(attendance_enabled)),
        )
        # SETUP by default, so the cascade is the only thing at stake here. A running season
        # puts its own — far larger — warning in front of the disable, and that is tested in
        # `test_results_disable_purges_the_season.py`.
        await db.execute(
            "INSERT INTO seasons (id, season_number, start_date, status) "
            "VALUES (1, 1, '2026-01-01', ?)",
            (season_status,),
        )
        await db.execute(
            "INSERT INTO divisions (id, season_id, name, tier, mention_role_id) "
            "VALUES (1, 1, 'Division 1', 1, 555)"
        )
        await db.execute(
            "INSERT INTO attendance_division_config "
            "(division_id, rsvp_channel_id) VALUES (1, '880011')"
        )
        await db.commit()
    return db_path


async def _make_cog(db_path: str, *, attendance_enabled: bool,
                    queued: bool = False) -> ModuleCog:
    """A cog whose router and module flags are doubles; with *queued*, the league's bot
    (`league_bot`) instead: real services, router and change queue on *db_path*, "now" pinned."""
    cog = ModuleCog.__new__(ModuleCog)
    if queued:

        bot = await league_bot(db_path)
        bot.config_service.get_league_server_id = AsyncMock(return_value=SERVER_ID)
        league_queue(bot, db_path, now=NOW)
        cog.bot = bot
        return cog
    bot = MagicMock()
    bot.config_service.get_league_server_id = AsyncMock(return_value=SERVER_ID)
    bot.league_settings = bot.config_service
    bot.db_path = db_path
    answer_switch(bot.module_service, "results", True)
    answer_switch(bot.module_service, "attendance", attendance_enabled)
    # The disable now reads every module's flag through the table (#283), not attendance's
    # alone, so each other module's getter needs its own double too.
    answer_switch(bot.module_service, "weather", False)
    answer_switch(bot.module_service, "signup", False)
    answer_switch(bot.module_service, "images", False)
    bot.output_router.post_log = AsyncMock(return_value=None)
    # The confirmation notes itself open and ended on the queue, as the bot's bookkeeping.
    bot.change_queue.ask = AsyncMock(return_value=1)
    # A real one: the disable asks it whether a season is running, and then to close any round
    # only the results module could have moved (issue #167).
    bot.season_service = SeasonService(db_path)
    bot.get_guild = MagicMock(return_value=None)
    cog.bot = bot
    return cog


def _make_interaction() -> MagicMock:
    """An interaction whose response knows whether it has been used, as Discord's does, so that
    a refusal answers by `response` until the interaction is answered or deferred (#482)."""
    state = {"done": False}

    async def _answer(*_args, **_kwargs):
        state["done"] = True

    interaction = MagicMock()
    interaction.guild_id = SERVER_ID
    interaction.user.id = ACTOR_ID
    interaction.user.display_name = "Admin"
    interaction.user.__str__ = lambda self: "admin#0001"  # type: ignore[assignment]
    interaction.response.is_done = MagicMock(side_effect=lambda: state["done"])
    interaction.response.send_message = AsyncMock(side_effect=_answer)
    interaction.response.defer = AsyncMock(side_effect=_answer)
    # A press answered by editing the message its buttons are on, as a panel closes in place.
    interaction.response.edit_message = AsyncMock(side_effect=_answer)
    interaction.edit_original_response = AsyncMock()
    interaction.followup.send = AsyncMock()
    return interaction


def _view(cog: ModuleCog, *, cascade_attendance: bool = True) -> _ConfirmDisableResultsView:
    """The confirmation `/module disable results` shows the admin who ran it, handed the member,
    the change queue and the router as the command hands them."""
    return _ConfirmDisableResultsView(
        member=ADMIN,
        change_queue=cog.bot.change_queue,
        output_router=cog.bot.output_router,
        cascade_attendance=cascade_attendance,
    )


def _closings(*edits: AsyncMock) -> list[str]:
    """The texts the panel was closed with, its buttons taken away, through any of *edits*: the
    press's own response, or the edit the panel was bound to."""
    return [
        call.kwargs.get("content")
        for edit in edits
        for call in edit.await_args_list
        if "view" in call.kwargs and call.kwargs["view"] is None
    ]


async def _settle() -> None:
    """Let the work the panel started in the background run to its end."""
    import asyncio

    from leaguebot.framework.utils import background

    for _ in range(5):
        await asyncio.sleep(0)
        if background._running:
            await asyncio.gather(*list(background._running), return_exceptions=True)


def _log_lines(cog: ModuleCog) -> list[str]:
    """Every line written to the log channel."""
    return [call.args[0] for call in cog.bot.output_router.post_log.await_args_list]


async def _queued_lines(cog: ModuleCog) -> list[str]:
    """Every line a queued cog wrote: those the log channel took, then those waiting on a retry."""
    return list(cog.bot.log_channel.sent) + await queued_log_lines(cog.bot.db_path)


async def _module_flags(db_path: str) -> tuple[int, int, int]:
    """Return ``(results_enabled, attendance_enabled, division_config_rows)``."""
    async with get_connection(db_path) as db:
        cur = await db.execute(
            "SELECT module_enabled FROM results_module_config"
        )
        results = (await cur.fetchone())[0]
        cur = await db.execute(
            "SELECT module_enabled FROM attendance_config"
        )
        attendance = (await cur.fetchone())[0]
        cur = await db.execute(
            "SELECT COUNT(*) FROM attendance_division_config"
        )
        div_rows = (await cur.fetchone())[0]
    return results, attendance, div_rows


# ---------------------------------------------------------------------------
# The warning
# ---------------------------------------------------------------------------


async def test_the_cascade_is_named_before_anything_is_written(tmp_path):
    db_path = await _make_db(tmp_path, attendance_enabled=True)
    cog = await _make_cog(db_path, attendance_enabled=True)
    interaction = _make_interaction()

    await cog._disable_results(interaction)

    interaction.response.send_message.assert_awaited()
    warning = interaction.response.send_message.await_args.args[0]
    assert "Attendance" in warning
    assert "check-in" in warning

    assert await _module_flags(db_path) == (1, 1, 1), "the warning wrote something"


@pytest.mark.xfail(
    strict=True, reason="#979: the closing words still claim how things stand"
)
async def test_the_warning_carries_a_confirmation(tmp_path):
    """The warning carries the confirmation, bound to the command's own reply: the bot's shared
    confirm-or-keep panel (`AskOnConfirmView`), offering "🔌 Disable both" beside "Keep it". Left
    for its two minutes, that reply itself says it lapsed, that nothing was done from it and
    what to run again, with no buttons left."""
    from leaguebot.framework.services.posting.one_shot_view import AskOnConfirmView

    db_path = await _make_db(tmp_path, attendance_enabled=True)
    cog = await _make_cog(db_path, attendance_enabled=True)
    interaction = _make_interaction()

    await cog._disable_results(interaction)

    view = interaction.response.send_message.await_args.kwargs["view"]
    assert isinstance(view, _ConfirmDisableResultsView)
    assert isinstance(view, AskOnConfirmView)
    assert view.confirm.label == "🔌 Disable both"
    assert view.cancel.label == "Keep it"
    await view.on_timeout()
    await _settle()
    assert _closings(interaction.edit_original_response) == [LAPSED]


# ---------------------------------------------------------------------------
# Cancelling and confirming
# ---------------------------------------------------------------------------


@pytest.mark.xfail(
    strict=True, reason="#979: the closing words still claim how things stand"
)
async def test_cancelling_leaves_both_modules_enabled(tmp_path):
    """"Keep it" changes nothing, and is recorded as a cancel with what to do next beneath
    it (#482). The panel itself reads "↩️ Kept. Nothing was done from this confirmation.", with no
    buttons left, and no separate reply is sent (#750). Neither says a module remains enabled,
    since another command may have switched one off meanwhile (#979)."""
    db_path = await _make_db(tmp_path, attendance_enabled=True)
    cog = await _make_cog(db_path, attendance_enabled=True)
    view = _view(cog)
    interaction = _make_interaction()
    interaction.client = cog.bot

    await view.cancel.callback(interaction)
    await _settle()

    assert await _module_flags(db_path) == (1, 1, 1)
    assert _closings(interaction.response.edit_message) == [KEPT]
    interaction.response.send_message.assert_not_awaited()
    assert view.is_finished()
    lines = _log_lines(cog)
    assert len(lines) == 1
    first, *beneath = lines[0].splitlines()
    assert first == f"↩️ `/module disable` cancelled by `Admin` (<@{ACTOR_ID}>)"
    assert beneath == [BENEATH]


@pytest.mark.xfail(
    strict=True, reason="#979: the closing words still claim how things stand"
)
async def test_cancelling_a_results_only_disable_is_recorded(tmp_path):
    """With attendance off, "Keep it" is recorded as a cancel with what to do next beneath it
    (#482). The panel reads "↩️ Kept. Nothing was done from this confirmation." in place (#750).
    Neither says results remains enabled (#979)."""
    db_path = await _make_db(tmp_path, attendance_enabled=False)
    cog = await _make_cog(db_path, attendance_enabled=False)
    view = _view(cog, cascade_attendance=False)
    interaction = _make_interaction()
    interaction.client = cog.bot

    await view.cancel.callback(interaction)
    await _settle()

    assert (await _module_flags(db_path))[0] == 1
    assert _closings(interaction.response.edit_message) == [KEPT]
    lines = _log_lines(cog)
    assert len(lines) == 1
    first, *beneath = lines[0].splitlines()
    assert first == f"↩️ `/module disable` cancelled by `Admin` (<@{ACTOR_ID}>)"
    assert beneath == [BENEATH]


@pytest.mark.xfail(
    strict=True, reason="#979: the closing words still claim how things stand"
)
async def test_a_confirmation_left_unanswered_is_recorded_as_lapsed(tmp_path):
    """Left unanswered until it times out, the confirmation changes nothing and is recorded as
    lapsed, naming the admin who started it and saying beneath that nothing was done from it
    and what to run again (#482). The panel itself says the same, with no buttons left (#750). Neither
    says a module remains enabled (#979)."""
    db_path = await _make_db(tmp_path, attendance_enabled=True)
    cog = await _make_cog(db_path, attendance_enabled=True)
    view = _view(cog)
    edit = AsyncMock()
    view.bind(edit)

    await view.on_timeout()
    await _settle()

    assert await _module_flags(db_path) == (1, 1, 1)
    assert _closings(edit) == [LAPSED]
    lines = _log_lines(cog)
    assert len(lines) == 1
    first, *beneath = lines[0].splitlines()
    assert first == (
        f"⌛ `/module disable` lapsed unconfirmed (started by `Admin` (<@{ACTOR_ID}>))"
    )
    assert beneath == [BENEATH]


async def test_confirming_disables_both_and_names_both(tmp_path):
    """Both modules go off, attendance keeping its per-division channels for when it is switched
    back on (#449), and the reply names both. The panel itself says it was confirmed and that the
    outcome follows, with no buttons left (#750)."""
    db_path = await _make_db(tmp_path, attendance_enabled=True)
    cog = await _make_cog(db_path, attendance_enabled=True, queued=True)
    view = _view(cog)
    interaction = member_interaction(cog.bot, user=ADMIN)

    await view.confirm.callback(interaction)
    await run_queue(cog.bot)
    await _settle()

    assert _closings(interaction.response.edit_message) == [CONFIRMED]
    assert view.is_finished()

    results, attendance, div_rows = await _module_flags(db_path)
    assert results == 0
    assert attendance == 0
    assert div_rows == 1, "the cascade took attendance's per-division channels"

    reply = updated_reply(interaction)
    assert "Results & Standings module disabled" in reply
    assert "Attendance module disabled" in reply


async def test_only_the_actor_may_confirm(tmp_path):
    """Another member's press changes nothing, is refused, and the refusal is recorded (#482),
    naming the command as the shared panel names it."""
    db_path = await _make_db(tmp_path, attendance_enabled=True)
    cog = await _make_cog(db_path, attendance_enabled=True)
    view = _view(cog)
    interaction = _make_interaction()
    interaction.client = cog.bot
    interaction.user.id = ACTOR_ID + 1
    interaction.user.display_name = "Other"

    await view.confirm.callback(interaction)

    assert await _module_flags(db_path) == (1, 1, 1)
    interaction.response.send_message.assert_awaited_once_with(
        "⛔ Not your action.", ephemeral=True
    )
    assert _log_lines(cog) == [
        f"⛔ `/module disable` refused for `Other` (<@{ACTOR_ID + 1}>) — Not your action."
    ]


async def test_a_disable_whose_season_cannot_be_wound_down_says_so_in_its_line(
    tmp_path, monkeypatch,
):
    """The disable goes through, and a season that could not be wound down afterwards stops the
    queue at the wind-down's own job: the wind-down is a change of its own, asked for in the
    switch-off's save, so the stop names it and the switch-off's line carries no "not done"
    (#439)."""
    from leaguebot.core.services.modules import hub_service

    monkeypatch.setattr(hub_service, "refresh_panel", AsyncMock(return_value=None))
    db_path = await _make_db(tmp_path, attendance_enabled=False, season_status="ACTIVE")
    async with get_connection(db_path) as db:
        # Placements still open, so the season has the wind-down's work left to do.
        await db.execute("UPDATE seasons SET stage = 'ONGOING_PLACEMENTS' WHERE id = 1")
        await db.execute("UPDATE divisions SET status = 'ACTIVE' WHERE id = 1")
        await db.execute(
            "INSERT INTO rounds (division_id, round_number, track_name, scheduled_at, format, "
            "status) VALUES (1, 1, 'Bahrain', '2026-01-01T12:00:00+00:00', 'NORMAL', "
            "'AWAITING_RESULTS')"
        )
        # The database refuses to move the season on to Pending completion.
        await db.execute(
            "CREATE TRIGGER refuse_wind_down BEFORE UPDATE OF stage ON seasons "
            "WHEN NEW.stage = 'PENDING_COMPLETION' BEGIN SELECT RAISE(ABORT, 'disk I/O error'); END"
        )
        await db.commit()
    cog = await _make_cog(db_path, attendance_enabled=False, queued=True)
    view = _view(cog, cascade_attendance=False)
    interaction = member_interaction(cog.bot, user=ADMIN)

    await view.confirm.callback(interaction)
    await run_queue(cog.bot)

    assert (await _module_flags(db_path))[0] == 0
    lines = await _queued_lines(cog)
    switch_off = [line for line in lines if "| /module disable results |" in line]
    assert len(switch_off) == 1
    first, *beneath = switch_off[0].splitlines()
    assert first.startswith(f"`Admin` (`<@{ACTOR_ID}>`) | /module disable results")
    assert not any(text.startswith("  not done:") for text in beneath)
    [stop] = [line for line in lines if line.startswith(STOPPED_AT)]
    assert "turning the pending placements down and moving the season on" in stop
    assert "`/module disable results`" in stop
    assert f"`Admin` (`<@{ACTOR_ID}>`)" in stop
    assert "failed (the bot could not read or write its database)." in stop


# ---------------------------------------------------------------------------
# Nothing to warn about
# ---------------------------------------------------------------------------


async def test_no_warning_where_neither_attendance_nor_a_season_is_at_stake(tmp_path):
    """With attendance off and no season running, the disable costs the league nothing.

    It is then the cheap command it always was: no confirmation, nothing deleted, and the
    module comes straight back when the league next wants it. The manager is told at once that
    it is under way, and that reply is updated once it is done.
    """
    db_path = await _make_db(tmp_path, attendance_enabled=False)
    cog = await _make_cog(db_path, attendance_enabled=False, queued=True)
    interaction = member_interaction(cog.bot, user=member(ACTOR_ID))

    await cog._disable_results(interaction)

    interaction.response.defer.assert_not_awaited()
    assert _acknowledges(acknowledgement(interaction))
    assert "view" not in interaction.response.send_message.await_args.kwargs

    await run_queue(cog.bot)

    results, attendance, _ = await _module_flags(db_path)
    assert results == 0
    assert attendance == 0
    assert updated_reply(interaction) == "✅ Results & Standings module disabled."


async def test_the_dependency_table_decides_the_cascade_and_its_warning(tmp_path, monkeypatch):
    """The cascade and its warning read the table in `core/models/` rather than a rule of their
    own: with the table emptied, attendance on and no season running, results goes off at once,
    with no warning, and attendance stays on with its channels."""
    from leaguebot.core.models import module_dependencies

    monkeypatch.setattr(module_dependencies, "NEEDS", {})
    db_path = await _make_db(tmp_path, attendance_enabled=True)
    cog = await _make_cog(db_path, attendance_enabled=True, queued=True)
    interaction = member_interaction(cog.bot, user=member(ACTOR_ID))

    await cog._disable_results(interaction)

    assert _acknowledges(acknowledgement(interaction))
    assert "view" not in interaction.response.send_message.await_args.kwargs

    await run_queue(cog.bot)

    assert await _module_flags(db_path) == (0, 1, 1)
    assert updated_reply(interaction) == "✅ Results & Standings module disabled."


async def test_the_results_disable_hands_every_switched_on_module_to_the_table(
    tmp_path, monkeypatch
):
    """The cascade reads every switched-on module through the table, not attendance's flag
    alone, so a second entry in the table needs no change to the command: with weather and
    attendance on and signup off, `/module disable results` hands the table weather and
    attendance among the modules switched on, and never signup."""
    from leaguebot.core.cogs import module_cog
    from leaguebot.core.models import module_dependencies

    handed: list[frozenset[str]] = []
    real = module_dependencies.taken_down_with

    def spy(module, enabled):
        handed.append(frozenset(enabled))
        return real(module, enabled)

    monkeypatch.setattr(module_dependencies, "taken_down_with", spy)
    monkeypatch.setattr(module_cog, "taken_down_with", spy, raising=False)
    db_path = await _make_db(tmp_path, attendance_enabled=True)
    async with get_connection(db_path) as db:
        await db.execute("UPDATE server_configs SET weather_module_enabled = 1")
        await db.commit()
    cog = await _make_cog(db_path, attendance_enabled=True, queued=True)

    await cog._disable_results(member_interaction(cog.bot, user=member(ACTOR_ID)))

    [enabled] = handed
    assert {"weather", "attendance"} <= enabled
    assert "signup" not in enabled


async def test_a_results_disable_asked_again_replaces_the_older_panel(tmp_path):
    """Attendance is on beside results. The admin asks for the results module to be disabled,
    then Sam does, neither answering: the admin's panel closes in place saying a newer confirmation
    has replaced it, and Sam's stays live, both modules still on (#922)."""
    from tests.support.change_queue import another_manager, assert_only_the_newer_stands

    db_path = await _make_db(tmp_path, attendance_enabled=True)
    cog = await _make_cog(db_path, attendance_enabled=True)
    ran = [_make_interaction(), _make_interaction()]
    ran[1].user = another_manager()
    for interaction in ran:
        await cog._disable_results(interaction)
    await _settle()

    older, newer = (i.response.send_message.await_args.kwargs["view"] for i in ran)
    assert_only_the_newer_stands(older, newer, ran[0].edit_original_response)
    assert await _module_flags(db_path) == (1, 1, 1)
