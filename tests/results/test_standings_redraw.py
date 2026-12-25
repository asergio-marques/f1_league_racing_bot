"""The latest standings posted again when a round, a division or a season is cancelled (#814),
and the opening classification where no round has been raced yet (#930).

The league is `review_league`'s: division 11 (Pro) of season 1, being raced, its round 3 at
Silverstone final with Lewis winning its Feature Race on 25 points, round 3's standings standing in
the standings channel 701 as message 8801, results switched on and pictures off. Round 4 (id 22) is
still to run. Results plans the repost inside the cancellation's save (`redraw_on`, signed up to
core's `cancellation_notices` after its notes) and runs it as a job of its own (`redraw_steps`,
signed up to core's `cancellation_steps`): the latest raced round's standings, posted anew, the old
messages deleted after by jobs that name themselves to core. Where no round is raced and the opening
classification stands (`_opening_standing`), that is what is posted again, by a job of its own.
"""
from __future__ import annotations

import dataclasses
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

from leaguebot.core.models.cancellation import SCOPE_DIVISION, SCOPE_ROUND, SCOPE_SEASON
from leaguebot.framework.db.database import get_connection
from tests.results.test_review_posting import _pictures_are_due
from tests.support.change_queue import http_error, in_a_job
from tests.support.review_league import (
    AMEND_CHANNEL,
    DIVISION_ID,
    LATER_ROUND_ID,
    LEWIS_PROFILE,
    MAX_PROFILE,
    NOW,
    OLD_STANDINGS,
    ROUND_ID,
    SEASON_ID,
    STANDINGS_CHANNEL,
    ReviewLeague,
    review_league,
)
from tests.support.switches import answer_switch

#: Round 4's old standings, standing where a test posts them.
OLD_LATER_STANDINGS = 8811
#: The opening classification's two pictures, drivers' then constructors', where a test posts them.
OLD_OPENING = (8820, 8821)
#: Why each test of the opening classification's repost fails until it is built.
OPENING_NOT_REPOSTED = "#930: a cancellation does not post the opening classification again yet"
#: The drivers' table of an opening classification posted as text.
OPENING_TEXT = "**Driver Standings**\n1. <@101> — **0 pts**\n2. <@102> — **0 pts**"
#: Where the image module's drawing of the standings pictures is reached.
DRAW_STANDINGS = "leaguebot.image.services.render.image_drawing.ImageDrawing.draw_standings"


async def _league(tmp_path: Any) -> ReviewLeague:
    """`review_league`'s league with round 3 final, round 4 still to run, and results switched
    on."""
    league = await review_league(tmp_path, round_status="FINAL")
    await _write(league, "UPDATE rounds SET status = 'NOT_RUN' WHERE id = ?", LATER_ROUND_ID)
    await _write(league, "INSERT OR REPLACE INTO results_module_config (id, module_enabled) "
                         "VALUES (1, 1)")
    answer_switch(league.bot.module_service, "results", True)
    return league


async def _write(league: ReviewLeague, sql: str, *args: Any) -> None:
    async with get_connection(league.db_path) as db:
        await db.execute(sql, args)
        await db.commit()


async def _nothing_raced(league: ReviewLeague) -> None:
    """No round of Pro is raced: round 3 is yet to run like round 4, with no results and no
    standings, posted or stored. Lewis and Max hold Pro's two seats, in Team 3001."""
    for table in ("race_session_results", "session_results", "round_standings_posts",
                  "driver_standings_snapshots"):
        await _write(league, f"DELETE FROM {table}")  # noqa: S608
    await _write(league, "UPDATE rounds SET status = 'NOT_RUN' WHERE id = ?", ROUND_ID)
    for seat, profile in enumerate((LEWIS_PROFILE, MAX_PROFILE), start=1):
        await _write(league, "INSERT INTO team_seats (team_instance_id, seat_number, "
                             "driver_profile_id) VALUES (3001, ?, ?)", seat, profile)


async def _opening_standing(
    league: ReviewLeague, *, channel_id: int = STANDINGS_CHANNEL, replaced: bool = False
) -> None:
    """Pro's opening classification stands in *channel_id* as the two pictures `OLD_OPENING`, each
    recorded; or, with *replaced*, was taken down by a later standings post under "only the
    latest", which leaves its record with no message in it."""
    drivers, constructors = (None, None) if replaced else OLD_OPENING
    posted_in = None if replaced else channel_id
    await _write(
        league, "INSERT INTO classification_posts (division_id, occasion, standings_message_id, "
                "constructor_standings_message_id, standings_message_ids, "
                "constructor_standings_message_ids, standings_message_channel_id, "
                "constructor_standings_message_channel_id) "
                "VALUES (?, 'SEASON_OPENING', ?, ?, ?, ?, ?, ?)",
        DIVISION_ID, drivers, constructors, drivers and f"[{drivers}]",
        constructors and f"[{constructors}]", posted_in, posted_in,
    )
    if not replaced:
        for message_id in OLD_OPENING:
            league.channel(channel_id).seed(message_id, "opening classification")


async def _opening_recorded(league: ReviewLeague) -> tuple[Any, ...]:
    """What is recorded of Pro's opening classification: the drivers' message and the channel it is
    in, then the constructors'."""
    async with get_connection(league.db_path) as db:
        row = await (await db.execute(
            "SELECT standings_message_id, standings_message_channel_id, "
            "constructor_standings_message_id, constructor_standings_message_channel_id "
            "FROM classification_posts WHERE division_id = ? AND occasion = 'SEASON_OPENING'",
            (DIVISION_ID,),
        )).fetchone()
    return tuple(row)


def _target(scope: str) -> dict[str, Any]:
    """What core hands a subscriber of the division told: Pro, and for a round's cancellation round
    4, the round called off."""
    target: dict[str, Any] = {
        "division_id": DIVISION_ID, "division_name": "Pro", "season_id": SEASON_ID,
    }
    if scope == SCOPE_ROUND:
        target.update(round_id=LATER_ROUND_ID, round_number=4, track_name="Spa")
    return target


async def _planned(league: ReviewLeague, scope: str = SCOPE_ROUND) -> Any:
    """What results hands back for Pro when the cancellation of *scope* is saved."""
    from leaguebot.results.services.publishing.standings_redraw import redraw_on

    async with get_connection(league.db_path) as db:
        return await redraw_on(db, scope, _target(scope), now=NOW)


def _steps(league: ReviewLeague) -> dict[str, Any]:
    from leaguebot.image.services.render.image_drawing import as_image_drawing
    from leaguebot.results.services.publishing.standings_redraw import redraw_steps

    return redraw_steps(
        drawing=as_image_drawing(league.bot.image_drawing), modules=league.bot.module_service,
        driver_names_read=league.bot.driver_names_read,
    )


def _ctx(league: ReviewLeague, payload: dict[str, Any]) -> Any:
    from datetime import datetime, timezone

    from leaguebot.framework.services.queue.change_types import StepContext

    return StepContext(
        bot=league.bot, db_path=league.db_path, change_id=1, kind="season.round.cancel",
        payload={"division_name": "Pro", "round_number": 4}, what="`/round cancel`",
        actor_id=None, actor_name=None, named="Admin", steps=(),
        now=datetime(2026, 10, 1, 12, tzinfo=timezone.utc),
        step_name="redraw_standings", step_payload=payload,
    )


async def _run(league: ReviewLeague) -> Any:
    """Plan the repost for a round's cancellation, run its job and save what it posted, as the
    queue does; gives the job's result."""
    [planned] = (await _planned(league)).after_with_division
    step = _steps(league)[planned.name]
    ctx = _ctx(league, planned.payload)
    with in_a_job():
        result = await step.run(ctx)
    async with get_connection(league.db_path) as db:
        await step.record(db, ctx, result)
        await db.commit()
    return result


async def _standings_posted(league: ReviewLeague) -> dict[int, Any]:
    """Each round's recorded standings message, by round id."""
    async with get_connection(league.db_path) as db:
        rows = await (await db.execute(
            "SELECT round_id, standings_message_id FROM round_standings_posts "
            "WHERE division_id = ?", (DIVISION_ID,),
        )).fetchall()
    return {int(r["round_id"]): r["standings_message_id"] for r in rows}


@pytest.mark.parametrize("scope", [SCOPE_ROUND, SCOPE_DIVISION, SCOPE_SEASON])
async def test_each_scope_plans_the_latest_raced_round_s_standings_again(tmp_path, scope):
    """Round 3 is Pro's latest raced round and its standings are posted. When round 4, Pro or
    the season is cancelled, results hands back one job, after the notes, planned before
    nothing: round 3's standings posted again afresh under the label "Final Results", named
    to core as Pro's standings."""
    league = await _league(tmp_path)

    planned = await _planned(league, scope)

    assert planned.steps == ()
    [step] = planned.after_with_division
    assert step.name == "redraw_standings"
    assert {key: step.payload.get(key) for key in (
        "round_id", "round_number", "label", "fresh", "division_name", "picture_target",
    )} == {
        "round_id": ROUND_ID, "round_number": 3, "label": "Final Results", "fresh": True,
        "division_name": "Pro", "picture_target": "standings",
    }


@pytest.mark.parametrize("scope, stage", [
    pytest.param(SCOPE_ROUND, None, id="round"),
    pytest.param(SCOPE_DIVISION, None, id="division"),
    pytest.param(SCOPE_SEASON, None, id="season"),
    pytest.param(SCOPE_ROUND, "PENDING_COMPLETION", id="round, pending completion"),
])
@pytest.mark.xfail(strict=True, reason=OPENING_NOT_REPOSTED)
async def test_each_scope_plans_the_opening_classification_again_where_no_round_is_raced(
    tmp_path, scope, stage,
):
    """No round of Pro is raced and its opening classification stands. When round 4, Pro or the
    season is cancelled, or round 4 with the season pending completion, results hands back one
    job, after the notes: Pro's opening classification posted again, named to core as Pro's
    standings. Whatever is cancelled and whatever the season's stage, what a league admin who
    discards it is told is that the earlier post stands, no command posting an opening
    classification again."""
    league = await _league(tmp_path)
    await _nothing_raced(league)
    await _opening_standing(league)
    if stage is not None:
        await _write(league, "UPDATE seasons SET stage = ?", stage)

    planned = await _planned(league, scope)

    assert planned.steps == ()
    [step] = planned.after_with_division
    assert (step.name, step.payload) == ("redraw_opening_standings", {
        "division_id": DIVISION_ID, "division_name": "Pro", "picture_target": "standings",
        "redo": "the earlier post stands", "earlier_post_stands": True,
    })


@pytest.mark.parametrize("raced, opening, channel_set", [
    pytest.param(True, None, True, id="raced, its standings never posted"),
    pytest.param(True, "standing", True,
                 id="raced, its standings never posted, the opening standing"),
    pytest.param(True, None, False, id="raced, no standings channel"),
    pytest.param(False, None, True, id="none raced, no opening recorded"),
    pytest.param(False, "replaced", True, id="none raced, the opening replaced"),
    pytest.param(False, "standing", False, id="none raced, no standings channel"),
])
async def test_nothing_is_reposted_where_no_round_has_standings_posted(
    tmp_path, raced, opening, channel_set,
):
    """Pro's round 4 is cancelled, and results hands back nothing in each of these: round 3 is
    raced and its standings were never posted, whether or not the opening classification still
    stands; round 3 is raced and its standings posted, but Pro has no standings channel; no round
    is raced and no opening classification is recorded, or the one recorded was replaced under
    "only the latest", so that its record names no message; or no round is raced and the opening
    classification stands, but Pro has no standings channel."""
    league = await _league(tmp_path)
    if not raced:
        await _nothing_raced(league)
    elif channel_set:
        await _write(league, "DELETE FROM round_standings_posts")
    if opening is not None:
        await _opening_standing(league, replaced=opening == "replaced")
    if not channel_set:
        await _write(league, "UPDATE division_results_config SET standings_channel_id = NULL")

    planned = await _planned(league)

    assert planned.steps == () and planned.after_with_division == ()


@pytest.mark.parametrize("stage, scope, redo, stands", [
    pytest.param(None, SCOPE_ROUND, "run `/results standings sync`", False, id="raced"),
    pytest.param("PENDING_COMPLETION", SCOPE_ROUND,
                 "re-run the round's amendment with `/results rounds amend`", False,
                 id="pending completion"),
    pytest.param(None, SCOPE_SEASON, "the earlier post stands", True, id="season cancellation"),
])
async def test_the_redo_named_follows_the_season_s_stage(tmp_path, stage, scope, redo, stands):
    """The repost carries what a league admin is told redoes it if it is discarded: the standings
    sync while the season is being raced, re-running the round's amendment once it is pending
    completion, and under the season's own cancellation, that the earlier post stands. Under the
    season's cancellation alone it also carries the flag `earlier_post_stands`, which tells core
    that the remedy is that the earlier post stands, so that a part left standing is to be deleted
    by hand with no "first"."""
    league = await _league(tmp_path)
    if stage is not None:
        await _write(league, "UPDATE seasons SET stage = ?", stage)

    [step] = (await _planned(league, scope)).after_with_division

    assert step.payload["redo"] == redo
    assert bool(step.payload.get("earlier_post_stands")) is stands


@pytest.mark.parametrize("opening, results_on, due", [
    pytest.param(False, True, True, id="results on, pictures off"),
    pytest.param(False, False, False, id="results off"),
    pytest.param(True, True, True, id="the opening classification, results on, pictures off",
                 marks=pytest.mark.xfail(strict=True, reason=OPENING_NOT_REPOSTED)),
    pytest.param(True, False, False, id="the opening classification, results off",
                 marks=pytest.mark.xfail(strict=True, reason=OPENING_NOT_REPOSTED)),
])
async def test_the_repost_drops_itself_only_where_results_is_off(
    tmp_path, opening, results_on, due,
):
    """Pro's repost is planned, round 3's standings or, where no round is raced, the opening
    classification; then results is switched off, or left on with pictures off, before the queue
    reaches it. It is still due while results is on, pictures or not, and drops itself once
    results is off."""
    league = await _league(tmp_path)
    if opening:
        await _nothing_raced(league)
        await _opening_standing(league)
    [planned] = (await _planned(league)).after_with_division
    answer_switch(league.bot.module_service, "results", results_on)

    step = _steps(league)[planned.name]

    assert await step.still_due(_ctx(league, planned.payload)) is due


async def test_with_pictures_off_the_standings_are_posted_again_as_text(tmp_path):
    """Pictures are off. The repost runs: round 3's standings are posted in the standings channel
    as text, its drivers' table with Lewis (101) on 25 points, with no file attached."""
    league = await _league(tmp_path)
    before = set(league.channel(STANDINGS_CHANNEL).messages)

    await _run(league)

    channel = league.channel(STANDINGS_CHANNEL)
    new = [mid for mid in league.sent_to(STANDINGS_CHANNEL) if mid not in before]
    assert new
    text = "\n".join(channel.messages[mid].content for mid in new)
    assert "**Driver Standings**\n1. <@101> — **25 pts**" in text
    for call in channel.send.await_args_list:
        assert not call.kwargs.get("file") and not call.kwargs.get("files")


async def test_the_repost_posts_anew_and_deletes_the_old_messages(tmp_path):
    """The repost runs. Round 3's old standings (8801) are not edited: the standings are posted as
    a new message, recorded as round 3's, and 8801 is deleted after by a job of its own whose
    payload names it to core as Pro's old standings."""
    league = await _league(tmp_path)

    result = await _run(league)

    assert ("edit", STANDINGS_CHANNEL, OLD_STANDINGS) not in league.events
    [new] = league.sent_to(STANDINGS_CHANNEL)
    assert (await _standings_posted(league))[ROUND_ID] == new
    assert [(step.name, step.payload) for step in result.then] == [("delete_message", {
        "channel_id": STANDINGS_CHANNEL, "message_ids": [OLD_STANDINGS],
        "what": "round 3's standings", "kind": "standing",
        "division_name": "Pro", "deletion_target": "the old standings",
    })]


@pytest.mark.parametrize("posted_in", [
    pytest.param(STANDINGS_CHANNEL, id="in the standings channel"),
    pytest.param(AMEND_CHANNEL, id="in the channel Pro had before"),
])
@pytest.mark.xfail(strict=True, reason=OPENING_NOT_REPOSTED)
async def test_the_opening_repost_posts_anew_and_deletes_the_old_pictures(tmp_path, posted_in):
    """Pictures are on and no round of Pro is raced. Its opening classification stands as two
    pictures, drivers' (8820) and constructors' (8821), in Pro's standings channel, or in the
    channel that was its standings channel before it was changed. The repost runs: both pictures
    are posted in the standings channel and recorded as Pro's opening classification, while the
    old ones still stand. One job after deletes both old pictures from the channel they were posted
    in, named to core as Pro's old standings."""
    league = await _league(tmp_path)
    await _nothing_raced(league)
    await _opening_standing(league, channel_id=posted_in)
    answer_switch(league.bot.module_service, "images", True)

    with _pictures_are_due("standings"), patch(
        DRAW_STANDINGS, new=AsyncMock(return_value=_both_drawn()),
    ):
        result = await _run(league)

    [drivers, constructors] = league.sent_to(STANDINGS_CHANNEL)
    assert await _opening_recorded(league) == (
        drivers, STANDINGS_CHANNEL, constructors, STANDINGS_CHANNEL,
    )
    assert set(OLD_OPENING) <= set(league.channel(posted_in).messages)
    _deletes_the_old_opening(result, posted_in)


def _deletes_the_old_opening(result: Any, channel_id: int) -> None:
    """The one job *result* hands back deletes both old opening pictures from *channel_id*, named
    to core as Pro's old standings."""
    [step] = result.then
    assert step.name == "delete_message"
    assert sorted(step.payload["message_ids"]) == sorted(OLD_OPENING)
    assert {key: step.payload[key] for key in (
        "channel_id", "division_name", "deletion_target",
    )} == {
        "channel_id": channel_id, "division_name": "Pro", "deletion_target": "the old standings",
    }


@pytest.mark.xfail(strict=True, reason=OPENING_NOT_REPOSTED)
async def test_an_opening_reposted_as_one_text_replaces_both_old_pictures(tmp_path):
    """Pictures are off and no round of Pro is raced; its opening classification stands as two
    pictures. The repost runs: one message goes to the standings channel, with no file, headed
    "Opening Classification", Lewis (101) and Max (102) on 0 points. It is recorded as the drivers'
    message, the constructors' record is cleared, so that nothing later reaches for a deleted
    message, and one job after deletes both old pictures."""
    league = await _league(tmp_path)
    await _nothing_raced(league)
    await _opening_standing(league)

    result = await _run(league)

    [new] = league.sent_to(STANDINGS_CHANNEL)
    channel = league.channel(STANDINGS_CHANNEL)
    text = channel.messages[new].content
    assert "Opening Classification" in text.splitlines()[0]
    assert OPENING_TEXT in text
    [call] = channel.send.await_args_list
    assert not call.kwargs.get("file") and not call.kwargs.get("files")
    assert await _opening_recorded(league) == (new, STANDINGS_CHANNEL, None, None)
    _deletes_the_old_opening(result, STANDINGS_CHANNEL)


@pytest.mark.xfail(strict=True, reason=OPENING_NOT_REPOSTED)
async def test_an_opening_repost_with_nobody_seated_leaves_the_old_one_standing(tmp_path):
    """No round of Pro is raced, its opening classification stands, and every driver has since left
    their seat. The repost runs: nothing is posted and no deletion follows, so the old opening
    classification stays up and stays recorded."""
    league = await _league(tmp_path)
    await _nothing_raced(league)
    await _opening_standing(league)
    await _write(league, "UPDATE team_seats SET driver_profile_id = NULL")

    result = await _run(league)

    assert league.sent_to(STANDINGS_CHANNEL) == []
    assert result.then == ()
    assert await _opening_recorded(league) == (
        OLD_OPENING[0], STANDINGS_CHANNEL, OLD_OPENING[1], STANDINGS_CHANNEL,
    )


async def test_under_only_the_latest_the_repost_is_the_one_standings_post(tmp_path):
    """The league keeps only the latest round's standings. Round 4 is raced too, Lewis winning it,
    its standings standing as message 8811 beside round 3's 8801. When the repost runs it posts
    round 4's standings, deletes both 8811 and 8801 after by one job, named to core as Pro's old
    standings, and forgets round 3's, so the new post is the one standings post recorded."""
    from leaguebot.results.models.standings_kept import StandingsKept
    from leaguebot.results.services.publishing.results_post_service import (
        set_standings_message_id_on,
    )
    from leaguebot.results.services.standings.standings_settings import set_standings_kept_on
    from tests.support.review_league import LEWIS, LEWIS_PROFILE, MAX, MAX_PROFILE

    league = await _league(tmp_path)
    async with get_connection(league.db_path) as db:
        await set_standings_kept_on(db, StandingsKept.LATEST)
        session = await db.execute(
            "INSERT INTO session_results (round_id, division_id, session_type, status, "
            "config_name) VALUES (?, ?, 'FEATURE_RACE', 'ACTIVE', 'Standard')",
            (LATER_ROUND_ID, DIVISION_ID),
        )
        for position, (profile, driver, points) in enumerate(
            ((LEWIS_PROFILE, LEWIS, 25), (MAX_PROFILE, MAX, 18)), start=1,
        ):
            await db.execute(
                "INSERT INTO race_session_results (session_result_id, driver_user_id, "
                "team_instance_id, finishing_position, outcome, base_time_ms, points_awarded, "
                "driver_profile_id) VALUES (?, ?, 3001, ?, 'CLASSIFIED', ?, ?, ?)",
                (session.lastrowid, driver, position, 3_600_000 + position * 1000, points,
                 profile),
            )
        await set_standings_message_id_on(
            db, DIVISION_ID, LATER_ROUND_ID, OLD_LATER_STANDINGS,
            message_ids=f"[{OLD_LATER_STANDINGS}]",
        )
        await db.execute("UPDATE rounds SET status = 'FINAL' WHERE id = ?", (LATER_ROUND_ID,))
        await db.commit()
    league.channel(STANDINGS_CHANNEL).seed(OLD_LATER_STANDINGS, "round 4 standings")

    result = await _run(league)

    [step] = result.then
    assert step.name == "delete_message"
    assert set(step.payload["message_ids"]) == {OLD_LATER_STANDINGS, OLD_STANDINGS}
    assert (step.payload["division_name"], step.payload["deletion_target"]) == (
        "Pro", "the old standings",
    )
    [new] = league.sent_to(STANDINGS_CHANNEL)
    assert {rid: mid for rid, mid in (await _standings_posted(league)).items() if mid} == {
        LATER_ROUND_ID: new,
    }


#: What a standings repost posted as text during a season's cancellation says puts it right,
#: whatever kept the picture from posting: no command posts it again once the season is cancelled.
NOTHING_PUTS_IT_RIGHT = (
    "nothing does; no command posts the picture again now the season is cancelled, and the text "
    "standings stand"
)


@pytest.mark.parametrize("opening", [
    pytest.param(False, id="the latest standings"),
    pytest.param(True, id="the opening classification",
                 marks=pytest.mark.xfail(strict=True, reason=OPENING_NOT_REPOSTED)),
])
@pytest.mark.parametrize("fault", [
    "the bot's fault", "the league's template", "Inkscape not installed", "Discord refused it",
    "Inkscape not installed and the text refused once",
    "the bot's fault and the text refused once",
])
async def test_under_a_season_s_cancellation_standings_posted_as_text_name_no_command(
    tmp_path, fault, opening,
):
    """Pictures are on and season 1 is being cancelled with `/season cancel`. Pro's standings
    repost runs, of round 3's standings or, where no round is raced, of the opening
    classification, and its pictures are not posted: the drawing fails inside the bot, the league's
    standings template refuses what it is given, Inkscape is not installed on the host, or the
    pictures are drawn and Discord refuses each upload. Where the text is refused once too, after
    a fault of the bot or for want of Inkscape, the job stops and is retried. The standings are
    posted as text.
    At least one of the job's lines says what puts it right, and on every such line the words
    after "to put it right:" are the same, whatever the fault: "nothing does; no command posts
    the picture again now the season is cancelled, and the text standings stand". So no remedy
    says where the fault lies or names a sync command or an amendment, both of which a cancelled
    season refuses; the rest of each line, which may say what went wrong, is not checked."""
    from leaguebot.core.models.fault_source import FaultSource, FaultWords
    from leaguebot.framework.models.change import StepFailedOnDiscord
    from leaguebot.image.models.standings_drawing import StandingsDataError
    from leaguebot.image.services.aspects.image_standings_post import StandingsDrawn
    from leaguebot.image.services.aspects.image_standings_post import fault as fault_line

    league = await _league(tmp_path)
    if opening:
        await _nothing_raced(league)
        await _opening_standing(league)
    answer_switch(league.bot.module_service, "images", True)
    [planned] = (await _planned(league, SCOPE_SEASON)).after_with_division
    step = _steps(league)[planned.name]
    ctx = dataclasses.replace(
        _ctx(league, planned.payload), kind="season.cancel", what="`/season cancel`",
    )
    drawn: Any
    if fault.startswith("the bot's fault"):
        drawn = AsyncMock(side_effect=OSError("the drawn picture cannot be opened"))
    elif fault == "the league's template":
        drawn = AsyncMock(side_effect=StandingsDataError("the template has no row for Lewis"))
    elif fault.startswith("Inkscape not installed"):
        drawn = AsyncMock(return_value=StandingsDrawn(applicable=True, lines=(FaultWords(
            fault_line("drivers", "Inkscape is not installed on this host."), FaultSource.HOST,
        ),)))
    else:
        drawn = AsyncMock(return_value=_both_drawn())
        league.channel(STANDINGS_CHANNEL).fail_when = (
            lambda _content, kwargs: kwargs.get("file") is not None
        )

    channel = league.channel(STANDINGS_CHANNEL)
    with _pictures_are_due("standings"), patch(DRAW_STANDINGS, new=drawn), in_a_job():
        if fault.endswith("the text refused once"):
            channel.send_fails = http_error(text="Discord is down")
            with pytest.raises(StepFailedOnDiscord) as stopped:
                await step.run(ctx)
            channel.send_fails = None
            ctx = dataclasses.replace(ctx, tries=1, kept=stopped.value.result)
        result = await step.run(ctx)

    put_right = [line.lower().split("to put it right:", 1)[1].strip()
                 for line in result.lines if "to put it right:" in line.lower()]
    assert put_right, result.lines
    assert set(put_right) == {NOTHING_PUTS_IT_RIGHT}, result.lines
    assert league.sent_to(STANDINGS_CHANNEL), "the text standings were posted"


def _both_drawn() -> Any:
    """What the image module hands back where both standings pictures are drawn."""
    import io

    import discord

    from leaguebot.image.services.aspects.image_standings_post import StandingsDrawn

    return StandingsDrawn(
        applicable=True,
        drivers=discord.File(io.BytesIO(b"\x89PNG"), filename="drivers.png"),
        constructors=discord.File(io.BytesIO(b"\x89PNG"), filename="constructors.png"),
    )


@pytest.mark.parametrize("opening, standing, table", [
    pytest.param(False, (OLD_STANDINGS,), "**Driver Standings**\n1. <@101> — **25 pts**",
                 id="the latest standings"),
    pytest.param(True, OLD_OPENING, OPENING_TEXT, id="the opening classification",
                 marks=pytest.mark.xfail(strict=True, reason=OPENING_NOT_REPOSTED)),
])
async def test_a_repost_discord_refuses_stops_and_is_posted_as_text_on_retry(
    tmp_path, opening, standing, table,
):
    """Pictures are on and both standings pictures are drawn. Pro's standings repost runs, of round
    3's standings or, where no round is raced, of the opening classification, and Discord refuses
    every send to the standings channel: the job stops on Discord, and the old post (8801, or the
    opening's two pictures) still stands. Once the channel takes posts again, Retry posts the
    standings as text with no file attached: round 3's with Lewis (101) on 25 points, or the
    opening's with Lewis and Max on 0."""
    from leaguebot.framework.models.change import StepFailedOnDiscord

    league = await _league(tmp_path)
    if opening:
        await _nothing_raced(league)
        await _opening_standing(league)
    answer_switch(league.bot.module_service, "images", True)
    [planned] = (await _planned(league)).after_with_division
    step = _steps(league)[planned.name]
    ctx = _ctx(league, planned.payload)
    channel = league.channel(STANDINGS_CHANNEL)
    channel.send_fails = http_error(text="Discord is down")

    with _pictures_are_due("standings"), patch(
        DRAW_STANDINGS, new=AsyncMock(return_value=_both_drawn()),
    ):
        with pytest.raises(StepFailedOnDiscord) as stopped, in_a_job():
            await step.run(ctx)
        assert set(standing) <= set(channel.messages)
        tried = len(channel.send.await_args_list)
        channel.send_fails = None
        with in_a_job():
            await step.run(dataclasses.replace(ctx, tries=1, kept=stopped.value.result))

    retried = channel.send.await_args_list[tried:]
    assert retried
    for call in retried:
        assert not call.kwargs.get("file") and not call.kwargs.get("files")
    text = "\n".join(str(call.args[0] if call.args else call.kwargs.get("content"))
                     for call in retried)
    assert table in text
