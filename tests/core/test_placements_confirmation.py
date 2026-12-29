"""Confirming placements, as issue #220 specifies it.

`/season placements-review` runs only while the season is in Placements. Its button — and the
confirmation behind it — is withheld while any signup is unsettled or any division lacks its
lineup or calendar channel. Confirming commits every placement made, which
`test_season_service_on_forms.py` pins on the approval's save.
"""
from __future__ import annotations

from collections.abc import Mapping
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from leaguebot.core.cogs.season_cog import SeasonCog
from leaguebot.framework.db.database import get_connection, run_migrations
from leaguebot.core.models.season import SeasonStage
from tests.support.review_workflows import (
    run_check,
    run_workflow,
    sign_up_division_channel_faults_read,
    sign_up_driver_names_read,
)
from tests.support.channel_faults import answer_attachments, server_holding, server_without
from tests.support.setup_reads import hold_setup

from tests.support.undecorate import undecorate
from tests.support.switches import answer_switch

SERVER_ID = 22070
SEASON_ID = 7
USER_ID = 42


@pytest.fixture
async def db_path(tmp_path):
    path = str(tmp_path / "confirmation.db")
    await run_migrations(path)
    async with get_connection(path) as db:
        await db.execute(
            "INSERT INTO server_configs (server_id, manager_role_id, "
            "interaction_channel_id, log_channel_id) VALUES (?, 1, 2, 3)",
            (SERVER_ID,),
        )
        await db.execute(
            "INSERT INTO seasons (id, start_date, status, season_number, stage) "
            "VALUES (?, '2026-09-17', 'SETUP', 1, 'PLACEMENTS')",
            (SEASON_ID,),
        )
        await db.execute(
            "INSERT INTO divisions (id, season_id, name, mention_role_id, tier, "
            "lineup_channel_id, calendar_channel_id, status) VALUES "
            "(1, ?, 'Pro', 1, 1, 100, 101, 'SETUP'), "
            "(2, ?, 'Am', 1, 2, NULL, 201, 'SETUP'), "
            "(3, ?, 'Gone', 1, 3, NULL, NULL, 'CANCELLED')",
            (SEASON_ID, SEASON_ID, SEASON_ID),
        )
        await db.commit()
    return path


def _cog(db_path, *, weather=False, results=False, attendance=False) -> SeasonCog:
    cog = SeasonCog.__new__(SeasonCog)
    cog.bot = MagicMock()
    cog.bot.db_path = db_path
    answer_switch(cog.bot.module_service, "weather", weather)
    answer_switch(cog.bot.module_service, "results", results)
    answer_switch(cog.bot.module_service, "attendance", attendance)
    # The image module's drawing: no picture attaches a file, so no channel needs Attach Files.
    answer_attachments(cog.bot.image_drawing)
    sign_up_driver_names_read(cog.bot)
    sign_up_division_channel_faults_read(cog.bot)
    return cog


async def _faults(cog, guild=None) -> tuple[list[str], list[str]]:
    """What stops the season's placements being confirmed: the gate both confirmations run,
    handed the league's database, *guild* to look its channels up on, and every hook
    it asks the modules through off the bot. Answers the unsettled signups and the channels at
    fault, leaving out the divisions' roles, which `test_approval_checks.py` reads."""
    unsettled, channels, *_ = await run_check(
        "placement_confirmation_faults",
        cog.bot,
        cog.bot.db_path,
        SEASON_ID,
        guild,
    )
    return unsettled, channels


async def _approve(cog, interaction) -> None:
    """Press ✅ Approve: the approval's workflow, handed *cog*'s bot's services."""
    await run_workflow("approve_season", cog.bot, interaction)


def _guild(
    *,
    gone: tuple[int, ...] = (),
    unreadable: tuple[int, ...] = (),
    unusable: Mapping[int, tuple[str, ...]] = {},
):
    """A server holding every channel but those *gone*; *unreadable* ones fail to fetch, and in
    each of those *unusable* the bot is denied the permissions it maps to."""
    return server_holding(gone=gone, unreadable=unreadable, unusable=unusable)


async def _set_module_channels(db_path) -> None:
    """Every module channel of every division, set to ids of their own."""
    async with get_connection(db_path) as db:
        await db.execute("UPDATE divisions SET lineup_channel_id = 200 WHERE id = 2")
        for division_id in (1, 2):
            await db.execute(
                "UPDATE divisions SET forecast_channel_id = ? WHERE id = ?",
                (division_id * 100 + 10, division_id),
            )
            await db.execute(
                "INSERT INTO division_results_config (division_id, results_channel_id, "
                "standings_channel_id, penalty_channel_id) VALUES (?, ?, ?, ?)",
                (division_id, division_id * 100 + 20, division_id * 100 + 21,
                 str(division_id * 100 + 22)),
            )
            await db.execute(
                "INSERT INTO attendance_division_config (division_id, rsvp_channel_id, "
                "attendance_channel_id) VALUES (?, ?, ?)",
                (division_id, str(division_id * 100 + 30), str(division_id * 100 + 31)),
            )
        await db.commit()


async def _driver(db_path, uid: str, state: str, name: str | None = None):
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO driver_profiles (discord_user_id, current_state) "
            "VALUES (?, ?)",
            (uid, state),
        )
        if name:
            await db.execute(
                "INSERT INTO signup_records (created_at, season_id, discord_user_id, "
                "server_display_name) VALUES ('2026-01-01T00:00:00+00:00', ?, ?, ?)",
                (SEASON_ID, uid, name),
            )
        await db.commit()


# ── The faults ──────────────────────────────────────────────────────────────────────


async def test_every_unsettled_signup_is_named(db_path):
    """Each unsettled signup is named by its signup's name, exactly as held (an emoji-only name and
    "⚡ Speedy" among them), or by its account where it holds none; a fake driver left Unassigned,
    which holds no signup, is named by its test name (#600)."""
    await _driver(db_path, "1", "UNASSIGNED", "Alice")
    await _driver(db_path, "2", "PENDING_ADMIN_APPROVAL", "Bob")
    await _driver(db_path, "3", "PENDING_DRIVER_CORRECTION")
    await _driver(db_path, "4", "ASSIGNED", "Placed")
    await _driver(db_path, "5", "NOT_SIGNED_UP", "Left")
    await _driver(db_path, "6", "UNASSIGNED", "⚡ Speedy")
    await _driver(db_path, "7", "UNASSIGNED", "🏁🏆")
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO driver_profiles (discord_user_id, current_state, is_test_driver, "
            "test_display_name) VALUES (?, 'UNASSIGNED', 1, 'Ghost')",
            (_GHOST,),
        )
        await db.commit()

    unsettled, _ = await _faults(_cog(db_path))

    joined = "\n".join(unsettled)
    assert len(unsettled) == 6
    assert "**Alice** — not yet placed" in joined
    assert "**Bob** — awaiting approval" in joined
    assert "**3** — correcting their signup" in joined
    assert "**⚡ Speedy** — not yet placed" in joined
    assert "**🏁🏆** — not yet placed" in joined
    assert "**Ghost** — not yet placed" in joined
    assert _GHOST not in joined


#: A fake driver's account: an ID no Discord account holds.
_GHOST = "9000000000000000001"


async def test_a_division_missing_its_lineup_or_calendar_channel_is_named(db_path):
    _, channels = await _faults(_cog(db_path))

    assert channels == ["**Am** has no lineup channel — `/division lineup-channel`."]


@pytest.mark.parametrize(
    "module,labels",
    [
        ("weather", ["weather channel"]),
        ("results", ["results channel", "standings channel", "verdicts channel"]),
        ("attendance", ["RSVP channel", "attendance channel"]),
    ],
)
async def test_a_module_s_channels_are_needed_only_while_it_is_enabled(db_path, module, labels):
    """Every channel the season will post to (#374) — and no channel a module that is off
    would never post to."""
    async with get_connection(db_path) as db:
        await db.execute("UPDATE divisions SET lineup_channel_id = 200 WHERE id = 2")
        await db.commit()

    _, off = await _faults(_cog(db_path))
    _, on = await _faults(_cog(db_path, **{module: True}))

    assert off == []
    assert len(on) == 2 * len(labels), "each of the two live divisions lacks each of them"
    for label in labels:
        assert f"**Pro** has no {label}" in "\n".join(on)


@pytest.mark.parametrize(
    "label,command",
    [
        pytest.param("weather channel", "/weather channel", id="weather channel"),
        pytest.param("results channel", "/results channel results", id="results channel"),
        pytest.param("standings channel", "/results channel standings", id="standings channel"),
        pytest.param("verdicts channel", "/results channel verdicts", id="verdicts channel"),
        pytest.param("RSVP channel", "/attendance channel rsvp", id="RSVP channel"),
        pytest.param("attendance channel", "/attendance channel attendance", id="attendance channel"),
    ],
)
async def test_a_missing_module_channel_is_named_with_the_command_that_now_sets_it(
    db_path, label, command
):
    """Each missing channel is named with its division and the command that sets it, and a
    module's channels are set under that module's own group (#462)."""
    async with get_connection(db_path) as db:
        await db.execute("UPDATE divisions SET lineup_channel_id = 200 WHERE id = 2")
        await db.commit()
    cog = _cog(db_path, weather=True, results=True, attendance=True)

    _, channels = await _faults(cog)

    assert f"**Pro** has no {label} — `{command}`." in channels


async def test_a_channel_deleted_or_unusable_is_named_with_its_command(db_path):
    """Nothing clears a channel's id when Discord deletes it, so mid-season every channel is
    still set — whether it is still there is the question worth asking (#374). Nor does anything
    clear it when the bot loses a permission there: with calendar pictures on, Pro's calendar
    channel lacks Attach Files, and its results channel Read Message History, which a repost
    needs. Each is named with what it lacks, beside the channels deleted (#449)."""
    await _set_module_channels(db_path)
    cog = _cog(db_path, weather=True, results=True, attendance=True)
    answer_attachments(cog.bot.image_drawing, "calendar")
    guild = _guild(
        gone=(100, 222, 231),
        unusable={101: ("attach_files",), 120: ("read_message_history",)},
    )

    _, channels = await _faults(cog, guild)

    assert channels == [
        "**Pro**'s lineup channel is no longer on the server — `/division lineup-channel`.",
        "**Pro**'s calendar channel is missing permissions the bot needs there: Attach Files — "
        "give the bot them, or `/division calendar-channel`.",
        "**Pro**'s results channel is missing permissions the bot needs there: "
        "Read Message History — give the bot them, or `/results channel results`.",
        "**Am**'s verdicts channel is no longer on the server — `/results channel verdicts`.",
        "**Am**'s attendance channel is no longer on the server — "
        "`/attendance channel attendance`.",
    ]


async def test_a_channel_that_could_not_be_fetched_is_not_called_gone(db_path):
    """Only NotFound proves a channel gone; a check that could not tell refuses nothing."""
    await _set_module_channels(db_path)
    cog = _cog(db_path, weather=True, results=True, attendance=True)

    _, channels = await _faults(cog, _guild(unreadable=(100, 120)))

    assert channels == []


async def test_a_cancelled_division_is_not_asked_for_its_channels(db_path):
    """`Gone` is cancelled and holds none: it posts nothing."""
    await _set_module_channels(db_path)
    cog = _cog(db_path, weather=True, results=True, attendance=True)

    _, channels = await _faults(cog, _guild())

    assert channels == []


async def test_a_settled_season_with_its_channels_has_no_faults(db_path):
    async with get_connection(db_path) as db:
        await db.execute("UPDATE divisions SET lineup_channel_id = 200 WHERE id = 2")
        await db.commit()
    await _driver(db_path, "4", "ASSIGNED")

    assert await _faults(_cog(db_path)) == ([], [])


# ── The review and the confirmation refuse ─────────────────────────────────────────


@pytest.mark.parametrize("stage", [SeasonStage.CONFIGURATION, SeasonStage.SIGNUPS])
async def test_the_review_is_refused_outside_placements(db_path, stage):
    cog = _cog(db_path)
    hold_setup(cog.bot.season_service, SimpleNamespace(season_id=SEASON_ID))
    cog.bot.season_service.get_stage = AsyncMock(return_value=stage)
    cog.bot.season_service.get_confirmed_season = AsyncMock(return_value=None)
    interaction = MagicMock()
    interaction.guild_id = SERVER_ID
    interaction.user.id = USER_ID
    interaction.response.send_message = AsyncMock()
    interaction.response.defer = AsyncMock()
    interaction.response.is_done = MagicMock(return_value=False)

    await undecorate(SeasonCog.season_review)(cog, interaction)

    assert "only be reviewed while the season is in placements" in (
        interaction.response.send_message.await_args.args[0]
    )
    interaction.response.defer.assert_not_awaited()


@pytest.mark.parametrize("gone, said", [
    pytest.param((), "**`Alice`** — not yet placed", id="on-the-server"),
    pytest.param(
        (1,), "**`Alice`** — not yet placed, and has left the server",
        id="having-left",
    ),
])
async def test_the_confirmation_refuses_an_unsettled_signup_and_commits_nothing(
    db_path, gone, said,
):
    """Alice is approved and not yet placed, and is on the server, or has left it. A manager presses
    ✅ Approve on the placements review: the season is not started, and the refusal, seen by the
    manager alone, and its line in the log channel name Alice in code, not yet placed, and say that
    she has left the server where she has [COR-REV-073]."""
    await _driver(db_path, "1", "UNASSIGNED", "Alice")
    cog = _cog(db_path)
    pending = SimpleNamespace(season_id=SEASON_ID, season_number=1)
    hold_setup(cog.bot.season_service, pending)
    cog.bot.season_service.get_stage = AsyncMock(return_value=SeasonStage.PLACEMENTS)
    cog.bot.season_service.get_divisions = AsyncMock(
        return_value=[SimpleNamespace(status="SETUP")]
    )
    cog.bot.season_service.transition_to_active = AsyncMock()
    interaction = MagicMock()
    interaction.guild = server_without(gone)
    interaction.guild_id = SERVER_ID
    interaction.user.id = USER_ID
    interaction.response.defer = AsyncMock()
    interaction.followup.send = AsyncMock()
    cog.bot.output_router.post_log = AsyncMock()
    interaction.client = cog.bot

    await _approve(cog, interaction)

    assert f"- {said}" in interaction.followup.send.await_args.args[0].splitlines()
    [line] = [str(call.args[0]) for call in cog.bot.output_router.post_log.await_args_list]
    assert said in line.splitlines()
    cog.bot.season_service.transition_to_active.assert_not_awaited()


async def test_the_confirmation_names_every_missing_channel_at_once_and_commits_nothing(db_path):
    """Four channels wrong is one refusal, not four attempts at starting a season. The
    results module's channels are judged here with every other division channel (#374); the
    gate that once judged them beside the points could no longer be reached."""
    async with get_connection(db_path) as db:
        await db.execute("UPDATE divisions SET lineup_channel_id = 200 WHERE id = 2")
        await db.execute(
            "INSERT INTO division_results_config (division_id, results_channel_id, "
            "standings_channel_id, penalty_channel_id) VALUES (1, NULL, 701, '702'), "
            "(2, 800, NULL, NULL)"
        )
        await db.commit()
    cog = _cog(db_path, results=True)
    hold_setup(cog.bot.season_service, SimpleNamespace(season_id=SEASON_ID, season_number=1))
    cog.bot.season_service.get_stage = AsyncMock(return_value=SeasonStage.PLACEMENTS)
    cog.bot.season_service.get_divisions = AsyncMock(
        return_value=[SimpleNamespace(status="SETUP")]
    )
    cog.bot.season_service.transition_to_active = AsyncMock()
    interaction = MagicMock()
    interaction.guild = _guild()
    interaction.user.id = USER_ID
    interaction.response.defer = AsyncMock()
    interaction.followup.send = AsyncMock()

    await _approve(cog, interaction)

    (call,) = interaction.followup.send.await_args_list
    refusal = call.args[0]
    assert "**Pro** has no results channel — `/results channel results`." in refusal
    assert "**Am** has no standings channel" in refusal
    assert "**Am** has no verdicts channel — `/results channel verdicts`." in refusal
    cog.bot.season_service.transition_to_active.assert_not_awaited()


@pytest.mark.xfail(strict=True, reason="#1111: ✅ Approve judges no division's role")
@pytest.mark.parametrize("others", [
    pytest.param(False, id="nothing-else-wrong"),
    pytest.param(True, id="between-an-unsettled-signup-and-a-missing-channel"),
])
async def test_the_confirmation_refuses_a_deleted_division_role_and_commits_nothing(
    db_path, others,
):
    """The role of Pro and Am has been deleted from the server, and so has that of Gone, which is
    cancelled. A manager presses ✅ Approve on the placements review: the season is not started, and
    the refusal and its line in the log channel name Pro's role and Am's, with the command that
    sets another, and say nothing of Gone's [COR-CNF-054]. Where Alice is also not yet placed and Am
    has no lineup channel, the one refusal names all four faults: Alice, the roles, the channel."""
    faults = [
        "**Pro**'s role is no longer on the server — `/division amend`.",
        "**Am**'s role is no longer on the server — `/division amend`.",
    ]
    if others:
        await _driver(db_path, "1", "UNASSIGNED", "Alice")
        faults = [
            "**`Alice`** — not yet placed", *faults,
            "**Am** has no lineup channel — `/division lineup-channel`.",
        ]
    else:
        async with get_connection(db_path) as db:
            await db.execute("UPDATE divisions SET lineup_channel_id = 200 WHERE id = 2")
            await db.commit()
    cog = _cog(db_path)
    hold_setup(cog.bot.season_service, SimpleNamespace(season_id=SEASON_ID, season_number=1))
    cog.bot.season_service.get_stage = AsyncMock(return_value=SeasonStage.PLACEMENTS)
    cog.bot.season_service.get_divisions = AsyncMock(
        return_value=[SimpleNamespace(id=1, name="Pro", status="SETUP")]
    )
    cog.bot.season_service.validate_division_tiers = AsyncMock()
    cog.bot.season_service.get_division_rounds = AsyncMock(return_value=[])
    cog.bot.season_service.transition_to_active = AsyncMock()
    cog.bot.output_router.post_log = AsyncMock()
    interaction = MagicMock()
    interaction.guild = server_holding(roles_gone=(1,))
    interaction.guild_id = SERVER_ID
    interaction.user.id = USER_ID
    interaction.response.defer = AsyncMock()
    interaction.followup.send = AsyncMock()
    interaction.client = cog.bot

    await _approve(cog, interaction)

    (call,) = interaction.followup.send.await_args_list
    assert call.args[0].splitlines() == [
        "⛔ Season cannot be approved:", *(f"- {fault}" for fault in faults)
    ]
    [line] = [str(call.args[0]) for call in cog.bot.output_router.post_log.await_args_list]
    assert line.splitlines()[1:] == faults
    cog.bot.season_service.transition_to_active.assert_not_awaited()


@pytest.mark.parametrize("divisions", [[], [SimpleNamespace(status="CANCELLED")]])
async def test_the_confirmation_refuses_a_season_with_no_division(db_path, divisions):
    """A season with nothing to race would never reach Pending completion (issue #220)."""
    cog = _cog(db_path)
    hold_setup(cog.bot.season_service, SimpleNamespace(season_id=SEASON_ID))
    cog.bot.season_service.get_stage = AsyncMock(return_value=SeasonStage.PLACEMENTS)
    cog.bot.season_service.get_divisions = AsyncMock(return_value=divisions)
    cog.bot.season_service.transition_to_active = AsyncMock()
    interaction = MagicMock()
    interaction.guild_id = SERVER_ID
    interaction.user.id = USER_ID
    interaction.response.defer = AsyncMock()
    interaction.followup.send = AsyncMock()

    await _approve(cog, interaction)

    reply = interaction.followup.send.await_args.args[0]
    assert "no divisions" in reply and "Nothing has been approved" in reply
    cog.bot.season_service.transition_to_active.assert_not_awaited()


async def test_the_confirmation_refuses_a_season_no_longer_in_placements(db_path):
    cog = _cog(db_path)
    hold_setup(cog.bot.season_service, SimpleNamespace(season_id=SEASON_ID))
    cog.bot.season_service.get_stage = AsyncMock(return_value=SeasonStage.ONGOING)
    cog.bot.change_queue.ask = AsyncMock(return_value=None)
    interaction = MagicMock()
    interaction.guild_id = SERVER_ID
    interaction.user.id = USER_ID
    interaction.response.defer = AsyncMock()
    interaction.followup.send = AsyncMock()

    await _approve(cog, interaction)

    assert "no longer in placements" in interaction.followup.send.await_args.args[0]
    cog.bot.change_queue.ask.assert_not_awaited()
