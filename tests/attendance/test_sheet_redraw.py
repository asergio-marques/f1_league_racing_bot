"""The live attendance sheet posted again when a round, a division or a season is cancelled (#814).

The league is `ongoing_league`'s with attendance on and pictures off: season 3 being raced, Pro (21)
with its attendance channel 604, its round 1 final and scored, Lewis holding 3 attendance points
after it, and Pro's sheet standing as message 6200, recorded as its live sheet. Attendance plans
the repost inside the cancellation's save (`redraw_on`, signed up to core's `cancellation_notices`
after its notice) and runs it as a job of its own (`redraw_steps`, signed up to core's
`cancellation_steps`): the sheet posted anew, the old one deleted after by core's own
`delete_replaced` job, which attendance does not register again.
"""
from __future__ import annotations

import dataclasses
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from leaguebot.core.models.cancellation import SCOPE_DIVISION, SCOPE_ROUND, SCOPE_SEASON
from leaguebot.framework.db.database import get_connection
from tests.attendance.test_sheet_posting import (
    OLD_SHEET,
    ROUND_1,
    SHEET,
    _old_sheet_standing,
    _scored_league,
    _sheet_events,
    _sheet_id,
)
from tests.support.change_queue import http_error, in_a_job
from tests.support.season_league import PRO, SEASON_ID, ongoing_league, round_id
from tests.support.switches import answer_switch


async def _league(tmp_path: Any) -> Any:
    league = await _scored_league(tmp_path)
    await _old_sheet_standing(league)
    return league


async def _league_with_pictures(tmp_path: Any, render: Any) -> Any:
    """`_league`'s league with the image module on, the attendance picture switched on and its
    template valid, and the image module's render of the sheet answered by *render*."""
    from leaguebot.image.services.aspects.image_attendance_post import (
        ATTENDANCE_ASPECT,
        ATTENDANCE_TEMPLATE_KEY,
    )

    league = await _scored_league(tmp_path, images=True)
    await _old_sheet_standing(league)
    league.bot.image_config_service.get_toggles = AsyncMock(
        return_value={ATTENDANCE_ASPECT: True}
    )
    league.bot.image_validity_service.template_reports = AsyncMock(
        return_value={ATTENDANCE_TEMPLATE_KEY: MagicMock(valid=True)}
    )
    league.bot.image_render_service.render = render
    return league


def _target(scope: str) -> dict[str, Any]:
    """What core hands a subscriber of the division told: Pro, and for a round's cancellation round
    3, the round called off."""
    target: dict[str, Any] = {"division_id": PRO, "division_name": "Pro", "season_id": SEASON_ID}
    if scope == SCOPE_ROUND:
        target.update(round_id=round_id(PRO, 3), round_number=3, track_name=None)
    return target


async def _planned(league: Any, scope: str = SCOPE_ROUND) -> tuple[Any, ...]:
    """Every job attendance's repost hands back for Pro when the cancellation of *scope* is
    saved, wherever core is to plan it."""
    from leaguebot.attendance.services.sheet.sheet_redraw import redraw_on

    async with get_connection(league.db_path) as db:
        planned = await redraw_on(db, scope, _target(scope), now=league.clock.now)
    return (*planned.steps, *planned.after_with_division)


def _steps(league: Any) -> dict[str, Any]:
    from leaguebot.attendance.services.sheet.sheet_redraw import redraw_steps
    from leaguebot.image.services.render.image_drawing import as_image_drawing

    return redraw_steps(
        modules=league.bot.module_service, drawing=as_image_drawing(league.bot.image_drawing),
        driver_names_read=league.bot.driver_names_read,
    )


def _ctx(league: Any, payload: dict[str, Any]) -> Any:
    from datetime import datetime, timezone

    from leaguebot.framework.services.queue.change_types import StepContext

    return StepContext(
        bot=league.bot, db_path=league.db_path, change_id=1, kind="season.round.cancel",
        payload={"division_name": "Pro", "round_number": 3}, what="`/round cancel`",
        actor_id=None, actor_name=None, named="Admin", steps=(),
        now=datetime(2026, 10, 1, 12, tzinfo=timezone.utc),
        step_name="redraw_sheet", step_payload=payload,
    )


async def _run(league: Any) -> Any:
    """Plan the repost for round 3's cancellation and run its job as the queue does, saving what
    it posted; gives the job's result."""
    [planned] = await _planned(league)
    step = _steps(league)[planned.name]
    ctx = _ctx(league, planned.payload)
    with in_a_job():
        result = await step.run(ctx)
    async with get_connection(league.db_path) as db:
        await step.record(db, ctx, result)
        await db.commit()
    return result


@pytest.mark.parametrize("stage, scope, redo, stands", [
    pytest.param(None, SCOPE_ROUND, "run `/attendance sync`", False, id="round"),
    pytest.param(None, SCOPE_DIVISION, "run `/attendance sync`", False, id="division"),
    pytest.param(None, SCOPE_SEASON, "the earlier post stands", True, id="season"),
    pytest.param("PENDING_COMPLETION", SCOPE_ROUND,
                 "re-run the round's amendment with `/results rounds amend`", False,
                 id="round, pending completion"),
])
async def test_each_scope_plans_the_live_sheet_again(tmp_path, stage, scope, redo, stands):
    """Pro's sheet is live and round 1 is its latest scored round. When round 3, Pro or the season
    is cancelled, attendance hands back one job: Pro's sheet posted again against round 1, named
    to core as Pro's attendance sheet, with what redoes it if discarded: `/attendance sync` while
    the season is raced; re-running the round's amendment once the season is pending completion,
    where `/attendance sync` is refused; and under the season's own cancellation, that the
    earlier post stands, with the flag `earlier_post_stands` telling core so, which no other
    scope carries."""
    league = await _league(tmp_path)
    if stage is not None:
        await league.write("UPDATE seasons SET stage = ?", stage)

    [step] = await _planned(league, scope)

    payload = {key: value for key, value in step.payload.items() if key != "earlier_post_stands"}
    assert (step.name, payload) == ("redraw_sheet", {
        "division_id": PRO, "division_name": "Pro", "round_id": ROUND_1,
        "picture_target": "attendance sheet", "redo": redo,
    })
    assert bool(step.payload.get("earlier_post_stands")) is stands


@pytest.mark.parametrize("missing", ["a live sheet", "a scored round"])
async def test_nothing_is_reposted_where_no_sheet_is_live(tmp_path, missing):
    """Pro's round 3 is cancelled where Pro has no live sheet recorded (round 1 scored), or where
    its sheet is live but no round is scored yet. Attendance hands back nothing: the opening sheet
    is left as it stands."""
    if missing == "a live sheet":
        league = await _scored_league(tmp_path)
    else:
        league = await ongoing_league(tmp_path, attendance=True)
        await _old_sheet_standing(league)

    assert await _planned(league) == ()


@pytest.mark.parametrize("attendance_on, due", [
    pytest.param(True, True, id="attendance on, pictures off"),
    pytest.param(False, False, id="attendance off"),
])
@pytest.mark.xfail(strict=True, reason="#637: StepContext does not yet carry the queue's clock")
async def test_the_repost_drops_itself_only_where_attendance_is_off(tmp_path, attendance_on, due):
    """Pro's sheet repost is planned, then attendance is switched off, or left on with pictures
    off, before the queue reaches it. It is still due while attendance is on, pictures or not, and
    drops itself once attendance is off."""
    league = await _league(tmp_path)
    [planned] = await _planned(league)
    answer_switch(league.bot.module_service, "attendance", attendance_on)

    step = _steps(league)[planned.name]

    assert await step.still_due(_ctx(league, planned.payload)) is due


@pytest.mark.xfail(strict=True, reason="#637: StepContext does not yet carry the queue's clock")
async def test_the_repost_stops_where_no_attendance_channel_is_set_naming_the_command(tmp_path):
    """Pro's sheet repost is planned, then Pro's attendance channel is unset before the queue
    reaches it. The job stops the queue, as every sheet job does, saying "**Pro** has no
    attendance channel set: set one with `/attendance channel attendance`, then press Retry.",
    and nothing is posted."""
    from leaguebot.framework.models.change import StepFailedOnDiscord

    league = await _league(tmp_path)
    [planned] = await _planned(league)
    await league.write(
        "UPDATE attendance_division_config SET attendance_channel_id = NULL WHERE division_id = ?",
        PRO,
    )
    step = _steps(league)[planned.name]

    with pytest.raises(StepFailedOnDiscord) as stopped, in_a_job():
        await step.run(_ctx(league, planned.payload))

    assert str(stopped.value) == (
        "**Pro** has no attendance channel set: set one with `/attendance channel attendance`, "
        "then press Retry."
    )
    assert _sheet_events(league) == []


@pytest.mark.xfail(strict=True, reason="#637: StepContext does not yet carry the queue's clock")
async def test_with_pictures_off_the_sheet_is_posted_again_as_text(tmp_path):
    """Pictures are off. The repost runs: Pro's sheet is posted in its attendance channel as text,
    Lewis (101) on 3 attendance points and Max (102) on 0, with no file attached."""
    league = await _league(tmp_path)

    await _run(league)

    [(sent, new)] = _sheet_events(league)
    assert sent == "send"
    channel = league.channel(SHEET)
    assert channel.messages[new].content == (
        "**Attendance Standings**\n\n<@101> — 3 attendance points\n<@102> — 0 attendance points"
    )
    for call in channel.send.await_args_list:
        assert not call.kwargs.get("file") and not call.kwargs.get("files")


@pytest.mark.xfail(strict=True, reason="#637: StepContext does not yet carry the queue's clock")
async def test_the_repost_replaces_the_live_sheet(tmp_path):
    """The repost runs. A new sheet is posted while 6200 still stands, and is recorded as Pro's
    live sheet; 6200 is deleted after by a job of its own, which names it to core as Pro's old
    attendance sheet."""
    league = await _league(tmp_path)

    result = await _run(league)

    [(sent, new)] = _sheet_events(league)
    assert sent == "send"
    assert OLD_SHEET in league.channel(SHEET).messages
    assert str(await _sheet_id(league)) == str(new)
    assert [(step.name, step.payload) for step in result.then] == [("delete_replaced", {
        "channel_id": SHEET, "message_id": OLD_SHEET, "what": "attendance sheet",
        "division_name": "Pro",
    })]


async def test_the_steps_register_no_delete_replaced_of_their_own(tmp_path):
    """Attendance's cancellation steps are the sheet's repost alone: the old sheet's deletion is
    core's `delete_replaced`, which core registers for its calendar and attendance does not
    register again under the same name."""
    league = await _league(tmp_path)

    assert set(_steps(league)) == {"redraw_sheet"}


@pytest.mark.parametrize("kind", ["TEMPLATE_INVALID", "CONVERTER_ABSENT", "DRAWING_FAULT"],
                         ids=["template fault", "converter absent", "the bot's fault"])
@pytest.mark.xfail(strict=True, reason="#637: StepContext does not yet carry the queue's clock")
async def test_under_a_season_s_cancellation_a_sheet_posted_as_text_names_no_command(
    tmp_path, kind,
):
    """Pictures are on and season 3 is being cancelled with `/season cancel`. Pro's sheet repost
    runs and its picture cannot be drawn: the template is at fault, Inkscape is not installed, or
    the drawing fails inside the bot. The sheet is posted as text, and the job's log line about
    the picture says the same whatever the fault, with no word of where it lies: "To put it
    right: nothing does; no command posts the picture again now the season is cancelled, and the
    text attendance sheet stands". It names no sync command and no amendment, both of which a
    cancelled season refuses."""
    from leaguebot.image.models.image_module import Problem, RenderOutcome
    from leaguebot.image.services.aspects.image_attendance_post import ATTENDANCE_TEMPLATE_KEY

    detail = "the sheet could not be drawn"
    league = await _league_with_pictures(tmp_path, AsyncMock(return_value=RenderOutcome(
        problem=Problem(kind=kind, detail=detail, template_key=ATTENDANCE_TEMPLATE_KEY),
    )))
    [planned] = await _planned(league, SCOPE_SEASON)
    step = _steps(league)[planned.name]
    ctx = dataclasses.replace(
        _ctx(league, planned.payload), kind="season.cancel", what="`/season cancel`",
    )

    with in_a_job():
        result = await step.run(ctx)

    assert league.channel(SHEET).files == [None]
    [line] = [line for line in result.lines if detail in line]
    assert line.split(detail, 1)[1] == (
        " To put it right: nothing does; no command posts the picture again now the season is "
        "cancelled, and the text attendance sheet stands"
    ), line


@pytest.mark.xfail(strict=True, reason="#637: StepContext does not yet carry the queue's clock")
async def test_a_repost_discord_refuses_stops_and_is_posted_as_text_on_retry(tmp_path):
    """Pictures are on and the sheet's picture is drawn. Pro's sheet repost runs and Discord
    refuses every send to the attendance channel (Missing Access): the job stops on Discord, and
    the old sheet (6200) still stands. Once the channel takes posts again, Retry posts the sheet
    once, as text with no file attached."""
    import discord

    from leaguebot.framework.models.change import StepFailedOnDiscord
    from leaguebot.image.models.image_module import RenderOutcome

    picture = tmp_path / "sheet.png"

    async def _render(*_args: Any, **_kwargs: Any) -> Any:
        picture.write_bytes(b"\x89PNG")
        return RenderOutcome(png_paths=[picture])

    league = await _league_with_pictures(tmp_path, AsyncMock(side_effect=_render))
    [planned] = await _planned(league)
    step = _steps(league)[planned.name]
    ctx = _ctx(league, planned.payload)
    channel = league.channel(SHEET)
    channel.send_fails = http_error(discord.Forbidden, status=403, text="Missing Access")

    with pytest.raises(StepFailedOnDiscord) as stopped, in_a_job():
        await step.run(ctx)
    assert OLD_SHEET in channel.messages
    channel.send_fails = None
    with in_a_job():
        await step.run(dataclasses.replace(ctx, tries=1, kept=stopped.value.result))

    assert [kind for kind, _ in _sheet_events(league)] == ["send"]
    assert channel.files == [None]
