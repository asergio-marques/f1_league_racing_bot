"""`approve_season` runs its gates without reaching for something that is not there.

This file exists because of a shipped fault. `_image_template_problems` was deleted with
the approval's render pass, and its *call* was left behind — so pressing Approve raised
`AttributeError` and no season could be approved at all. The same class of fault, an
orphaned reference to something removed above it, had already shipped once in
`signup_cog` as a `NameError`.

Neither a compile check nor a lint pass catches it: `self._image_template_problems(...)`
is valid Python and a perfectly ordinary attribute lookup, resolved only at run time. The
one thing that catches it is running the function.

So these drive the approval's workflow, `season_review_workflows.approve_season`, rather than
reading it. They are not about whether each gate
decides correctly — the gates have their own tests — but about whether the sequence
*executes*: every attribute it touches exists, and every refusal reaches the manager
instead of an exception log.

The bot is stubbed member by member rather than as one `AsyncMock` (issue #240). The
blanket form suited the paragraph above until you look at what it does: every unstubbed
`await` answers with a further mock, and a mock is truthy, so a gate passes on the
strength of the stub and the walk carries on having tested nothing. Two gates in this
file turned out to be reached that way — attendance's channel check and the results
module's, neither of which had ever read a division — and `_cog_with_results` turned out
to name a module it had never actually switched on. Naming each member costs a line and
makes the failure loud: an `await` nobody pinned raises `TypeError` rather than passing.

Three tests were added with that fix, covering what only became reachable once those gates
ran for real: that Gate 2c's refusal stops the walk before the window gates below it, and
that the R&S gate names a missing channel and a phantom points configuration in one
refusal rather than one per attempt. Whether each gate *decides* correctly is still
`test_do_approve_posting.py`'s; the *order* they decide in is this file's, and could not be
tested while a truthy mock was passing them.

Since #374 every channel a division posts to is judged at Gate S, by the helper the review
withholds its button on, and the weather, results and attendance channel gates are gone.
The order test stands against Gate S; the channel-and-phantom pair is named together by the
review, in `test_season_review_report.py`.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from leaguebot.framework.db.database import get_connection, run_migrations
from tests.support.review_workflows import (
    run_workflow,
    sign_up_confirmation_refused,
    sign_up_signup_refusals,
)

from tests.support.season_points import snapshot_points
from tests.support.setup_reads import hold_setup
from tests.support.switches import answer_switch

SERVER_ID = 3300
SEASON_ID = 11
USER_ID = 77

#: The gates a test may stand in, each a function of `approval_checks` the workflow calls.
_GATES = (
    "team_name_problems", "lineup_problems", "image_configuration_faults",
    "placement_confirmation_faults", "season_has_divisions",
)




@pytest.fixture
async def db_path(tmp_path):
    """A migrated database holding the server and season the gates read.

    Real rows rather than a stubbed connection: several gates query in earnest, and a
    season that does not exist fails on a foreign key long before the sequence has been
    walked — which would leave this file testing the fixture rather than the function.
    """
    path = str(tmp_path / "approve.db")
    await run_migrations(path)
    async with get_connection(path) as db:
        await db.execute(
            "INSERT INTO server_configs (server_id, manager_role_id, "
            "interaction_channel_id, log_channel_id) VALUES (?, 1, 2, 3)",
            (SERVER_ID,),
        )
        await db.execute(
            "INSERT INTO seasons (id, start_date, status, season_number) "
            "VALUES (?, '2026-03-01', 'SETUP', 1)",
            (SEASON_ID,),
        )
        await db.commit()
    return path


def _interaction():
    interaction = MagicMock()
    interaction.guild_id = SERVER_ID
    interaction.guild = None  # no guild: Gate S, the one gate reading the server, is stubbed
    interaction.user.id = USER_ID
    interaction.user.display_name = "Manager"
    interaction.response.defer = AsyncMock()
    interaction.response.is_done = MagicMock(return_value=True)
    interaction.response.send_message = AsyncMock()
    interaction.followup.send = AsyncMock()
    interaction.channel.send = AsyncMock()
    return interaction


def _pending():
    return SimpleNamespace(
        server_id=SERVER_ID,
        season_id=SEASON_ID,
        season_number=1,
        divisions=[],
    )


def _cog(db_path, **overrides):
    """A bot whose services all answer, and gates standing in for `approval_checks`'s, so the
    gates run to the end and the approval is asked of the change queue (#439), whose ``ask`` is
    a double: what the approval then does is `test_season_approval_change.py`'s. The check for
    an approval of the season already in hand reads the real, empty, queue of this file's
    database. The queue's clock is the host's."""
    cog = SimpleNamespace()
    # A ``MagicMock`` bot with every awaited member named below, not a blanket
    # ``AsyncMock`` (issue #240). The blanket form looks like it makes the walk more
    # thorough and does the opposite: an unstubbed ``await bot.svc.method()`` answers with
    # a further mock, which is **truthy**, so a gate passes on the strength of the stub
    # rather than the season — and a gate reached that way is a gate this file did not
    # execute either. Under ``MagicMock`` the same slip raises ``TypeError`` on the await,
    # which is the walk failing loudly, which is what this file is for.
    cog.bot = MagicMock()
    cog.bot.db_path = db_path
    cog.bot.change_queue.ask = AsyncMock(return_value=None)
    cog.bot.change_queue.now = MagicMock(side_effect=lambda: datetime.now(timezone.utc))
    # The windows are read as the builder has them read, through the hook it signs attendance
    # and weather up to, off the cog's own doubles: a test switching a module on or off moves
    # its window too.
    from leaguebot.__main__ import _sign_up_to_round_windows

    _sign_up_to_round_windows(cog.bot)
    cog.bot.output_router.post_log = AsyncMock()

    season_svc = cog.bot.season_service
    season_svc.validate_division_tiers = AsyncMock()
    season_svc.get_divisions = AsyncMock(return_value=[])
    # The season being set up, read from the database (#283).
    hold_setup(season_svc, _pending(), divisions=False)

    # Every module off unless a test says otherwise. Said in as many words rather than left
    # to a mock's truthiness, so a gate that runs here runs because a test chose it.
    module_svc = cog.bot.module_service
    answer_switch(module_svc, "weather", False)
    answer_switch(module_svc, "attendance", False)
    answer_switch(module_svc, "results", False)
    answer_switch(module_svc, "signup", False)
    answer_switch(module_svc, "images", False)

    # The image module's drawing, answering "nothing wrong" to each question of the image
    # configuration. Said in as many words, since a mock's answer read as a fault would refuse
    # the season on the harness, and one read as a pass would hide a check that never ran.
    drawing = cog.bot.image_drawing
    drawing.rasteriser_fault = MagicMock(return_value=None)
    drawing.template_faults = AsyncMock(return_value=[])
    drawing.colour_shortfall_problems = AsyncMock(return_value=[])
    drawing.portrait_fault = AsyncMock(return_value=None)

    # The gates that read the season rather than Discord. Each answers "nothing wrong",
    # so the sequence runs its whole length — which is what makes a missing attribute
    # anywhere along it fail this test rather than hide behind an early return.
    cog.team_name_problems = AsyncMock(return_value=[])
    cog.lineup_problems = AsyncMock(return_value=[])
    # The season is in Placements with every signup settled and every channel set; the
    # gates of issue #220 have tests of their own in test_placements_confirmation.py.
    from leaguebot.core.models.season import SeasonStage

    season_svc.get_stage = AsyncMock(return_value=SeasonStage.PLACEMENTS)
    cog.placement_confirmation_faults = AsyncMock(return_value=([], []))
    # A season with no division is refused on its own terms, pinned in test_placements_confirmation.py.
    cog.season_has_divisions = AsyncMock(return_value=True)

    for name, value in overrides.items():
        setattr(cog, name, value)
    # Results' refusals, through the hook as the builder signs them up (#283).
    sign_up_confirmation_refused(cog.bot)
    return cog


def _assert_asked(cog) -> None:
    """The approval went through every gate and was asked of the change queue, once."""
    from leaguebot.core.services.seasons.season_approval_change import KIND

    ask = cog.bot.change_queue.ask
    ask.assert_awaited_once()
    call = ask.await_args
    assert (call.args[0] if call.args else call.kwargs["kind"]) == KIND


async def _run(cog, interaction, **given):
    """Press ✅ Approve: the approval's workflow, handed *cog*'s bot's services, with every gate
    *cog* stands in for patched on `approval_checks`."""
    from leaguebot.core.services.seasons import approval_checks

    with ExitStack() as stack:
        for gate in _GATES:
            if hasattr(cog, gate):
                stack.enter_context(patch.object(approval_checks, gate, getattr(cog, gate)))
        await run_workflow("approve_season", cog.bot, interaction, **given)


def _replies(interaction) -> str:
    return "\n".join(
        str(call.args[0]) for call in interaction.followup.send.await_args_list if call.args
    )


@pytest.mark.xfail(strict=True, reason="#873: Approve with no season being set up still says there is no pending season setup")
async def test_no_season_in_placements_refuses_without_reaching_a_gate(db_path):
    cog = _cog(db_path)
    hold_setup(cog.bot.season_service, None, divisions=False)
    interaction = _interaction()

    await _run(cog, interaction)

    assert "⛔ The season is no longer in placements. **Nothing has been approved.**" in _replies(
        interaction
    )
    cog.bot.change_queue.ask.assert_not_awaited()


async def test_a_bad_tier_sequence_refuses_ephemerally(db_path):
    from leaguebot.framework.models.refusal import Refused

    cog = _cog(db_path)
    cog.bot.season_service.validate_division_tiers = AsyncMock(
        side_effect=Refused("Tiers must be sequential from 1.")
    )
    interaction = _interaction()

    await _run(cog, interaction)

    assert "Tiers must be sequential" in _replies(interaction)
    cog.bot.change_queue.ask.assert_not_awaited()
    assert all(
        call.kwargs.get("ephemeral") is True
        for call in interaction.followup.send.await_args_list
    )


async def test_the_withdrawn_template_gate_is_not_called_again(db_path):
    """Gate 4 went with the approval's render pass, and its method with it. The templates
    are judged again since #396, but through `approval_checks.image_configuration_faults` — the
    helper the review withholds its button on — and not through a second evaluation of the
    approval's own, which is what let the two disagree."""
    from leaguebot.core.services.seasons import approval_checks, season_review_workflows

    for module in (approval_checks, season_review_workflows):
        for name in ("image_template_problems", "_image_template_problems"):
            assert not hasattr(module, name), (
                "the withdrawn template gate is back; the templates are judged through "
                "`approval_checks.image_configuration_faults`"
            )


# ── Gate 4b: the image module's configuration (#396) ────────────────────────
#
# The review draws the lineup and the calendar and nothing else, so its render was never evidence
# that a results or weather template would draw, nor that the rasteriser was there at all with both
# of those off. Each such season was named as blocked by the review and then approved here. These
# drive the gate with the real `approval_checks.image_configuration_faults`, over a stand-in for the
# image module's drawing that answers each question as the test says; what the image module answers
# is tested against its own drawing, in `tests/image/test_image_drawing_review.py`.

_RASTERISER = "Inkscape is not installed on this host."


def _images_on(cog, *, rasteriser=None, templates=(), colours=()):
    """The image module switched on, its drawing answering the drawing program's fault, the
    broken templates a switched-on output draws and the per-tier colour problems as given."""
    answer_switch(cog.bot.module_service, "images", True)
    cog.bot.image_drawing.rasteriser_fault = MagicMock(return_value=rasteriser)
    cog.bot.image_drawing.template_faults = AsyncMock(return_value=list(templates))
    cog.bot.image_drawing.colour_shortfall_problems = AsyncMock(return_value=list(colours))
    return cog


async def test_a_sound_image_configuration_still_approves(db_path):
    cog = _images_on(_cog(db_path))

    await _run(cog, _interaction())

    _assert_asked(cog)
    cog.bot.image_drawing.template_faults.assert_awaited_once_with()


async def test_a_missing_rasteriser_refuses_and_commits_nothing(db_path):
    cog = _images_on(_cog(db_path), rasteriser=_RASTERISER)
    interaction = _interaction()

    await _run(cog, interaction)

    assert "image module is not correctly configured" in _replies(interaction)
    assert _RASTERISER in _replies(interaction)
    cog.bot.image_drawing.rasteriser_fault.assert_called_with()
    cog.bot.change_queue.ask.assert_not_awaited()


async def test_a_broken_template_of_a_switched_on_output_refuses_and_commits_nothing(db_path):
    """Which templates a switched-on output draws, and so which break the season, is the image
    module's to say (`test_image_drawing_review.py`); the approval refuses on each it names."""
    fault = "Template **Results — race**: the template file cannot be found."
    cog = _images_on(_cog(db_path), templates=[fault])
    interaction = _interaction()

    await _run(cog, interaction)

    assert fault in _replies(interaction)
    cog.bot.change_queue.ask.assert_not_awaited()


async def test_a_tier_colour_shortfall_refuses_and_commits_nothing(db_path):
    cog = _images_on(
        _cog(db_path), colours=["`calendar_template` — `accent` is not set for **Pro**"]
    )
    interaction = _interaction()

    await _run(cog, interaction)

    assert "Tier colour: `calendar_template` — `accent` is not set for **Pro**" in _replies(
        interaction
    )
    cog.bot.change_queue.ask.assert_not_awaited()


async def test_the_image_checks_are_not_read_with_the_module_off(db_path):
    """A league not drawing has no template, rasteriser or colour to be wrong about."""
    cog = _cog(
        db_path,
        image_configuration_faults=AsyncMock(return_value=["Inkscape is not installed."]),
    )

    await _run(cog, _interaction())

    cog.image_configuration_faults.assert_not_awaited()
    _assert_asked(cog)


# ── Gate 2d: rounds already run, or inside a window (#121, #122, #181) ───────
#
# Seeded relative to the wall clock rather than at fixed dates. The gate judges against
# `datetime.now`, and "three days from now" means the same thing whenever the suite runs —
# where a pinned calendar date would silently stop testing what it claims.


def _division(name: str = "Premier", div_id: int = 1):
    return SimpleNamespace(id=div_id, name=name, tier=1)


def _round_in(days_out: float, *, number: int = 1, div_id: int = 1):
    from leaguebot.core.models.round import Round, RoundFormat

    return Round(
        id=number,
        division_id=div_id,
        round_number=number,
        format=RoundFormat.NORMAL,
        track_name="Silverstone",
        scheduled_at=datetime.now(timezone.utc) + timedelta(days=days_out),
    )


def _attendance_config():
    """A real config object: the gate does arithmetic on these three numbers."""
    from leaguebot.attendance.models.attendance import AttendanceConfig

    return AttendanceConfig(
        module_enabled=True,
        rsvp_notice_days=5,
        rsvp_last_notice_hours=24,
        rsvp_deadline_hours=2,
        no_rsvp_penalty=1,
        absent_penalty=1,
        no_show_penalty=1,
        autoreserve_threshold=None,
        autosack_threshold=None,
    )


def _cog_with_rounds(db_path, rounds, *, attendance=True, weather=False):
    cog = _cog(db_path)
    div = _division()
    cog.bot.season_service.get_divisions = AsyncMock(return_value=[div])
    cog.bot.season_service.get_division_rounds = AsyncMock(return_value=rounds)
    answer_switch(cog.bot.module_service, "attendance", attendance)
    answer_switch(cog.bot.module_service, "weather", weather)
    answer_switch(cog.bot.module_service, "results", False)
    cog.bot.attendance_service.get_config_or_defaults = AsyncMock(
        return_value=_attendance_config()
    )
    return cog


async def test_an_overdue_check_in_window_refuses_and_commits_nothing(db_path):
    """#121: round 1 three days out against a five-day notice.

    Before this gate the approval succeeded, the call was never scheduled, and the division
    was recorded as having perfect attendance for a round nobody was asked about.
    """
    cog = _cog_with_rounds(db_path, [_round_in(3)])
    interaction = _interaction()

    await _run(cog, interaction)

    replies = _replies(interaction)
    assert "dates that have already gone by" in replies
    assert "check-in call" in replies
    assert "Round 1" in replies
    cog.bot.change_queue.ask.assert_not_awaited()


async def test_the_overdue_refusal_is_private(db_path):
    cog = _cog_with_rounds(db_path, [_round_in(3)])
    interaction = _interaction()

    await _run(cog, interaction)

    assert all(
        call.kwargs.get("ephemeral") is True
        for call in interaction.followup.send.await_args_list
    )


async def test_an_overdue_weather_phase_refuses_on_its_own(db_path):
    """#122: the weather half, with attendance off, so the gate is not carried by #121."""
    cog = _cog_with_rounds(db_path, [_round_in(3)], attendance=False, weather=True)
    interaction = _interaction()

    await _run(cog, interaction)

    assert "weather phase 1" in _replies(interaction)
    cog.bot.change_queue.ask.assert_not_awaited()


async def test_a_season_clear_of_its_windows_still_approves(db_path):
    """The gate must not stand in the way of an ordinary season."""
    cog = _cog_with_rounds(db_path, [_round_in(30)])

    await _run(cog, _interaction())

    _assert_asked(cog)


async def test_the_gate_does_no_arithmetic_without_rounds(db_path):
    """No rounds, no windows — and so no reason to read the configs at all.

    This is what keeps the rest of this file honest. Its cog answers every service with a
    `MagicMock`, so a gate that fetched the check-in config here and subtracted it from a
    round would raise `TypeError` instead of walking the sequence these tests exist to
    walk. The approval being asked of the queue is the proof it did neither, the windows
    being read through the reader the bot carries rather than the cog's configs.

    It is also the regression, blunt and on purpose. `approve_season` reads a dozen services and
    helpers, and an editing slip that removes one while leaving its call raises only when the
    button is actually pressed. The walk ends at the change queue's ask (#439), where the press
    ends: everything before it can refuse, and the approval's own check and jobs follow it on
    the queue. So reaching it, with the approval's own kind, is the proof the whole of it ran,
    not merely the absence of an exception.
    """
    cog = _cog(db_path)
    interaction = _interaction()

    await _run(cog, interaction)

    assert "already gone by" not in _replies(interaction)
    _assert_asked(cog)


# ── #181: the round's own moment, judged whatever the modules ────────────────
# ── A missing channel refuses before the windows are ever looked at ──────────
#
# What these two add is the *order*, which is the one thing only this file can show. That
# a division missing its attendance channel is refused is settled in
# `test_placements_confirmation.py`, where every channel a division posts to is judged by
# Gate S (#374); that the refusal stops the walk before the window gates below is shown
# here. It was once Gate 2c's to refuse, a gate a truthy mock passed for every season put
# through this file until issue #240.
#
# It matters because the two refusals read very differently to a manager. A missing channel
# is a thing to go and set; an overdue check-in window is a schedule to move. Reaching the
# second while the first is outstanding would send a manager to reschedule a season whose
# real fault was one unset channel.

_NO_ATTENDANCE_CHANNEL = ([], ["**Pro** has no attendance channel — `/attendance channel attendance`."])


async def test_a_missing_attendance_channel_refuses_before_the_window_gate(db_path):
    """The channel gate is the earlier one, and a manager hears about it first."""
    cog = _cog_with_rounds(db_path, [_round_in(3)])
    cog.placement_confirmation_faults = AsyncMock(return_value=_NO_ATTENDANCE_CHANNEL)
    interaction = _interaction()

    await _run(cog, interaction)

    replies = _replies(interaction)
    assert "**Pro** has no attendance channel" in replies
    # The window gate sits after it and never ran, so its wording is absent.
    assert "already gone by" not in replies
    cog.bot.change_queue.ask.assert_not_awaited()


async def test_the_window_gate_is_not_consulted_once_a_channel_is_missing(db_path):
    """The proof of the order, rather than of the wording.

    A round three days out against a five-day notice fails the window gate, so this season
    is refusable on both counts. Only the first refusal may be reached.
    """
    cog = _cog_with_rounds(db_path, [_round_in(3)])
    cog.placement_confirmation_faults = AsyncMock(return_value=_NO_ATTENDANCE_CHANNEL)

    await _run(cog, _interaction())

    cog.bot.attendance_service.get_config_or_defaults.assert_not_awaited()


# The windows above are contributed by the modules that configure them. With weather and
# attendance both off there were none, the gate had nothing to check, and a season every
# round of which was already in the past was approved in silence — every round of it then
# stuck at *not run* for good, with no submission channel, no results and no standings.


async def test_a_season_in_the_past_is_refused_with_both_modules_off(db_path):
    """#181 exactly. Before this the approval succeeded and said nothing."""
    cog = _cog_with_rounds(db_path, [_round_in(-90)], attendance=False, weather=False)
    interaction = _interaction()

    await _run(cog, interaction)

    replies = _replies(interaction)
    assert "dates that have already gone by" in replies
    assert "Round 1 has already run" in replies
    cog.bot.change_queue.ask.assert_not_awaited()


async def test_a_past_round_is_refused_with_the_modules_on_too(db_path):
    """The rule does not turn on which modules a league happens to run.

    A gate whose answer depended on enablement is the failure #181 reports, so the same
    season must be refused with attendance on as with it off.
    """
    cog = _cog_with_rounds(db_path, [_round_in(-90)], attendance=True, weather=True)

    await _run(cog, _interaction())

    cog.bot.change_queue.ask.assert_not_awaited()


async def test_the_latest_past_round_is_the_one_named(db_path):
    """Naming round 1 would understate what the manager has to move."""
    rounds = [_round_in(-30, number=1), _round_in(-20, number=2), _round_in(-10, number=3)]
    cog = _cog_with_rounds(db_path, rounds, attendance=False, weather=False)
    interaction = _interaction()

    await _run(cog, interaction)

    assert "Round 3 has already run" in _replies(interaction)


async def test_the_past_round_refusal_is_private(db_path):
    cog = _cog_with_rounds(db_path, [_round_in(-90)], attendance=False, weather=False)
    interaction = _interaction()

    await _run(cog, interaction)

    assert all(
        call.kwargs.get("ephemeral") is True
        for call in interaction.followup.send.await_args_list
    )


async def test_a_future_season_still_approves_with_both_modules_off(db_path):
    """The gate must not stand in the way of an ordinary season."""
    cog = _cog_with_rounds(db_path, [_round_in(30)], attendance=False, weather=False)

    await _run(cog, _interaction())

    _assert_asked(cog)


async def test_a_cancelled_past_round_does_not_refuse_the_season(db_path):
    """Refusing over one would leave a league unable to approve until they deleted it."""
    from leaguebot.core.models.round import RoundStatus

    cancelled = _round_in(-90, number=1)
    cancelled.status = RoundStatus.CANCELLED.value
    cog = _cog_with_rounds(
        db_path, [cancelled, _round_in(30, number=2)], attendance=False, weather=False
    )

    await _run(cog, _interaction())

    _assert_asked(cog)


# ---------------------------------------------------------------------------
# The points-ordering gate (#131)
#
# The defect these pin is not that the rule was wrong — it was right, and had its own
# passing tests — but that the gate asked it about a table nothing had filled in yet.
# Every test of the rule seeded the season's own points by hand, so none of them could
# notice. These drive the approval with the results module on and a config a manager
# could build this afternoon, which is the only vantage point the fault is visible from.
# ---------------------------------------------------------------------------


def _cog_with_results(db_path, **overrides):
    """A cog whose results module is on and whose test mode is off.

    Test mode once mattered here: with it on, the approval attached configs of its own before
    the gate, which is precisely why #131 was invisible to anyone exercising approval in test
    mode. It attaches nothing now (decided 2026-09-23), and off is still said outright.
    """
    cog = _cog(db_path, **overrides)
    # Said outright. Before issue #240 the module read as on because the whole-bot
    # ``AsyncMock`` answered every question truthily, so this fixture's name was the only
    # place the intent existed — and a test meaning to cover a league without the results
    # module would have covered this one just the same.
    answer_switch(cog.bot.module_service, "results", True)
    cog.bot.config_service.get_server_config = AsyncMock(
        return_value=SimpleNamespace(test_mode_active=False)
    )
    return cog


async def _attach(db_path, config_name: str, points: list[tuple[int, int]]) -> None:
    """Build a server-level config holding *points* and attach it to the season."""
    from leaguebot.results.models.points_config import SessionType
    from tests.support import saves

    await saves.create_config(db_path, config_name)
    for position, pts in points:
        await saves.set_session_points(
            db_path, config_name, SessionType.FEATURE_RACE, position, pts
        )
    await saves.attach_config(
        db_path, SEASON_ID, config_name, "SETUP"
    )


async def test_a_wrongly_ordered_points_table_refuses_a_first_approval(db_path):
    """The regression. Before the fix this season was approved without a word."""
    await _attach(db_path, "BROKEN", [(1, 10), (2, 25)])
    cog = _cog_with_results(db_path)
    interaction = _interaction()

    await _run(cog, interaction)

    # In full: the refusal moves into results with no word changed (#283).
    assert _replies(interaction) == (
        "\u274c Season cannot be approved \u2014 points configuration violates monotonic "
        "ordering:\n\u2022 Config 'BROKEN', Feature Race: position 1 (10 pts) < "
        "position 2 (25 pts)"
    )
    cog.bot.change_queue.ask.assert_not_awaited()


async def test_a_refused_season_takes_no_copy_of_the_points_it_was_refused_for(db_path):
    """Refusing must leave nothing behind, or the next approval inherits the bad table."""
    await _attach(db_path, "BROKEN", [(1, 10), (2, 25)])
    cog = _cog_with_results(db_path)

    await _run(cog, _interaction())

    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT COUNT(*) AS n FROM season_points_entries WHERE season_id = ?", (SEASON_ID,)
        )
        assert (await cursor.fetchone())["n"] == 0


@pytest.mark.parametrize("name, points", [
    pytest.param("GOOD", [(1, 25), (2, 18), (3, 15)], id="well ordered"),
    pytest.param("ZEROS", [(1, 25), (2, 18), (3, 0), (4, 0)], id="trailing zeros"),
])
async def test_a_well_ordered_points_table_still_approves(db_path, name, points):
    """The other half: a gate that refuses everything is no better than one that refuses nothing.
    Trailing zeros are the ordinary shape of a points table, not a fault."""
    await _attach(db_path, name, points)
    cog = _cog_with_results(db_path)
    interaction = _interaction()

    await _run(cog, interaction)

    assert "violates monotonic ordering" not in _replies(interaction)
    _assert_asked(cog)


async def test_a_test_season_with_nothing_attached_is_refused_as_any_other(db_path):
    """Test mode attaches Standard and Half Points when it is enabled and at no other moment
    (decided 2026-09-23, #409). The approval once attached them itself where a test season had
    none, overriding a manager who had detached both on purpose.
    """
    from leaguebot.results.services.points import season_points_service

    cog = _cog_with_results(db_path)
    cog.bot.config_service.get_server_config = AsyncMock(
        return_value=SimpleNamespace(test_mode_active=True)
    )
    interaction = _interaction()

    await _run(cog, interaction)

    assert "no points configuration is attached" in _replies(interaction)
    assert await season_points_service.get_attached_config_names(db_path, SEASON_ID) == []
    cog.bot.change_queue.ask.assert_not_awaited()


async def test_entries_left_by_an_earlier_approval_are_still_caught(db_path):
    """The case the old check did cover, and which the new one must not displace.

    The snapshot writes with INSERT OR REPLACE and clears nothing, so a season approved
    once can be holding entries no attached config would ever mention.
    """
    await _attach(db_path, "GOOD", [(1, 25), (2, 18)])
    async with get_connection(db_path) as db:
        for position, pts in [(1, 10), (2, 25)]:
            await db.execute(
                "INSERT INTO season_points_entries "
                "(season_id, config_name, session_type, position, points) "
                "VALUES (?, 'GONE', 'FEATURE_RACE', ?, ?)",
                (SEASON_ID, position, pts),
            )
        await db.commit()
    cog = _cog_with_results(db_path)
    interaction = _interaction()

    await _run(cog, interaction)

    assert "GONE" in _replies(interaction)
    cog.bot.change_queue.ask.assert_not_awaited()


async def test_one_broken_position_is_named_once_however_many_checks_saw_it(db_path):
    """A re-approval is looked at from both sides; the manager reads one line, not two."""
    await _attach(db_path, "BROKEN", [(1, 10), (2, 25)])
    await snapshot_points(db_path, SEASON_ID)
    cog = _cog_with_results(db_path)
    interaction = _interaction()

    await _run(cog, interaction)

    assert _replies(interaction).count("Config 'BROKEN'") == 1


# ── A points configuration attached by name and never created (#132) ──────────


async def _attach_phantom(db_path, config_name: str) -> None:
    """Link a name the store does not hold.

    By hand, because `attach_config` refuses to make one now. The link is still reachable
    two ways — a database written before that refusal, and a configuration removed from
    under a season — so the gate has to cope with what the command no longer creates.
    """
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO season_points_links (season_id, config_name) VALUES (?, ?)",
            (SEASON_ID, config_name),
        )
        await db.commit()


async def test_approve_refuses_and_names_a_phantom_points_config(db_path):
    """The regression for #132, and the whole of what a league saw: nothing at all.

    A mistyped name satisfied the "a points configuration is attached" count, and the
    snapshot below then raised `ConfigNotFoundError` mid-command. The interaction had
    already been deferred and the tree has no error handler, so the command ended having
    sent no message whatever — the thinking indicator simply expired, and every retry did
    the same. Before the gate this test does not merely fail, it raises.
    """
    await _attach_phantom(db_path, "Standrad")
    cog = _cog_with_results(db_path)
    interaction = _interaction()

    await _run(cog, interaction)

    # In full, naming the configuration that is missing: the refusal moves into results with
    # no word changed (#283).
    assert _replies(interaction) == _PHANTOM_REFUSAL
    cog.bot.change_queue.ask.assert_not_awaited()


#: The approval's refusal of a season attached to a points configuration named "Standrad" that
#: does not exist, word for word.
_PHANTOM_REFUSAL = (
    "\u274c Season cannot be approved \u2014 R&S prerequisites not met:\n"
    "\u2022 points configuration **Standrad** is attached to this season but does not exist "
    "\u2014 create it with `/results config add`, or drop it with "
    "`/results config detach Standrad`"
)


@pytest.mark.parametrize("points", [
    pytest.param([(1, 25), (2, 18)], id="a sound table"),
    pytest.param([(1, 10), (2, 25)], id="a table out of order"),
])
async def test_a_phantom_alongside_a_real_config_is_still_refused(db_path, points):
    """One good configuration does not excuse the one that is not there; and where the other
    is out of order as well, the approval stops at the missing one, its one refusal naming it
    and not the ordering."""
    await _attach(db_path, "OTHER", points)
    await _attach_phantom(db_path, "Standrad")
    cog = _cog_with_results(db_path)
    interaction = _interaction()

    await _run(cog, interaction)

    assert _replies(interaction) == _PHANTOM_REFUSAL
    cog.bot.change_queue.ask.assert_not_awaited()


async def test_a_season_refused_for_a_phantom_config_takes_no_snapshot(db_path):
    """The snapshot is what used to raise; it must not run at all now."""
    await _attach(db_path, "GOOD", [(1, 25), (2, 18)])
    await _attach_phantom(db_path, "Standrad")
    cog = _cog_with_results(db_path)

    await _run(cog, _interaction())

    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT COUNT(*) AS n FROM season_points_entries WHERE season_id = ?", (SEASON_ID,)
        )
        assert (await cursor.fetchone())["n"] == 0


async def test_the_refusal_names_every_phantom_at_once(db_path):
    """Two typos are two lines, so a manager does not approve once per mistake."""
    await _attach_phantom(db_path, "Standrad")
    await _attach_phantom(db_path, "Haf Points")
    cog = _cog_with_results(db_path)
    interaction = _interaction()

    await _run(cog, interaction)

    replies = _replies(interaction)
    assert "Standrad" in replies
    assert "Haf Points" in replies


# ── #408: a refused approval writes no sessions ──────────────────────────────
#
# Every test above that says a refusal "commits nothing" asks only whether the season went
# active, and none of them gave the season a division, so none could see that the sessions of
# every round were written ahead of most of the gates and left behind by the refusal. The next
# approval wrote a full second set, and every forecast named each session twice. These seed a
# real division and round and count rows: since #439 the sessions are written by the
# approval's one save on the change queue, which a refusal never asks for, and that each round
# gets its sessions once however often the save is tried is `test_season_approval_change.py`'s.

DIVISION_ID = 21


async def _seed_round(db_path, *, days_out: float = 30):
    """One division of the fixture's season holding one Normal round, as rows its sessions
    can name. Returns the round."""
    rnd = _round_in(days_out, div_id=DIVISION_ID)
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO divisions (id, season_id, name, tier, mention_role_id) "
            "VALUES (?, ?, 'Premier', 1, 555)",
            (DIVISION_ID, SEASON_ID),
        )
        await db.execute(
            "INSERT INTO rounds (id, division_id, round_number, format, track_name, "
            "scheduled_at) VALUES (?, ?, 1, 'NORMAL', 'Silverstone', ?)",
            (rnd.id, DIVISION_ID, rnd.scheduled_at.isoformat()),
        )
        await db.commit()
    return rnd


def _writing_sessions(cog, db_path, rnd):
    """Point *cog* at the seeded round, whose sessions are counted as rows."""
    season_svc = cog.bot.season_service
    season_svc.get_divisions = AsyncMock(return_value=[_division(div_id=DIVISION_ID)])
    season_svc.get_division_rounds = AsyncMock(return_value=[rnd])
    return cog


async def _session_types(db_path) -> list[str]:
    async with get_connection(db_path) as db:
        cursor = await db.execute("SELECT session_type FROM sessions ORDER BY id")
        return [r["session_type"] for r in await cursor.fetchall()]


# One for each way the approval can stop after the point its sessions used to be written.
# Each builds the cog, and returns the words its refusal is known by and the deadline the
# view would pass.


async def _no_points_configuration(db_path, monkeypatch):
    return _cog_with_results(db_path), "no points configuration is attached", None


async def _a_wrongly_ordered_points_table(db_path, monkeypatch):
    await _attach(db_path, "BROKEN", [(1, 10), (2, 25)])
    return _cog_with_results(db_path), "violates monotonic ordering", None


async def _no_signup_channel(db_path, monkeypatch):
    cog = _cog(db_path)
    answer_switch(cog.bot.module_service, "signup", True)
    cog.bot.signup_module_service.get_config = AsyncMock(
        return_value=SimpleNamespace(signup_channel_id=None)
    )
    # Signup's refusals, signed up after results' as signup's wiring signs them (#286, item 25).
    sign_up_signup_refusals(cog.bot)
    return cog, "missing required configuration", None


async def _a_past_round(db_path, monkeypatch):
    return _cog(db_path), "already gone by", None


async def _an_unusable_team_name(db_path, monkeypatch):
    cog = _cog(db_path, team_name_problems=AsyncMock(return_value=["Team ✱ cannot be a field"]))
    return cog, "these team names break the naming rules", None


async def _a_lineup_too_small(db_path, monkeypatch):
    cog = _cog(db_path, lineup_problems=AsyncMock(return_value=["No seat for driver 3"]))
    return cog, "cannot draw this season", None


async def _an_image_fault(db_path, monkeypatch):
    return (
        _images_on(_cog(db_path), rasteriser=_RASTERISER),
        "image module is not correctly configured",
        None,
    )


async def _a_review_expired_at_the_backup_question(db_path, monkeypatch):
    """Test mode asks about a backup after every gate, and a review already run out there
    approves nothing. A backup taken at that question saves the season as it was before the
    approval, so nothing may have been written by then either."""
    cog = _cog(db_path)
    cog.bot.config_service.get_server_config = AsyncMock(
        return_value=SimpleNamespace(test_mode_active=True)
    )
    return cog, "expired before the season could be approved", (
        datetime.now(timezone.utc) - timedelta(seconds=1)
    )


@pytest.mark.parametrize(
    "refusal",
    [
        _no_points_configuration,
        _a_wrongly_ordered_points_table,
        pytest.param(_no_signup_channel, id="no_signup_channel"),
        _a_past_round,
        pytest.param(_an_unusable_team_name, id="an_unusable_team_name"),
        _a_lineup_too_small,
        _an_image_fault,
        _a_review_expired_at_the_backup_question,
    ],
    ids=lambda f: f.__name__.lstrip("_"),
)
async def test_a_refused_approval_writes_no_sessions(db_path, monkeypatch, refusal):
    cog, refused_for, deadline = await refusal(db_path, monkeypatch)
    rnd = await _seed_round(db_path, days_out=-1 if refusal is _a_past_round else 30)
    _writing_sessions(cog, db_path, rnd)
    interaction = _interaction()

    await _run(cog, interaction, deadline=deadline)

    assert refused_for in _replies(interaction)
    cog.bot.change_queue.ask.assert_not_awaited()
    assert await _session_types(db_path) == []


# ── Every gate's refusal is recorded (#482) ─────────────────────────────────
#
# The core specification's "The record of what changed": a refusal is one line in the log
# channel naming the member, what was refused and why. Each gate below answers the manager as
# it does today, and writes one "⛔ … refused for …" line naming the ✅ Approve button and the
# review it belongs to; a gate whose reply is a list carries every item of it in the line.


def _recorded_interaction(cog):
    """The manager's press, connected to the cog's log channel so the refusal line can be read."""
    interaction = _interaction()
    interaction.client = cog.bot
    return interaction


def _logged(cog) -> list[str]:
    return [call.args[0] for call in cog.bot.output_router.post_log.await_args_list]


def _what_the_line_carries(reply: str) -> list[str]:
    """What the refusal line must hold of *reply*: each item of a listed reply, or else the
    reply's first line without its mark."""
    lines = [line.strip() for line in reply.splitlines() if line.strip()]
    items = [line.removeprefix("•").strip() for line in lines if line.startswith("•")]
    if items:
        return items
    first = lines[0]
    for mark in ("⛔", "❌"):
        first = first.removeprefix(mark)
    return [first.strip()]


async def _gate_no_pending_setup(db_path, monkeypatch):
    cog = _cog(db_path)
    hold_setup(cog.bot.season_service, None, divisions=False)
    return cog, "⛔ The season is no longer in placements. **Nothing has been approved.**"


async def _gate_no_longer_in_placements(db_path, monkeypatch):
    from leaguebot.core.models.season import SeasonStage

    cog = _cog(db_path)
    cog.bot.season_service.get_stage = AsyncMock(return_value=SeasonStage.ONGOING)
    return cog, "no longer in placements"


async def _gate_no_divisions(db_path, monkeypatch):
    return _cog(db_path, season_has_divisions=AsyncMock(return_value=False)), "no divisions"


async def _gate_s_unsettled_signups_and_channel_faults(db_path, monkeypatch):
    cog = _cog(
        db_path,
        placement_confirmation_faults=AsyncMock(
            return_value=(
                ["Driver <@501>'s signup is not settled"],
                ["**Pro** has no results channel set"],
            )
        ),
    )
    return cog, "Season cannot be approved"


async def _gate_tiers_not_sequential(db_path, monkeypatch):
    from leaguebot.framework.models.refusal import Refused

    cog = _cog(db_path)
    cog.bot.season_service.validate_division_tiers = AsyncMock(
        side_effect=Refused("Tiers must be sequential from 1.")
    )
    return cog, "Tiers must be sequential from 1."


async def _gate_0_a_division_without_rounds(db_path, monkeypatch):
    return _cog_with_rounds(db_path, [], attendance=False), "have no rounds: **Premier**"


async def _gate_0b_two_rounds_at_one_moment(db_path, monkeypatch):
    first, second = _round_in(30, number=1), _round_in(30, number=2)
    second.scheduled_at = first.scheduled_at
    cog = _cog_with_rounds(db_path, [first, second], attendance=False)
    return cog, "duplicate round times detected"


async def _gate_2_no_points_configuration(db_path, monkeypatch):
    return _cog_with_results(db_path), "no points configuration is attached"


async def _gate_2a_points_out_of_order(db_path, monkeypatch):
    await _attach(db_path, "BROKEN", [(1, 10), (2, 25)])
    return _cog_with_results(db_path), "violates monotonic ordering"


async def _gate_2b_no_signup_channel(db_path, monkeypatch):
    cog, _words, _deadline = await _no_signup_channel(db_path, monkeypatch)
    return cog, "missing required configuration"


async def _a_signup_channel_on(db_path, server):
    """Signup on, its signup channel (900) set, the league's base role 950, and the press made on
    *server*, which the test reads off the cog."""
    cog = _cog(db_path)
    answer_switch(cog.bot.module_service, "signup", True)
    cog.bot.signup_module_service.get_config = AsyncMock(
        return_value=SimpleNamespace(signup_channel_id=900)
    )
    # The base role, whose ping the signup channel's check judges (#825).
    cog.bot.config_service.get_server_config = AsyncMock(return_value=SimpleNamespace(
        test_mode_active=False, base_role_id=950, driver_role_id=951,
    ))
    sign_up_signup_refusals(cog.bot)
    cog.guild = server
    return cog


async def _gate_2b_signup_channel_gone(db_path, monkeypatch):
    from tests.support.channel_faults import server_holding

    cog = await _a_signup_channel_on(db_path, server_holding(gone=(900,)))
    return cog, "is no longer on the server"


async def _gate_2b_signup_channel_unusable(db_path, monkeypatch):
    from tests.support.channel_faults import server_holding

    cog = await _a_signup_channel_on(db_path, server_holding(unusable={900: ("send_messages",)}))
    # A confirmed season's `/signup channel` only replaces a channel gone from the server.
    return cog, (
        "missing permissions the bot needs there: Send Messages", "give the bot them",
    ), ("`/signup channel`",)


async def _gate_2b_signup_channel_cannot_ping_the_base_role(db_path, monkeypatch):
    from tests.support.channel_faults import server_holding

    server = server_holding(unusable={900: ("mention_everyone",)})
    # The base role does not allow anyone to mention it.
    server.get_role.return_value.mentionable = False
    cog = await _a_signup_channel_on(db_path, server)
    return cog, (
        "missing permissions the bot needs there: Mention @everyone, @here and All Roles",
        "give the bot them or let anyone mention the base role",
    ), ("`/signup channel`",)


async def _gate_2d_a_round_already_run(db_path, monkeypatch):
    cog = _cog_with_rounds(db_path, [_round_in(-90)], attendance=False)
    return cog, "dates that have already gone by"


async def _gate_3a_an_unusable_team_name(db_path, monkeypatch):
    cog = _cog(db_path, team_name_problems=AsyncMock(return_value=["Team ✱ cannot be a field"]))
    return cog, "\u274c Season cannot be approved \u2014 these team names break the naming rules:"


async def _gate_4a_a_lineup_too_small(db_path, monkeypatch):
    cog = _cog(db_path, lineup_problems=AsyncMock(return_value=["No seat for driver 3"]))
    return cog, "cannot draw this season"


async def _gate_4b_an_image_fault(db_path, monkeypatch):
    cog = _images_on(_cog(db_path), rasteriser=_RASTERISER)
    return cog, "image module is not correctly configured"


@pytest.mark.parametrize(
    "gate",
    [
        pytest.param(
            _gate_no_pending_setup,
            marks=pytest.mark.xfail(strict=True, reason="#873: Approve with no season being set up still says there is no pending season setup"),
        ),
        _gate_no_longer_in_placements,
        _gate_no_divisions,
        _gate_s_unsettled_signups_and_channel_faults,
        pytest.param(_gate_tiers_not_sequential, id="tiers_not_sequential"),
        _gate_0_a_division_without_rounds,
        _gate_0b_two_rounds_at_one_moment,
        _gate_2_no_points_configuration,
        _gate_2a_points_out_of_order,
        pytest.param(_gate_2b_no_signup_channel, id="2b_no_signup_channel"),
        pytest.param(_gate_2b_signup_channel_gone, id="2b_signup_channel_gone"),
        pytest.param(_gate_2b_signup_channel_unusable, id="2b_signup_channel_unusable"),
        pytest.param(
            _gate_2b_signup_channel_cannot_ping_the_base_role,
            id="2b_signup_channel_cannot_ping_the_base_role",
        ),
        _gate_2d_a_round_already_run,
        pytest.param(_gate_3a_an_unusable_team_name, id="3a_an_unusable_team_name"),
        _gate_4a_a_lineup_too_small,
        _gate_4b_an_image_fault,
    ],
    ids=lambda f: f.__name__.removeprefix("_gate_"),
)
async def test_every_approval_gate_refusal_is_recorded(db_path, monkeypatch, gate):
    """Manager (id 77) presses ✅ Approve and one gate refuses: the reply is today's, nothing is
    approved, and the log channel gets exactly one refusal line naming the button and its
    review, carrying the reply's reason — every item of it where the reply is a list. A gate
    that judges the server is pressed on the one it gives the cog; one that names words the reply
    must not carry finds none of them in it, and one that names several finds each."""
    cog, reply_says, *reply_omits = await gate(db_path, monkeypatch)
    interaction = _recorded_interaction(cog)
    interaction.guild = getattr(cog, "guild", None)

    await _run(cog, interaction)

    reply = _replies(interaction)
    for says in ((reply_says,) if isinstance(reply_says, str) else reply_says):
        assert says in reply, (says, reply)
    for omitted in (reply_omits[0] if reply_omits else ()):
        assert omitted not in reply, (omitted, reply)
    cog.bot.change_queue.ask.assert_not_awaited()
    lines = _logged(cog)
    assert len(lines) == 1, lines
    line = lines[0]
    head = line.splitlines()[0]
    assert head.startswith("⛔ ")
    assert "Approve" in head and "/season placements-review" in head
    assert " refused for Manager (<@77>) — " in head
    for carried in _what_the_line_carries(reply):
        assert carried in line, (carried, line)
