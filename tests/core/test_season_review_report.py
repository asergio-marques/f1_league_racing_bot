"""Running `/season placements-review` end to end, and what decides whether Approve is offered.

Issue #208. The helpers `/season placements-review` reads from each have tests of their own, but nothing
drove the command itself — some two hundred statements of report assembly that no test reached.
This file runs it with the image module off, so the graphics helpers stay out of the way and
what is under test is the report and the decision at the end of it.

**The review is one message per subsection, and an empty one is not sent.** It outgrew
Discord's 2000-character limit as one block, and an over-long send loses the whole message
rather than its tail. A module that is switched off has no configuration to review, so its
heading does not appear at all — `test_a_disabled_modules_configuration_is_not_reviewed` holds
that, since an empty heading is noise a manager has to read past.

**Every division gets its banner, its channels, its calendar and its lineup, in that order.**
Channels that are not set say so rather than being left out, because an absent line and a
configured channel read the same to someone skimming.

**Approve is offered only if nothing stands in the way.** A calendar holding a round already
run, a points table out of order, a points configuration that does not exist or none attached
at all (#409) — each withholds the question and says why. The reasons are told privately, as
the command's follow-ups: they are for the reviewer, and the public review is what the
approval later clears from the channel. A picture that will not draw withholds the button too,
but that is found when the review's change draws it (`test_season_review_changes.py`).

**The review is asked of the change queue** (#439, slice 6b, C94; decision 5, "Whole review on
the queue"). The command computes the report as it always did and asks `season.review.post`
once, with the manager's interaction, to post it in the command's channel: the report's
sections, each picture the league will see in place of a section's text, and the question
where it is offered. The command posts nothing public itself. So what a test reads as the
public review is that request, and the private reasons are still the command's follow-ups.

**Unsettled signups are named, publicly.** Every signup has to be placed or turned down before
placements are confirmed (issue #220), and whoever reads the review is shown who is still waiting
— not merely how many.

**Test mode promises no points configuration.** It attaches Standard and Half Points when it
is enabled and at no other moment (decided 2026-09-23), so a test season with nothing attached
is refused as any other season is, and the review says nothing about their coming back.
"""
from __future__ import annotations

from contextlib import ExitStack, contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from leaguebot.core.cogs.season_cog import SeasonCog
from leaguebot.core.models.round import RoundFormat
from leaguebot.framework.db.database import get_connection, run_migrations
from leaguebot.core.services.drivers.placement_service import PlacementService
from leaguebot.framework.utils.hooks import AwaitedHook
from tests.support.review_workflows import (
    placement_faults, record_review_views, run_workflow, sign_up_confirmation_refused,
    sign_up_division_lines_read,
)
from tests.support.setup_reads import hold_setup

from tests.support.undecorate import undecorate
from tests.support.switches import answer_switch

SERVER_ID = 12808
SEASON_ID = 13
DIVISION_ID = 21
USER_ID = 77
#: The channel the manager runs the review in, where it is posted: the league's interaction channel.
COMMAND_CHANNEL = 2

#: The gates a test stands in, each a function of `approval_checks` that the review command and
#: the approval's workflow call alike.
_GATES = (
    "team_name_problems", "lineup_problems", "image_configuration_faults",
    "placement_confirmation_faults", "season_has_divisions",
)

#: Results' points gates a test stands in, each a function of results' `season_points_service`
#: that its review section and its refusals call alike (#283).
_POINTS_GATES = (
    "missing_points_config_problems", "no_points_config_attached", "points_ordering_problems",
)

#: The review's sections a test stands in, each a function of `season_review_report`.
_SECTIONS = ("image_section", "calendar_capacity_warning", "attendance_capacity_warning")


@contextmanager
def _gates_of(cog):
    """Each gate *cog* stands in for, patched on `approval_checks`, on results' service for a
    points gate, or on `season_review_report` for a section, for as long as it is held."""
    from leaguebot.core.services.seasons import approval_checks, season_review_report
    from leaguebot.results.services.points import season_points_service

    with ExitStack() as stack:
        for module, gates in (
            (approval_checks, _GATES),
            (season_points_service, _POINTS_GATES),
            (season_review_report, _SECTIONS),
        ):
            for gate in gates:
                if gate in vars(cog):
                    stack.enter_context(patch.object(module, gate, vars(cog)[gate]))
        yield


async def _run_review(cog, interaction) -> None:
    """Run `/season placements-review` on *cog*, its gates stood in on `approval_checks`."""
    with _gates_of(cog):
        await undecorate(SeasonCog.season_review)(cog, interaction)

POST = "season.review.post"
#: What the drawings the command used to make itself are stood down by, where they still exist.
_TODAY_S_DRAWING = (
    "_prerender_review_images",
    "_discard_prepared_review_images",
    "_post_review_calendar_image",
    "_post_review_lineup_image",
    "_post_approval_prompt",
)


# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------


@pytest.fixture
async def db_path(tmp_path):
    path = str(tmp_path / "review_report.db")
    await run_migrations(path)
    async with get_connection(path) as db:
        await db.execute(
            "INSERT INTO server_configs (server_id, manager_role_id, "
            "interaction_channel_id, log_channel_id) VALUES (?, 1, 2, 3)",
            (SERVER_ID,),
        )
        await db.execute(
            "INSERT INTO seasons (id, start_date, status, season_number) "
            "VALUES (?, '2026-03-01', 'SETUP', 4)",
            (SEASON_ID,),
        )
        await db.execute(
            "INSERT INTO divisions (id, season_id, name, tier, mention_role_id) "
            "VALUES (?, ?, 'Pro', 1, 555)",
            (DIVISION_ID, SEASON_ID),
        )
        # Pro's results, standings and verdicts channels, as `_division` gives them.
        await db.execute(
            "INSERT INTO division_results_config (division_id, results_channel_id, "
            "standings_channel_id, penalty_channel_id) VALUES (?, 703, 704, '705')",
            (DIVISION_ID,),
        )
        await db.commit()
    return path


def _pending(season_id: int = SEASON_ID):
    return SimpleNamespace(
        server_id=SERVER_ID,
        season_id=season_id,
        season_number=4,
        game_edition=25,
        divisions=[],
    )


def _division(**overrides):
    fields = dict(
        id=DIVISION_ID,
        name="Pro",
        tier=1,
        mention_role_id=555,
        calendar_channel_id=701,
        lineup_channel_id=702,
    )
    fields.update(overrides)
    return SimpleNamespace(**fields)


def _round(number: int = 1, *, days_away: float = 30):
    return SimpleNamespace(
        id=number,
        division_id=DIVISION_ID,
        round_number=number,
        track_name="Silverstone",
        status="NOT_RUN",
        format=RoundFormat.NORMAL,
        scheduled_at=datetime.now(timezone.utc) + timedelta(days=days_away),
    )


def _cog(
    db_path,
    *,
    weather=False,
    signup=False,
    results=False,
    attendance=False,
    divisions=None,
    rounds=None,
    teams=None,
    teams_with_roles=None,
    test_mode=False,
    phantoms=None,
    nothing_attached=False,
    points_faults=None,
    name_problems=None,
    pending=None,
    images=False,
    image_faults=None,
    lineup_problems=None,
):
    cog = SeasonCog.__new__(SeasonCog)
    bot = MagicMock()
    bot.db_path = db_path
    bot.output_router.post_log = AsyncMock()
    # The windows hook as the builder signs attendance and weather up to it, which the review
    # reads the modules' leads through; and the review sections hook as the builder signs
    # signup, attendance, results and weather up to it, each section read through the module
    # stubs below.
    from leaguebot.__main__ import _sign_up_to_review_sections, _sign_up_to_round_windows

    _sign_up_to_round_windows(bot)
    _sign_up_to_review_sections(bot)
    # Each division's results and attendance lines, through the hook the review gathers them by.
    sign_up_division_lines_read(bot)
    # Results' refusals, through the hook a season's confirmation is refused through.
    sign_up_confirmation_refused(bot)
    cog.bot = bot

    # The season being set up, read from the database (#283).
    hold_setup(bot.season_service, pending or _pending())

    modules = bot.module_service
    answer_switch(modules, "weather", weather)
    answer_switch(modules, "signup", signup)
    answer_switch(modules, "results", results)
    answer_switch(modules, "attendance", attendance)
    answer_switch(modules, "images", images)

    bot.signup_module_service.get_config = AsyncMock(
        return_value=SimpleNamespace(signup_channel_id=900)
    )
    bot.signup_module_service.get_settings = AsyncMock(
        return_value=SimpleNamespace(
            time_type="TIME_TRIAL", time_image_required=True
        )
    )
    bot.signup_module_service.get_slots = AsyncMock(
        return_value=[SimpleNamespace(display_label="Sunday 20:00")]
    )

    attendance_cfg = SimpleNamespace(
        rsvp_notice_days=5,
        rsvp_last_notice_hours=24,
        rsvp_deadline_hours=2,
        no_rsvp_penalty=1,
        absent_penalty=2,
        no_show_penalty=3,
        autoreserve_threshold=None,
        autosack_threshold=10,
    )
    bot.attendance_service.get_config = AsyncMock(return_value=attendance_cfg)
    bot.attendance_service.get_config_or_defaults = AsyncMock(return_value=attendance_cfg)
    bot.attendance_service.get_division_config = AsyncMock(
        return_value=SimpleNamespace(rsvp_channel_id=801, attendance_channel_id=None)
    )

    # The two roles are the league's, on the server configuration (issue #276).
    bot.config_service.get_server_config = AsyncMock(
        return_value=SimpleNamespace(
            test_mode_active=test_mode, base_role_id=901, driver_role_id=902
        )
    )
    bot.team_service.get_teams_with_roles = AsyncMock(
        return_value=teams_with_roles
        if teams_with_roles is not None
        else [
            {"name": "Red", "full_name": "Red", "role_id": 3001, "is_reserve": False},
            {"name": "Reserves", "full_name": "Reserves", "role_id": 3009, "is_reserve": True},
        ]
    )
    bot.team_service.get_division_teams = AsyncMock(
        return_value=teams if teams is not None else [{"name": "Red", "full_name": "Red"}]
    )
    # Each division's lineup, read of the placements on the review's database (#283).
    bot.placement_service = PlacementService(db_path)
    # The divisions the review shows, read with the season's divisions.
    bot.season_service.get_divisions = AsyncMock(
        return_value=divisions if divisions is not None else [_division()]
    )
    bot.season_service.get_division_rounds = AsyncMock(
        return_value=rounds if rounds is not None else [_round()]
    )

    cog.team_name_problems = AsyncMock(return_value=name_problems or [])
    cog.missing_points_config_problems = AsyncMock(return_value=phantoms or [])
    cog.no_points_config_attached = AsyncMock(return_value=nothing_attached)
    cog.points_ordering_problems = AsyncMock(return_value=points_faults or [])
    # The review is asked of the queue (C94): the request is recorded, not run.
    bot.change_queue.ask = AsyncMock(return_value=1)
    # Until #439's C93 and C94, the command draws its pictures and posts its question itself;
    # those are stood down so the request is all a test reads. They are gone once it asks.
    for name in _TODAY_S_DRAWING:
        if hasattr(SeasonCog, name):
            setattr(cog, name, _stood_down(name))

    # The image section. What it prints has tests of its own, in
    # `tests/image/test_image_drawing_review.py`; under test here is whether its faults withhold
    # the button (#396), so the report lines are stubbed and the fault reading is left real. The
    # image module's drawing answers "nothing wrong" to each question of the configuration, and
    # neither picture is wanted: a mock's answer read as a fault would withhold the button on the
    # harness.
    cog.image_section = AsyncMock(return_value=[])
    cog.calendar_capacity_warning = AsyncMock(return_value=[])
    cog.attendance_capacity_warning = AsyncMock(return_value=[])
    cog.lineup_problems = AsyncMock(return_value=lineup_problems or [])
    bot.image_drawing.rasteriser_fault = MagicMock(return_value=None)
    bot.image_drawing.template_faults = AsyncMock(return_value=[])
    bot.image_drawing.colour_shortfall_problems = AsyncMock(return_value=[])
    bot.image_drawing.portrait_fault = AsyncMock(return_value=None)
    bot.image_drawing.calendar_wanted = AsyncMock(return_value=False)
    bot.image_drawing.lineup_wanted = AsyncMock(return_value=False)
    # Signup's section asks the drawing whether a nationality is accepted (#878), through core's
    # reader on the league's database: the switch is off.
    bot.signup_module_service._db_path = db_path
    bot.image_drawing.nationality_accepted_on = AsyncMock(return_value=False)
    # With the image module off, the review's image section states the switch's line alone,
    # as the drawing words it (#878): the switch is off.
    bot.image_drawing.nationality_review_lines = AsyncMock(
        return_value=["  ❌ Nationality switch: off"]
    )
    if image_faults is not None:
        cog.image_configuration_faults = AsyncMock(return_value=image_faults)

    # In Placements with nothing unsettled (issue #220); those gates are tested in
    # test_placements_confirmation.py.
    from leaguebot.core.models.season import SeasonStage

    bot.season_service.get_stage = AsyncMock(return_value=SeasonStage.PLACEMENTS)
    bot.season_service.get_confirmed_season = AsyncMock(return_value=None)
    cog.placement_confirmation_faults = AsyncMock(return_value=placement_faults())
    # A season with no division is refused on its own terms, pinned in test_placements_confirmation.py.
    cog.season_has_divisions = AsyncMock(return_value=True)
    # The approval judges the dates on the queue's clock, here the host's.
    bot.change_queue.now = MagicMock(side_effect=lambda: datetime.now(timezone.utc))
    return cog


def _stood_down(name: str):
    """A stand-in for one of today's drawing helpers: nothing pre-drawn, every section text."""
    import leaguebot.core.cogs.season_cog as season_cog

    if name == "_prerender_review_images":
        return AsyncMock(return_value={})
    if name == "_discard_prepared_review_images":
        return MagicMock()
    if name == "_post_approval_prompt":
        return AsyncMock()
    return AsyncMock(return_value=getattr(season_cog, "REVIEW_IMAGE_TEXT", None))


def _interaction():
    interaction = MagicMock()
    interaction.guild_id = SERVER_ID
    interaction.user = MagicMock()
    interaction.user.id = USER_ID
    interaction.response = MagicMock()
    interaction.response.defer = AsyncMock()
    interaction.response.send_message = AsyncMock()
    interaction.followup = MagicMock()
    interaction.followup.send = AsyncMock(return_value=MagicMock())
    interaction.channel = MagicMock()
    interaction.channel.send = AsyncMock(return_value=MagicMock())
    interaction.channel_id = COMMAND_CHANNEL
    return interaction


async def _review(cog, interaction):
    """Run the command, returning what it shows as ``(text, ephemeral)``: the public review it
    asked the queue to post (its report's sections, then its question where it is offered),
    then its private follow-ups. It must ask `season.review.post` exactly once, with the
    manager's interaction, and post nothing public itself; the request is kept on the cog, read
    by `_asked`.
    """
    from leaguebot.core.services.seasons import season_fingerprint_service as sfs

    async def _evidence(*_args, **_kwargs):
        return sfs.SeasonFingerprint({"the season": "as reported"})

    sent = interaction.followup.send
    with patch(
        "leaguebot.weather.services.weather_config_service.get_weather_pipeline_config",
        new=AsyncMock(
            return_value=SimpleNamespace(phase_1_days=5, phase_2_days=2, phase_3_hours=2)
        ),
    ), patch.object(sfs, "take_fingerprint", _evidence):
        await _run_review(cog, interaction)
    asked = [call for call in cog.bot.change_queue.ask.await_args_list
             if (call.kwargs.get("kind") or (call.args[0] if call.args else None)) == POST]
    assert len(asked) == 1, cog.bot.change_queue.ask.await_args_list
    [call] = asked
    assert call.kwargs.get("interaction") is interaction
    review = call.kwargs.get("payload") or call.args[1]
    cog.review_asked = review
    followups = [
        (str(c.args[0]) if c.args else "", bool(c.kwargs.get("ephemeral")))
        for c in sent.await_args_list
    ]
    assert [text for text, ephemeral in followups if not ephemeral] == [], (
        "the command posts nothing public itself"
    )
    public = [(text, False) for text in review["report"]]
    if review.get("question"):
        public.append((review["question"], False))
    return public + followups


def _asked(cog) -> dict:
    """The review the command asked the queue to post."""
    return cog.review_asked


def _offered(cog) -> bool:
    """Whether the review asked of the queue carries the question Approve is offered on."""
    return bool(_asked(cog).get("question"))


def _pictures(cog) -> list[dict]:
    """The pictures the review asked of the queue, each with the text it stands in for."""
    return list(_asked(cog).get("pictures") or [])


def _public(messages) -> str:
    return "\n".join(text for text, ephemeral in messages if not ephemeral)


def _private(messages) -> str:
    return "\n".join(text for text, ephemeral in messages if ephemeral)


# ---------------------------------------------------------------------------
# Getting a review at all
# ---------------------------------------------------------------------------


async def test_a_server_with_no_pending_setup_is_told_to_start_one(db_path):
    cog = _cog(db_path)
    hold_setup(cog.bot.season_service, None, divisions=False)
    interaction = _interaction()
    interaction.response.is_done = MagicMock(return_value=False)

    await _run_review(cog, interaction)

    reply = str(interaction.response.send_message.await_args.args[0])
    assert "/season setup" in reply
    interaction.response.defer.assert_not_awaited()


async def test_the_review_is_asked_of_the_queue_to_be_posted_in_the_command_s_channel(db_path):
    """It is a report a league's staff read together, not a private preview, and the public
    messages are what the approval later clears. The manager runs the review in channel 2: one
    request of `season.review.post` is asked, with their interaction, to post it in channel 2,
    naming season 13, the manager as reviewer and `/season placements-review`, and carrying the
    evidence its report was computed from."""
    cog = _cog(db_path)
    interaction = _interaction()

    await _review(cog, interaction)

    review = _asked(cog)
    assert (review["channel_id"], review["season_id"]) == (COMMAND_CHANNEL, SEASON_ID)
    assert (review["reviewer_id"], review["review"]) == (USER_ID, "/season placements-review")
    assert review["evidence"]


async def test_the_heading_names_the_season_and_the_game(db_path):
    cog = _cog(db_path)
    messages = await _review(cog, _interaction())

    assert "Season Review (Season #4 — F1 25)" in _public(messages)


# ---------------------------------------------------------------------------
# The module sections
# ---------------------------------------------------------------------------


async def test_every_module_is_listed_as_on_or_off(db_path):
    """Weather and results on, signup, attendance and images off: the Modules section lists the
    five in the one order, each saying whether it is on or off and until when that can change."""
    cog = _cog(db_path, weather=True, results=True)
    messages = await _review(cog, _interaction())

    public = _public(messages)
    assert (
        "**Modules**\n"
        "  Weather: ✅ Enabled — can be switched off later, but not back on once placements are"
        " confirmed\n"
        "  Signup: ❌ Disabled — fixed for the season once the configuration is confirmed\n"
        "  Results: ✅ Enabled — can be switched off later, but not back on once placements are"
        " confirmed\n"
        "  Attendance: ❌ Disabled — can be switched on only until placements are confirmed\n"
        "  Images: ❌ Disabled — can be switched on only until placements are confirmed\n"
    ) in public


async def test_a_disabled_modules_configuration_is_not_reviewed(db_path):
    """A module that is off has no configuration to review; an empty heading is noise a
    manager has to read past. The image module is off too, yet its nationality switch still
    governs (#878): the review posts an **Image output** message holding the switch's line
    alone, as the drawing words it, and nothing of the image configuration."""
    cog = _cog(db_path)
    # The image section is built for real here, on the harness's drawing.
    del cog.image_section
    messages = await _review(cog, _interaction())

    public = _public(messages)
    assert "Weather Config" not in public
    assert "Signup Config" not in public
    assert "Attendance Config" not in public
    assert ("**Image output**\n  ❌ Nationality switch: off", False) in messages
    cog.bot.image_drawing.review_section.assert_not_called()


async def test_each_subsection_is_its_own_message_in_the_order_a_manager_reads_them(db_path):
    """Every module on, the image module's section running past Discord's 2000 characters: the
    review asked of the queue opens with the season and its modules, then signup's, attendance's,
    results', weather's and the image module's sections, each a post of its own, ahead of the
    divisions. The long section, fourteen outputs switched off, each with two reasons indented
    beneath it as the image module writes them, is one post too, handed over whole: dividing it
    is the posting handler's."""
    cog = _cog(db_path, weather=True, signup=True, results=True, attendance=True, images=True)
    image_lines = [
        line for n in range(14)
        for line in (f"  ❌ Output {n:02}",
                     *(f"      ↳ Reason {r} for output {n:02}: " + "x" * 40 for r in "ab"))
    ]
    cog.image_section = AsyncMock(
        return_value=["**Image output**", *image_lines, ""]
    )

    messages = await _review(cog, _interaction())

    report = _asked(cog)["report"]
    assert "**Modules**" in report[0]
    headings = ["**Signup Config**", "**Attendance Config**", "**Points Configs:**",
                "**Weather Config**", "**Image output**"]
    assert [
        message.startswith(heading) for message, heading in zip(report[1:6], headings)
    ] == [True] * 5
    assert len(report[5]) > 2000
    assert report[5] == "\n".join(["**Image output**", *image_lines])
    public = _public(messages)
    assert public.index("**Image output**") < public.index("# PRO (Tier 1)")


async def test_the_weather_deadlines_are_reviewed(db_path):
    cog = _cog(db_path, weather=True)
    messages = await _review(cog, _interaction())

    public = _public(messages)
    assert "Phase 1 deadline: 5 day(s) before race" in public
    assert "Phase 3 deadline: 2h before race" in public


async def test_the_signup_configuration_is_reviewed(db_path):
    cog = _cog(db_path, signup=True)
    messages = await _review(cog, _interaction())

    public = _public(messages)
    assert "Signup Config" in public
    assert "Channel: <#900>" in public
    assert "Time type: Time Trial" in public
    assert "Time image: Required" in public
    assert "Nationality: Not required" in public
    assert "Available slots: Sunday 20:00" in public


@pytest.mark.parametrize("channel, server, named, unsaid, mentionable", [
    pytest.param(
        None, {}, ["`/signup channel`", "`/season placements-review`"], [], True,
        id="unset",
    ),
    pytest.param(
        900, {"gone": (900,)},
        ["⛔ **The signup channel <#900> is no longer on the server.**", "`/signup channel`",
         "`/season placements-review`"],
        [], True,
        id="deleted",
    ),
    pytest.param(
        900, {"unusable": {900: ("manage_channels",)}},
        ["<#900>", "missing permissions the bot needs there: Manage Channel",
         "give the bot them", "`/season placements-review`"],
        ["`/signup channel`"], True,
        id="lacking_manage_channel",
    ),
    pytest.param(900, {"unreadable": (900,)}, None, [], True, id="unreadable"),
    pytest.param(900, {"unusable": {900: ("embed_links",)}}, None, [], True,
                 id="lacking_only_embed_links"),
    pytest.param(
        900, {"unusable": {900: ("mention_everyone",)}},
        ["<#900>",
         "missing permissions the bot needs there: Mention @everyone, @here and All Roles",
         "give the bot them or let anyone mention the base role, then run "
         "`/season placements-review` again."],
        ["`/signup channel`"], False,
        id="base_role_cannot_be_pinged",
    ),
    pytest.param(
        900, {"unusable": {900: ("send_messages", "mention_everyone")}},
        ["<#900>",
         "missing permissions the bot needs there: Send Messages, Mention @everyone, @here and "
         "All Roles.** ",
         "give the bot them (or, for Mention @everyone, @here and All Roles, let anyone mention "
         "the base role), then run `/season placements-review` again."],
        ["`/signup channel`", "give the bot them or let anyone"], False,
        id="base_role_cannot_be_pinged_nor_posted_to",
    ),
])
async def test_a_signup_channel_the_approval_would_refuse_withholds_approval(
    db_path, channel, server, named, unsaid, mentionable,
):
    """Signup is on. Its signup channel is unset, deleted from the server, or missing a
    permission the bot needs there (Manage Channel here); `/season placements-review` names it
    privately, saying what to run, and the review asked of the queue carries no Approve question,
    since the press would refuse it. An unusable channel's line says to give the bot the
    permissions and never `/signup channel`, which a confirmed season refuses unless the channel
    is gone. One the server could not be asked about (a server error) is not named, and Approve
    is offered; nor is one lacking only Embed Links, which the plain signups-open post does not
    need (#825). Where the base role (901) does not allow anyone to mention it and the bot lacks
    Mention @everyone, @here and All Roles there, the line names that permission and offers the
    two fixes as alternatives: give the bot them or let anyone mention the base role. Where the
    bot lacks Send Messages there too, letting anyone mention the role is offered for that
    permission alone, since it leaves Send Messages missing."""
    from tests.support.channel_faults import server_holding
    from tests.support.review_workflows import sign_up_signup_refusals

    cog = _cog(db_path, signup=True)
    cog.bot.signup_module_service.get_config = AsyncMock(
        return_value=SimpleNamespace(signup_channel_id=channel)
    )
    sign_up_signup_refusals(cog.bot)
    interaction = _interaction()
    interaction.guild = server_holding(**server)
    interaction.guild.get_role.return_value.mentionable = mentionable

    messages = await _review(cog, interaction)

    private = _private(messages)
    if named is None:
        assert _offered(cog)
        assert "<#900>" not in private
    else:
        assert not _offered(cog)
        for words in named:
            assert words in private, (words, private)
        for words in unsaid:
            assert words not in private, (words, private)


@pytest.mark.parametrize("signup", [
    pytest.param(True),
    False,
])
async def test_the_placements_review_does_not_repeat_the_league_s_roles(db_path, signup):
    """Confirming the configuration fixed both roles until the season ends (issue #276), so
    the configuration review reports them and this one has nothing to add."""
    cog = _cog(db_path, signup=signup)
    messages = await _review(cog, _interaction())

    public = _public(messages)
    assert "<@&901>" not in public
    assert "<@&902>" not in public


async def test_the_attendance_configuration_is_reviewed(db_path):
    cog = _cog(db_path, attendance=True)
    messages = await _review(cog, _interaction())

    public = _public(messages)
    assert "RSVP notice: 5 day(s) before race" in public
    assert "Last notice: 24h before race" in public
    assert "No-show penalty: 3 pt(s)" in public


async def test_an_unset_attendance_threshold_says_so(db_path):
    """Distinct from a threshold of nought, which would sack everybody on the first
    point — "not set" is what tells a manager nothing will happen automatically."""
    cog = _cog(db_path, attendance=True)
    messages = await _review(cog, _interaction())

    public = _public(messages)
    assert "Auto-reserve threshold: *(not set)*" in public
    assert "Auto-sack threshold: 10 pts" in public


async def test_a_season_with_no_points_attached_says_so(db_path):
    cog = _cog(db_path, results=True)
    messages = await _review(cog, _interaction())

    assert "Points Configs:** *(none attached)*" in _public(messages)


async def test_test_mode_promises_no_points_on_approval(db_path):
    """Test mode attaches Standard and Half Points when it is enabled and at no other moment
    (decided 2026-09-23). The review once promised them "on approval", which the approval of
    a test season with nothing attached no longer does."""
    cog = _cog(db_path, results=True, test_mode=True, nothing_attached=True)
    messages = await _review(cog, _interaction())

    assert "Points Configs:** *(none attached)*" in _public(messages)
    assert "auto-seeded" not in _public(messages) + _private(messages)


async def test_a_team_name_that_cannot_be_a_lineup_field_is_named(db_path):
    cog = _cog(db_path, name_problems=["'Red/Blue' contains a character no field id may"])
    messages = await _review(cog, _interaction())

    public = _public(messages)
    assert "\u274c **Team names** \u2014 these break the naming rules, and block approval:" in public
    assert "Red/Blue" in public


async def test_a_team_name_that_cannot_be_a_lineup_field_withholds_approval(db_path):
    """The review calls it blocking, and the confirmation refuses on it (#396). The team
    list is fixed by then, so the one remedy named is to cancel the season, which in
    Placements is `/season cancel`."""
    cog = _cog(db_path, name_problems=["'Red/Blue' contains a character no field id may"])
    messages = await _review(cog, _interaction())

    assert not _offered(cog)
    assert "Some team names break the naming rules." in _private(messages)
    assert "`/season cancel`" in _private(messages)
    assert "`/season abort`" not in _private(messages)


async def test_a_reserve_team_with_no_role_is_not_warned_about(db_path):
    """A Reserve team with no role means the league runs without reserves, which is its choice:
    the placements review says nothing of the missing role, nor of `/team modify team:Reserve`."""
    cog = _cog(
        db_path, teams_with_roles=[{"name": "Reserves", "full_name": "Reserves", "role_id": None, "is_reserve": True}]
    )
    messages = await _review(cog, _interaction())

    said = _public(messages) + _private(messages)
    assert "Reserve team has no role" not in said
    assert "/team modify team:Reserve" not in said


# ---------------------------------------------------------------------------
# The division blocks
# ---------------------------------------------------------------------------


async def test_a_division_gets_its_banner(db_path):
    cog = _cog(db_path)
    messages = await _review(cog, _interaction())

    assert "# PRO (Tier 1)" in _public(messages)


async def test_a_divisions_channels_are_listed(db_path):
    cog = _cog(db_path)
    messages = await _review(cog, _interaction())

    public = _public(messages)
    assert "Role: <@&555>" in public
    assert "Results channel: <#703>" in public
    assert "Verdicts channel: <#705>" in public


async def test_an_unset_channel_says_so_rather_than_being_left_out(db_path):
    """An absent line and a configured channel read the same to someone skimming. Pro has no
    verdicts channel and no lineup channel."""
    async with get_connection(db_path) as db:
        await db.execute("UPDATE division_results_config SET penalty_channel_id = NULL")
        await db.commit()
    cog = _cog(db_path, divisions=[_division(lineup_channel_id=None)])
    messages = await _review(cog, _interaction())

    public = _public(messages)
    assert "Verdicts channel: *(not configured)*" in public
    assert "Lineup channel: *(not set)*" in public


async def test_the_attendance_channels_are_listed_only_when_the_module_is_on(db_path):
    on = await _review(_cog(db_path, attendance=True), _interaction())
    off = await _review(_cog(db_path, attendance=False), _interaction())

    assert "RSVP channel: <#801>" in _public(on)
    assert "Attendance channel: *(not set)*" in _public(on)
    assert "RSVP channel" not in _public(off)


async def test_the_textual_calendar_lists_the_rounds(db_path):
    cog = _cog(db_path, rounds=[_round(1), _round(2, days_away=37)])
    messages = await _review(cog, _interaction())

    public = _public(messages)
    assert "Round 1: Normal @ Silverstone" in public
    assert "Round 2: Normal @ Silverstone" in public


async def test_a_mystery_round_is_named_as_one(db_path):
    rnd = _round(1)
    rnd.track_name = None
    cog = _cog(db_path, rounds=[rnd])
    messages = await _review(cog, _interaction())

    assert "@ Mystery" in _public(messages)


async def test_a_team_without_a_role_is_warned_about_in_its_lineup(db_path):
    """Result submission rejects drivers in a team nobody can mention."""
    cog = _cog(
        db_path,
        teams=[{"name": "Red", "full_name": "Red"}, {"name": "Ghost", "full_name": "Ghost"}],
        teams_with_roles=[
            {"name": "Red", "full_name": "Red", "role_id": 3001, "is_reserve": False},
            {"name": "Ghost", "full_name": "Ghost", "role_id": None, "is_reserve": False},
            {"name": "Reserves", "full_name": "Reserves", "role_id": 3009, "is_reserve": True},
        ],
    )
    messages = await _review(cog, _interaction())

    assert 'No role assigned:** "Ghost"' in _public(messages)


# ---------------------------------------------------------------------------
# Unassigned drivers
# ---------------------------------------------------------------------------


async def test_every_unsettled_signup_is_named_in_the_public_report(db_path):
    """Whoever reads the review sees who is still to be placed or turned down (#220)."""
    cog = _cog(db_path)
    cog.placement_confirmation_faults = AsyncMock(
        return_value=placement_faults(
            unsettled=["**Racer** — not yet placed", "**Rookie** — awaiting approval"]
        )
    )
    messages = await _review(cog, _interaction())

    public = _public(messages)
    assert "Unsettled signups" in public
    assert "**Racer** — not yet placed" in public
    assert "**Rookie** — awaiting approval" in public


async def test_no_unsettled_signup_means_no_listing(db_path):
    cog = _cog(db_path)
    messages = await _review(cog, _interaction())

    assert "Unsettled signups" not in _public(messages)


# ---------------------------------------------------------------------------
# Whether Approve is offered
# ---------------------------------------------------------------------------


async def test_a_clean_season_is_offered_for_approval(db_path):
    cog = _cog(db_path)

    await _review(cog, _interaction())

    assert _offered(cog)


async def test_a_round_already_run_withholds_approval(db_path):
    """A round in the past would have its result submission opened late, not at its start."""
    cog = _cog(db_path, rounds=[_round(1, days_away=-3)])
    messages = await _review(cog, _interaction())

    assert not _offered(cog)
    assert "Round 1 has already run" in _public(messages)
    assert "dates that have already gone by" in _private(messages)


async def test_a_season_with_no_division_withholds_approval(db_path):
    cog = _cog(db_path)
    cog.season_has_divisions = AsyncMock(return_value=False)
    messages = await _review(cog, _interaction())

    assert not _offered(cog)
    assert "This season has no divisions" in _private(messages)


async def test_an_unsettled_signup_withholds_approval_and_is_named(db_path):
    """Every signup is placed or rejected before placements are confirmed (issue #220)."""
    cog = _cog(db_path)
    cog.placement_confirmation_faults = AsyncMock(
        return_value=placement_faults(unsettled=["**Racer** — not yet placed"])
    )
    messages = await _review(cog, _interaction())

    assert not _offered(cog)
    assert "Every signup must be settled" in _private(messages)
    assert "**Racer** — not yet placed" in _public(messages)
    assert "`/driver reject`" in _private(messages)


async def test_a_division_missing_a_channel_it_posts_to_withholds_approval(db_path):
    """Every channel a division posts to is required at confirmation (issues #220, #374) —
    a module's as well as the lineup's and the calendar's, so the review withholds its button
    on what the press would refuse."""
    cog = _cog(db_path)
    cog.placement_confirmation_faults = AsyncMock(
        return_value=placement_faults(
            channels=["**Pro** has no results channel — `/results channel results`."]
        )
    )
    messages = await _review(cog, _interaction())

    assert not _offered(cog)
    assert "Every division needs every channel it posts to" in _private(messages)
    assert "**Pro** has no results channel — `/results channel results`." in _private(messages)


async def test_a_division_s_role_the_bot_cannot_give_withholds_approval(db_path):
    """Pro's role has been deleted from the server, and Am's sits above the bot's own highest
    role. The placements review tells the reviewer both privately, in one message of its own, with
    what puts each right, and offers no Approve: a driver confirmed in either would be given
    nothing [COR-CNF-054, COR-REV-028]."""
    faults = [
        "**Pro**'s role is no longer on the server \u2014 `/division amend`.",
        "**Am**'s role: <@&802> sits at or above my own highest role, so Discord will not let me "
        "grant it. Move my role above it in the server's role list, then try again.",
    ]
    cog = _cog(db_path)
    cog.placement_confirmation_faults = AsyncMock(return_value=placement_faults(roles=faults))

    messages = await _review(cog, _interaction())

    assert [text for text, private in messages if private] == [
        "\u26d4 **Every division needs a role the bot can give its drivers.**\n"
        f"- {faults[0]}\n- {faults[1]}\n"
        "Put each right, then run `/season placements-review` again."
    ]
    assert not _offered(cog)


async def test_a_missing_channel_and_a_phantom_config_are_named_together(db_path):
    """A manager with two things wrong is told both and fixes them in one pass. The
    approval's results gate once carried both faults in one refusal; the channel is judged
    with every other division channel now (#374), and the review is where both are named."""
    cog = _cog(db_path, results=True, phantoms=["Standrad"])
    cog.placement_confirmation_faults = AsyncMock(
        return_value=placement_faults(
            channels=["**Pro** has no standings channel — `/results channel standings`."]
        )
    )
    messages = await _review(cog, _interaction())

    assert not _offered(cog)
    assert "**Pro** has no standings channel" in _private(messages)
    assert "points configuration that does not exist" in _private(messages)


async def test_the_review_judges_the_channels_upon_its_own_server(db_path):
    """A channel deleted from the server is found only where the server is asked (#374)."""
    cog = _cog(db_path)
    cog.placement_confirmation_faults = AsyncMock(return_value=placement_faults())
    interaction = _interaction()

    await _review(cog, interaction)

    call = cog.placement_confirmation_faults.await_args
    assert interaction.guild in call.args or call.kwargs.get("guild") is interaction.guild


#: The review's private reply on an image fault "Inkscape is not installed on this host.", word
#: for word.
_IMAGE_REPLY = (
    "\u26d4 **The image module is not correctly configured.**\n"
    "- Inkscape is not installed on this host.\n"
    "The season is **not** offered for approval while that stands. "
    "Put it right, then run `/season placements-review` again."
)
#: The review's private reply on a season with no points configuration attached, word for word.
_NOTHING_ATTACHED_REPLY = (
    "\u26d4 **No points configuration is attached to this season.**\n"
    "Without one there is nothing to score its results by. The season is "
    "**not** offered for approval while that stands \u2014 attach one with "
    "`/results config append`, then run `/season placements-review` again."
)
#: The review's private reply on a season attached to "Standrad", which does not exist.
_PHANTOM_REPLY = (
    "\u26d4 **This season is attached to a points configuration that does not exist.**\n"
    "- **Standrad**\n"
    "Nothing of that name is in the server's points store, so there is "
    "nothing for the approval to copy. The season is **not** offered for "
    "approval while that stands \u2014 build it with `/results config add`, or "
    "drop it with `/results config detach`, then run `/season placements-review` "
    "again."
)
#: The review's private reply on the points fault "Feature Race: P2 beats P1".
_ORDERING_REPLY = (
    "\u26d4 **This season's points tables are out of order.**\n"
    "- Feature Race: P2 beats P1\n"
    "A lower position cannot be worth as much as the one above it. The "
    "season is **not** offered for approval while that stands \u2014 repair "
    "the tables with `/results config session`, then run `/season placements-review` "
    "again."
)
#: The review's private reply on team names breaking the naming rules (#741).
_NAMES_REPLY = (
    "\u26d4 **Some team names break the naming rules.** Each is "
    "named at the head of the review. The season is **not** offered for "
    "approval while that stands. The team list is fixed once the "
    "configuration is confirmed, so the season must be cancelled with "
    "`/season cancel` and configured again."
)


def _private_replies(messages) -> list[str]:
    """The review's private replies, each whole, in the order they were sent."""
    return [text for text, ephemeral in messages if ephemeral]


async def test_a_phantom_points_configuration_withholds_approval(db_path):
    """Each private reply whole, and in the order a manager reads them: the image module's, then
    the points configurations', then the team names' (#283: results' replies move into results
    with no word changed, and keep their place)."""
    cog = _cog(
        db_path, results=True, phantoms=["Standrad"], points_faults=["Feature Race: P2 beats P1"],
        images=True, image_faults=["Inkscape is not installed on this host."],
        name_problems=["'Red/Blue' contains a character no field id may"],
    )
    messages = await _review(cog, _interaction())

    assert not _offered(cog)
    assert _private_replies(messages) == [
        _IMAGE_REPLY, _PHANTOM_REPLY, _ORDERING_REPLY, _NAMES_REPLY,
    ]
    assert "Standrad" in _public(messages)


@pytest.mark.parametrize("test_mode", [
    pytest.param(False, id="a season"),
    pytest.param(True, id="a test season"),
])
async def test_a_season_with_no_points_attached_withholds_approval(db_path, test_mode):
    """The regression for #409. The approval refuses a season with nothing attached, and
    `/results config detach` stays open in Placements, so the review has to say so too. Test
    mode attaches Standard and Half Points when it is enabled and at no other moment (decided
    2026-09-23), so a test season that has had them detached is refused as any other."""
    cog = _cog(
        db_path, results=True, test_mode=test_mode, nothing_attached=True,
        images=True, image_faults=["Inkscape is not installed on this host."],
        name_problems=["'Red/Blue' contains a character no field id may"],
    )
    messages = await _review(cog, _interaction())

    assert not _offered(cog)
    assert "No points configuration attached** — this blocks approval" in _public(messages)
    # Whole, between the image module's reply and the team names' (#283).
    assert _private_replies(messages) == [_IMAGE_REPLY, _NOTHING_ATTACHED_REPLY, _NAMES_REPLY]


async def test_a_season_with_results_on_and_nothing_wrong_is_offered_for_approval(db_path):
    """The other half: a points check that refuses everything is no better than none."""
    cog = _cog(db_path, results=True)

    await _review(cog, _interaction())

    assert _offered(cog)


async def test_an_out_of_order_points_table_withholds_approval(db_path):
    cog = _cog(db_path, results=True, points_faults=["Feature Race: P2 beats P1"])
    messages = await _review(cog, _interaction())

    assert not _offered(cog)
    # Shown in the report as well, and refused on its own words, whole, never folded into the
    # image module's refusal, which would send a manager to its templates over a points table.
    assert "Points tables out of order" in _public(messages)
    assert "\nA lower position cannot be worth as much" in _public(messages)
    assert _private_replies(messages) == [_ORDERING_REPLY]


async def test_the_reasons_approval_is_withheld_are_private(db_path):
    """They are for the reviewer; the public review is what the approval later clears."""
    cog = _cog(db_path, results=True, points_faults=["P2 beats P1"])
    messages = await _review(cog, _interaction())

    assert "not** offered for approval" in _private(messages)
    assert "not** offered for approval" not in _public(messages)


async def test_points_faults_are_not_checked_with_results_off(db_path):
    """A season with the results module off has no points tables to be wrong about."""
    cog = _cog(db_path, results=False, points_faults=["P2 beats P1"])

    await _review(cog, _interaction())

    cog.points_ordering_problems.assert_not_awaited()
    assert _offered(cog)


# ---------------------------------------------------------------------------
# The image configuration (#396)
# ---------------------------------------------------------------------------
#
# The review draws the lineup and the calendar, and nothing else. Every other fault of the
# image configuration — a template of a switched-on output, the rasteriser, a per-tier colour
# — was named under "These block approval" and the button offered all the same, and two of
# them were then approved. Each is read through `_image_configuration_faults`, the helper the
# confirmation refuses on, so what withholds the button here is what refuses the press.


async def test_a_sound_image_configuration_is_offered_for_approval(db_path):
    cog = _cog(db_path, images=True)

    await _review(cog, _interaction())

    assert _offered(cog)
    cog.bot.image_drawing.template_faults.assert_awaited_once_with()


async def test_a_missing_rasteriser_withholds_approval(db_path):
    """With the lineup and the calendar off the review draws nothing, so the rasteriser
    being absent was never met by a render — and every graphic of the season would fail."""
    cog = _cog(db_path, images=True)
    cog.bot.image_drawing.rasteriser_fault.return_value = "Inkscape is not installed on this host."

    messages = await _review(cog, _interaction())

    assert not _offered(cog)
    assert "image module is not correctly configured" in _private(messages)
    assert "Inkscape is not installed on this host." in _private(messages)
    cog.bot.image_drawing.rasteriser_fault.assert_called_with()


async def test_a_broken_template_of_a_switched_on_output_withholds_approval(db_path):
    """Which templates a switched-on output draws, and so which withhold the button, is the
    image module's to say (`tests/image/test_image_drawing_review.py`); the review withholds it
    on each the module names."""
    fault = "Template **Results — race**: the template file cannot be found."
    cog = _cog(db_path, images=True)
    cog.bot.image_drawing.template_faults.return_value = [fault]

    messages = await _review(cog, _interaction())

    assert not _offered(cog)
    assert fault in _private(messages)


async def test_a_tier_colour_shortfall_withholds_approval(db_path):
    cog = _cog(db_path, images=True)
    cog.bot.image_drawing.colour_shortfall_problems.return_value = [
        "the calendar template — `accent` is not set for **Pro**"
    ]

    messages = await _review(cog, _interaction())

    assert not _offered(cog)
    assert "Tier colour: the calendar template — `accent` is not set for **Pro**" in _private(
        messages
    )


async def test_the_image_checks_are_not_read_with_the_module_off(db_path):
    """A league not drawing has no template, rasteriser or colour to be wrong about."""
    cog = _cog(db_path, images=False, image_faults=["Inkscape is not installed on this host."])

    await _review(cog, _interaction())

    cog.image_configuration_faults.assert_not_awaited()
    assert _offered(cog)


async def test_a_long_list_of_image_faults_is_sent_whole(db_path):
    """Sixteen templates each with its reason pass Discord's limit, and an over-long send
    loses the message rather than its tail."""
    faults = [f"Template **Drawing {n}**: " + "x" * 150 for n in range(16)]
    cog = _cog(db_path, images=True, image_faults=faults)

    messages = await _review(cog, _interaction())

    private = [text for text, ephemeral in messages if ephemeral]
    assert all(len(text) <= 2000 for text in private)
    assert all(fault in _private(messages) for fault in faults)


async def test_a_lineup_the_template_cannot_draw_withholds_approval(db_path):
    """The review calls it blocking, and the confirmation refuses on it (#396)."""
    problem = "division **Pro** fields 12 teams but the lineup template declares 10 blocks"
    cog = _cog(db_path, images=True, lineup_problems=[problem])

    messages = await _review(cog, _interaction())

    assert not _offered(cog)
    # Indented, as the section is divided by its indent, and so no "- " bullet (#913).
    assert f"\n  ↳ {problem}" in _public(messages)
    assert f"Lineup template: {problem}" in _private(messages)


async def test_the_review_and_the_confirmation_refuse_on_the_same_image_faults(db_path):
    """One reading for both surfaces (#396). The review withholds its button on a fault of
    the image configuration, and a press that reached the confirmation anyway — a review
    standing while the rasteriser was uninstalled, which the fingerprint cannot see — is
    refused on the same fault, read by the same helper."""
    fault = "Template **Results — race**: the drawing file is missing."
    cog = _cog(db_path, images=True, image_faults=[fault])
    interaction = _interaction()

    messages = await _review(cog, interaction)

    assert not _offered(cog)
    assert fault in _private(messages)

    # The press, upon the same season: every gate before the image module's passes.
    season_svc = cog.bot.season_service
    season_svc.validate_division_tiers = AsyncMock()
    season_svc.get_divisions = AsyncMock(return_value=[])
    # No module's window counts: a leads hook nothing is signed up to.
    cog.bot.round_leads_read = AwaitedHook()
    cog.bot.change_queue.ask = AsyncMock(return_value=None)
    interaction.followup.send.reset_mock()

    with _gates_of(cog):
        await run_workflow("approve_season", cog.bot, interaction)

    refusal = "\n".join(str(c.args[0]) for c in interaction.followup.send.await_args_list)
    assert "Season cannot be approved" in refusal
    assert fault in refusal
    assert cog.image_configuration_faults.await_count == 2
    cog.bot.change_queue.ask.assert_not_awaited()


# ---------------------------------------------------------------------------
# What the review records in the log channel (#482)
# ---------------------------------------------------------------------------


def _run_by_alex(cog, interaction):
    """Alex's run of `/season placements-review`, connected to the cog's log channel so that a
    line the command writes can be read. It reads as Discord's does: not answered until the
    command replies or defers, and answered from then on."""
    interaction.client = cog.bot
    interaction.command.qualified_name = "season placements-review"
    interaction.user.display_name = "Alex"
    answered = {"done": False}

    async def _answer(*_args, **_kwargs):
        answered["done"] = True

    interaction.response.is_done = MagicMock(side_effect=lambda: answered["done"])
    interaction.response.defer = AsyncMock(side_effect=_answer)
    interaction.response.send_message = AsyncMock(side_effect=_answer)
    return interaction


def _logged(cog) -> list[str]:
    """The lines written to the log channel, in order."""
    return [str(call.args[0]) for call in cog.bot.output_router.post_log.await_args_list]


def _a_season_being_raced(cog):
    from leaguebot.core.models.season import SeasonStage

    cog.bot.season_service.get_confirmed_season = AsyncMock(
        return_value=SimpleNamespace(id=SEASON_ID, stage=SeasonStage.ONGOING)
    )


def _no_setup(cog):
    hold_setup(cog.bot.season_service, None, divisions=False)


def _a_season_in_configuration(cog):
    from leaguebot.core.models.season import SeasonStage

    cog.bot.season_service.get_stage = AsyncMock(return_value=SeasonStage.CONFIGURATION)


@pytest.mark.parametrize(
    "arrange, reply",
    [
        pytest.param(
            _a_season_being_raced,
            "⛔ Placements can only be reviewed while the season is in placements, or "
            "mid-season while the drivers of a closed signup window are placed.",
            id="a_season_being_raced_outside_its_placements",
        ),
        pytest.param(
            _no_setup,
            "❌ There is no season being set up. `/season setup` begins one.",
            id="no_season_being_set_up",
        ),
        pytest.param(
            _a_season_in_configuration,
            "⛔ Placements can only be reviewed while the season is in placements. A season "
            "in configuration is reviewed with `/season config-review`.",
            id="a_season_still_in_configuration",
        ),
    ],
)
async def test_every_placements_review_refusal_is_recorded(db_path, arrange, reply):
    """Each refusal answers as today and writes one refusal line (#482, criterion 1)."""
    cog = _cog(db_path)
    arrange(cog)
    interaction = _run_by_alex(cog, _interaction())

    await _run_review(cog, interaction)

    interaction.response.send_message.assert_awaited_once_with(reply, ephemeral=True)
    interaction.response.defer.assert_not_awaited()
    interaction.followup.send.assert_not_awaited()
    cog.bot.change_queue.ask.assert_not_awaited()
    assert _logged(cog) == [
        f"⛔ `/season placements-review` refused for `Alex` (<@{USER_ID}>) — {reply[2:]}"
    ]


async def test_a_posted_placements_review_writes_no_line_of_its_own_and_asks_the_review_as_the_manager_s(
        db_path, monkeypatch):
    """Alex runs a clean placements review. The command builds no approve view and writes no
    line naming `/season placements-review` itself: the review's change writes the line once
    its question is posted (#482, criterion 6; `test_season_review_changes.py`). It asks the
    review of the queue with Alex's interaction, the question offered."""
    made = record_review_views(monkeypatch)
    cog = _cog(db_path)
    interaction = _run_by_alex(cog, _interaction())

    await _review(cog, interaction)

    assert made == []
    assert [line for line in _logged(cog) if "/season placements-review" in line] == []
    assert _offered(cog)


# ---------------------------------------------------------------------------
# A picture in place of a section's text (C93, C94)
# ---------------------------------------------------------------------------


def _laid_out(cog) -> list[str]:
    """The review asked of the queue as its channel will read it: the report's sections in order,
    each picture, as ``picture: <name>``, after the number of sections it follows (none where it
    says nothing of it, as the queue reads a review asked before pictures were placed)."""
    report = _asked(cog)["report"]
    pictures = _pictures(cog)
    laid_out: list[str] = []
    for count in range(len(report) + 1):
        laid_out += [f"picture: {p['name']}" for p in pictures
                     if p.get("after_sections", 0) == count]
        if count < len(report):
            laid_out.append(report[count])
    return laid_out


def _pictures_wanted(monkeypatch, cog) -> None:
    """The league's calendar and lineup pictures are switched on, as answered by the drawing the
    builder attached to *cog*'s bot."""
    cog.bot.image_drawing.calendar_wanted = AsyncMock(return_value=True)
    cog.bot.image_drawing.lineup_wanted = AsyncMock(return_value=True)


async def test_a_switched_on_calendar_and_lineup_are_asked_as_pictures_in_place_of_their_text(
        db_path, monkeypatch):
    """Where an aspect is switched on, its picture replaces the section's text rather than standing
    beside it [IMG-MOD-009] (decided 2026-08-27). With the image module on and
    Pro's calendar and lineup pictures switched on, the review asks the queue for Pro's calendar
    and then its lineup as pictures, each carrying the section's text it stands in for (posted
    only where Discord refuses the picture); the report itself carries neither text. Each is named
    as its notices are headed in the log: the calendar with season 4 and Pro, the lineup with Pro
    alone [IMG-PST-022]. Each follows Pro's configuration, the calendar
    first: with nothing found of either, both are placed straight after that section."""
    cog = _cog(db_path, images=True)
    _pictures_wanted(monkeypatch, cog)

    messages = await _review(cog, _interaction())

    pictures = _pictures(cog)
    assert [(p["kind"], p["division_id"]) for p in pictures] == [
        ("calendar", DIVISION_ID), ("lineup", DIVISION_ID),
    ]
    calendar, lineup = pictures
    assert (calendar["name"], lineup["name"]) == ("Season 4 Pro calendar", "Pro lineup")
    assert "Round 1: Normal @ Silverstone" in calendar["text"]
    assert "*(no drivers assigned)*" in lineup["text"]
    assert "Round 1: Normal @ Silverstone" not in _public(messages)
    assert "*(no drivers assigned)*" not in _public(messages)
    assert _offered(cog)
    report = _asked(cog)["report"]
    assert calendar["after_sections"] == lineup["after_sections"]
    assert report[calendar["after_sections"] - 1].startswith("\U0001f4c2 **Configuration**")


async def test_with_the_image_module_off_no_picture_is_asked_and_the_sections_are_text(db_path):
    """The league conveys the section as text, so the review posts the text exactly as it
    always did. With the image module off, the review asks the queue for no picture, and its
    report carries Pro's calendar and lineup as text."""
    cog = _cog(db_path)

    messages = await _review(cog, _interaction())

    assert _pictures(cog) == []
    assert "Round 1: Normal @ Silverstone" in _public(messages)
    assert "*(no drivers assigned)*" in _public(messages)


async def test_a_lineup_shown_as_a_picture_still_warns_of_a_team_without_a_role(
        db_path, monkeypatch):
    """A finding the picture cannot show is posted either way. Pro's team Ghost has no role and
    its lineup is a picture: the report the review asks of the queue still warns that Ghost has
    no role, in the section placed straight after the lineup. #702: the picture's stand-in text,
    shown where the picture is refused or cannot be drawn, leaves the warning out, so it is not
    shown twice."""
    cog = _cog(
        db_path,
        images=True,
        teams=[{"name": "Red", "full_name": "Red"}, {"name": "Ghost", "full_name": "Ghost"}],
        teams_with_roles=[
            {"name": "Red", "full_name": "Red", "role_id": 3001, "is_reserve": False},
            {"name": "Ghost", "full_name": "Ghost", "role_id": None, "is_reserve": False},
            {"name": "Reserves", "full_name": "Reserves", "role_id": 3009, "is_reserve": True},
        ],
    )
    _pictures_wanted(monkeypatch, cog)

    messages = await _review(cog, _interaction())

    [lineup] = [p for p in _pictures(cog) if p["kind"] == "lineup"]
    assert 'No role assigned:** "Ghost"' in _public(messages)
    assert 'No role assigned:** "Ghost"' in _asked(cog)["report"][lineup["after_sections"]]
    assert "No role assigned" not in lineup["text"]
    assert "**Teams:** Red, Ghost" in lineup["text"]


async def test_a_calendar_shown_as_a_picture_still_names_a_round_gone_by(db_path, monkeypatch):
    """#181: a calendar picture is drawn from the very rounds that are wrong and says nothing of
    which have gone by, so the finding is posted whichever form the calendar takes. Pro's round 1
    was three days ago and its calendar is a picture: the report the review asks of the queue
    still says round 1 has already run, in the section placed straight after the calendar, and
    the question is not offered."""
    cog = _cog(db_path, images=True, rounds=[_round(1, days_away=-3)])
    _pictures_wanted(monkeypatch, cog)

    messages = await _review(cog, _interaction())

    [calendar] = [p for p in _pictures(cog) if p["kind"] == "calendar"]
    assert "Round 1 has already run" in _public(messages)
    assert "Round 1 has already run" in _asked(cog)["report"][calendar["after_sections"]]
    assert not _offered(cog)


async def test_each_division_s_pictures_follow_its_own_configuration(db_path, monkeypatch):
    """Season 4 has two divisions, Pro (tier 1) and Am (tier 2), each with round 1 three days ago
    and the team Ghost, which has no role; the calendar and lineup pictures are switched on. The
    review asked of the queue reads, division by division: Pro's banner, its configuration, its
    calendar picture, its date fault, its lineup picture and its warning that Ghost has no role;
    then the same for Am."""
    cog = _cog(
        db_path,
        images=True,
        divisions=[
            _division(),
            _division(id=DIVISION_ID + 1, name="Am", tier=2, mention_role_id=556,
                      calendar_channel_id=711, lineup_channel_id=712),
        ],
        rounds=[_round(1, days_away=-3)],
        teams=[{"name": "Red", "full_name": "Red"}, {"name": "Ghost", "full_name": "Ghost"}],
        teams_with_roles=[
            {"name": "Red", "full_name": "Red", "role_id": 3001, "is_reserve": False},
            {"name": "Ghost", "full_name": "Ghost", "role_id": None, "is_reserve": False},
            {"name": "Reserves", "full_name": "Reserves", "role_id": 3009, "is_reserve": True},
        ],
    )
    _pictures_wanted(monkeypatch, cog)

    await _review(cog, _interaction())

    def _named(entry: str) -> str:
        for mark, name in (("# PRO (Tier 1)", "Pro banner"), ("# AM (Tier 2)", "Am banner"),
                           ("has already run", "date fault"), ("No role assigned", "role warning")):
            if mark in entry:
                return name
        if entry.startswith("\U0001f4c2 **Configuration**"):
            return "configuration"
        return entry if entry.startswith("picture: ") else "another section"

    named = [_named(entry) for entry in _laid_out(cog)]
    start = named.index("Pro banner")
    assert named[start:start + 12] == [
        "Pro banner", "configuration", "picture: Season 4 Pro calendar", "date fault",
        "picture: Pro lineup", "role warning",
        "Am banner", "configuration", "picture: Season 4 Am calendar", "date fault",
        "picture: Am lineup", "role warning",
    ]


async def test_the_question_asked_says_who_may_answer(db_path):
    """Public, so a reviewer who cannot approve can put the question to someone who can; so it
    says who may answer, and for how long. A clean season's review asks a question naming the
    reviewer (<@77>) and a league admin, open to them for the next 5 minutes. A server
    administrator holding no league admin role is refused, so the question never invites one."""
    cog = _cog(db_path)

    await _review(cog, _interaction())

    question = _asked(cog)["question"]
    assert f"<@{USER_ID}>" in question
    assert "league admin" in question
    assert "administrator" not in question
    assert "for the next 5 minutes" in question


class _NotLookedUp:
    """A module service the review must not reach: any use of it fails the test."""

    def __init__(self, name: str) -> None:
        self._name = name

    def __getattr__(self, attribute: str):
        raise AssertionError(f"the review looked up {self._name}.{attribute} on the bot")


async def test_the_review_reaches_each_module_through_its_section_alone(db_path):
    """Signup and attendance on, their services stubbed as the builder signs their sections up,
    then taken off the bot: the review still reports the signup channel among the modules, the
    signup and attendance configurations, and each division's RSVP and attendance channels, in
    today's words, after its verdicts channel and before its weather channel."""
    cog = _cog(db_path, signup=True, attendance=True)
    cog.bot.signup_module_service = _NotLookedUp("signup_module_service")
    cog.bot.attendance_service = _NotLookedUp("attendance_service")

    public = _public(await _review(cog, _interaction()))

    assert (
        "  Signup: ✅ Enabled — fixed for the season once the configuration is confirmed"
        " | Channel: <#900>"
    ) in public
    assert "**Signup Config**" in public
    assert "- Available slots: Sunday 20:00" in public
    assert "**Attendance Config**" in public
    assert "- Auto-sack threshold: 10 pts" in public
    assert (
        "  Verdicts channel: <#705>\n  RSVP channel: <#801>\n  Attendance channel: *(not set)*\n"
        "  Weather channel:"
    ) in public


async def test_the_review_judges_its_calendar_on_the_queue_s_clock(db_path):
    """A round three days ahead by the host's clock, and the queue's clock five days ahead of
    the host's: the round has gone by on the queue's clock, so the review says the calendar
    holds dates already gone by and withholds Approve."""
    cog = _cog(db_path, rounds=[_round(days_away=3)])
    cog.bot.change_queue.now = MagicMock(
        return_value=datetime.now(timezone.utc) + timedelta(days=5)
    )

    messages = await _review(cog, _interaction())

    assert "calendar holds dates that have already gone by" in _private(messages)
    assert not _offered(cog)
