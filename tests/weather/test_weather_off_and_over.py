"""What becomes of weather's posts as the module is switched off, and as a division or a season is over
(#1206): which note goes up, what comes down after it, and what stays.

The league is `weather_league`'s, in which a test may have Pro's round 4 or Am's round 3 raced with
Pro's round 3. The note of a round called off is in `test_cancellation_note_post.py`.
"""
from __future__ import annotations

import pytest

from tests.support.change_queue import discard_job, run_queue, stopped_job
from tests.support.posts import save_rows, start_again
from tests.support.queue_jobs import missing_access
from tests.support.season_league import (
    DIVISIONS,
    PRO,
    SEASON_ID,
    cancel_division,
    cancel_season,
    complete_season,
    round_id,
)
from tests.support.settings_league import last_said, log_lines
from tests.support.weather_posts import (
    AM_ROUND,
    amend,
    call_off,
    change,
    come_to,
    division_queue,
    drawn,
    fall_due,
    race_too,
    said,
    showing,
    switch_off,
    weather_league,
)

_NOT_COMPARED = pytest.mark.xfail(
    strict=True,
    reason="#1206: weather's posts are not taken down from what is saved as weather, a division or a "
           "season is over yet")

#: Pro's note that weather has been switched off, word for word.
OFF_NOTE = (
    "📢 **Weather Forecasts Withdrawn: Pro**\n"
    "The weather module has been switched off. The forecasts posted here are no longer valid, "
    "and no further forecasts will be posted this season."
)
#: How the reply of the switch-off begins, and the line it gains where anything is up.
DISABLED = "✅ Weather module disabled."
REPLACED = "The forecasts still posted will be replaced by a note that they are no longer valid."
DIVISION_NOTE = (
    "📢 **Division Cancelled: Pro**\n"
    "No further weather forecasts will be posted for this division."
)
SEASON_NOTE = "📢 **Season Cancelled**\nNo further weather forecasts will be posted this season."


async def _switched_off_lines(env) -> list[str]:
    """What the log channel says of each `/module disable weather`, after its member and name."""
    return [line.split("/module disable weather | ")[1] for line in await log_lines(env)
            if "/module disable weather | " in line]


async def _put_up(env, up: str) -> None:
    """Pro's round 3 has *up*: its forecast, its mystery notice, the notice that its forecasts no longer
    stand, or its last forecast with the race two hours gone. Am's round 3, raced at the same time, was
    called off with its forecast up, so that its note alone is."""
    await race_too(env, AM_ROUND)
    await fall_due(env, 1)
    await call_off(env, "Am")
    if up == "withdrawn notice":
        await amend(env, days=8)
        await race_too(env, AM_ROUND)
    elif up == "forecast of a raced round":
        await fall_due(env, 2, 3)
        await come_to(env, hours=-2)
    assert len(env.pro.posted) == len(env.am.posted) == 1
    assert "Round 3 Cancelled: Am" in env.am.posted[0].content


@_NOT_COMPARED
@pytest.mark.parametrize("up", [
    "forecast", "mystery notice", "withdrawn notice", "forecast of a raced round"])
async def test_switching_weather_off_replaces_what_is_up_with_one_note_a_division(tmp_path, up):
    """Pro's round 3 has its forecast, its mystery notice, or the notice that its forecasts no longer
    stand, or has been raced with its forecast still up. In Am only the note of a round called off is
    up. Weather is switched off. The reply says that the forecasts will be replaced. Pro's channel
    gets one note, silent and notifying nobody, and the rest comes down after it. Am's note comes
    down, and nothing is posted there. The log channel has "Forecasts withdrawn". Nothing more is
    drawn or posted, then or after a restart. What was drawn, the channel and the deadlines are
    kept."""
    env = await weather_league(tmp_path, mystery=up == "mystery notice")
    await _put_up(env, up)
    drew, before, am_tries = await drawn(env), len(env.events), len(env.am.tries)

    asking = await switch_off(env)

    reply = last_said(asking)
    assert reply.startswith(DISABLED) and REPLACED in reply
    [note] = env.pro.posted
    assert note.content == OFF_NOTE
    assert (env.pro.tries[-1].silent, env.pro.tries[-1].notifies) == (True, [])
    assert [what for what, channel, _message in env.events[before:] if channel == env.pro.id] == [
        "post", "delete"]
    assert env.am.posted == [] and len(env.am.tries) == am_tries
    assert await _switched_off_lines(env) == ["Success", "Forecasts withdrawn"]

    if up != "forecast of a raced round":
        await fall_due(env, 2, 3)
    await start_again(env)
    assert env.pro.posted == [note]
    assert await drawn(env) == drew
    [pro] = await env.league.rows("SELECT forecast_channel_id FROM divisions WHERE id = ?", PRO)
    assert pro["forecast_channel_id"] == env.pro.id
    assert await env.league.rows(
        "SELECT phase_1_days, phase_2_days, phase_3_hours FROM weather_pipeline_config"
    ) == [{"phase_1_days": 5, "phase_2_days": 2, "phase_3_hours": 2}]


async def test_switching_weather_off_with_nothing_up_posts_nothing(tmp_path):
    """Nothing of weather's is up. Weather is switched off. The reply says nothing of forecasts, neither
    division's channel gets anything, and the log channel has the command's own line alone."""
    env = await weather_league(tmp_path)

    asking = await switch_off(env)

    assert last_said(asking).startswith(DISABLED) and REPLACED not in last_said(asking)
    assert env.pro.tries == env.am.tries == []
    assert await _switched_off_lines(env) == ["Success"]


@_NOT_COMPARED
async def test_a_refused_switch_off_note_holds_the_deletions_until_it_is_discarded(tmp_path):
    """Pro's forecast is up, and its channel refuses the note that weather is switched off. Weather is
    off, and the forecast stays, after a restart too. A league admin discards the note: the log channel
    names Pro, and the forecast comes down."""
    env = await weather_league(tmp_path)
    await fall_due(env, 1)
    env.pro.fails = missing_access()
    await switch_off(env)
    await start_again(env)
    assert showing(env.pro) == [1]
    before = len(await said(env))

    await discard_job(env.bot, lane=division_queue(PRO))
    await run_queue(env.bot)

    assert showing(env.pro) == []
    assert any("Pro" in line for line in (await said(env))[before:])
    assert await stopped_job(env.db_path) is None


@_NOT_COMPARED
async def test_switching_weather_off_with_no_channel_set_only_takes_down(tmp_path):
    """Pro's forecast is up, and its forecast channel has since been unset. Weather is switched off. The
    forecast is deleted from the channel it stands in, no note is posted, and the log channel names
    Pro and `/weather channel`."""
    env = await weather_league(tmp_path)
    await fall_due(env, 1)
    await change(env, "UPDATE divisions SET forecast_channel_id = NULL WHERE id = ?", PRO)
    assert showing(env.pro) == [1]

    await switch_off(env)

    assert showing(env.pro) == [] and len(env.pro.tries) == 1
    assert any("**Pro**" in line and "`/weather channel`" in line for line in await said(env))
    assert await stopped_job(env.db_path) is None


@_NOT_COMPARED
@pytest.mark.parametrize("over", [
    "the division", "the season", "the season, in test mode"])
@pytest.mark.parametrize("raced", [False, True], ids=["race ahead", "race run"])
async def test_a_cancellation_s_note_replaces_every_post_of_a_division_and_stays(tmp_path, over, raced):
    """In Pro, round 3 has its forecast up, its race still ahead or two hours gone, and round 4, raced at
    the same time, was called off and has its note. Am has a forecast too. Pro is cancelled, or the
    season is. Pro's channel gets the note of that, silent and notifying nobody, and then both of
    Pro's posts come down. With the season, Am's goes the same way; with Pro alone it stays. The note
    is still up a day after the rounds and after a restart."""
    env = await weather_league(tmp_path, test_mode="test mode" in over)
    await race_too(env, round_id(PRO, 4))
    await race_too(env, AM_ROUND)
    await fall_due(env, 1)
    await call_off(env, number=4)
    if raced:
        await fall_due(env, 2, 3)
        await come_to(env, hours=-2)
        for round_ in (round_id(PRO, 3), AM_ROUND):
            await change(env, "UPDATE rounds SET status = 'AWAITING_REPORT_VERDICTS' WHERE id = ?", round_)
    latest = 3 if raced else 1
    assert len(env.pro.posted) == 2 and latest in showing(env.pro)
    before = len(env.events)

    if over == "the division":
        await cancel_division(env.league, "Pro")
    else:
        await cancel_season(env.league)
    assert not env.league.errors, env.league.errors
    await run_queue(env.bot)

    words = DIVISION_NOTE if over == "the division" else SEASON_NOTE
    assert showing(env.pro) == [words]
    assert (env.pro.tries[-1].silent, env.pro.tries[-1].notifies) == (True, [])
    assert [what for what, channel, _message in env.events[before:] if channel == env.pro.id] == [
        "post", "delete", "delete"]
    assert showing(env.am) == ([latest] if over == "the division" else [words])

    await come_to(env, hours=-25)
    await start_again(env)
    assert showing(env.pro) == [words]


@_NOT_COMPARED
@pytest.mark.parametrize("over", ["the division", "the season"])
async def test_a_cancellation_with_no_channel_set_only_takes_down(tmp_path, over):
    """Pro's forecast is up, and its forecast channel has since been unset. Pro is cancelled, or the
    season is. The forecast comes down, no note is posted, and the log channel names
    `/weather channel`. Nothing is stuck."""
    env = await weather_league(tmp_path)
    await fall_due(env, 1)
    await change(env, "UPDATE divisions SET forecast_channel_id = NULL WHERE id = ?", PRO)
    assert showing(env.pro) == [1]

    if over == "the division":
        await cancel_division(env.league, "Pro")
    else:
        await cancel_season(env.league)
    await run_queue(env.bot)

    assert showing(env.pro) == [] and len(env.pro.tries) == 1
    assert any("**Pro**" in line and "/weather channel" in line for line in await said(env))
    assert await stopped_job(env.db_path) is None


@_NOT_COMPARED
@pytest.mark.parametrize("test_mode", [False, True], ids=["a real season", "in test mode"])
@pytest.mark.parametrize("up", ["forecast", "mystery notice", "withdrawn notice"])
async def test_completing_a_season_takes_down_all_that_is_up(tmp_path, up, test_mode):
    """#1028: two hours after the last race, Pro's round 3 still has its last forecast, its mystery
    notice or the notice that its forecasts no longer stand, and Am's round 3 the note that it was
    called off. Every round is final, and the season is completed. All come down, and nothing is
    posted. Weather is then switched off: it finds nothing up, and no note is posted."""
    env = await weather_league(tmp_path, mystery=up == "mystery notice", test_mode=test_mode)
    await _put_up(env, up)
    if up != "withdrawn notice":
        await fall_due(env, 2, 3)
    await come_to(env, hours=-2)
    await save_rows(
        env, ("UPDATE rounds SET status = 'FINAL' WHERE status <> 'CANCELLED'", ()),
        ("UPDATE divisions SET status = 'FINISHED' WHERE season_id = ?", (SEASON_ID,)),
        ("UPDATE seasons SET stage = 'PENDING_COMPLETION' WHERE id = ?", (SEASON_ID,)))
    await run_queue(env.bot)
    tries = len(env.pro.tries), len(env.am.tries)
    assert len(env.pro.posted) == len(env.am.posted) == 1

    await complete_season(env.league)
    assert not env.league.errors, env.league.errors
    await run_queue(env.bot)

    [season] = await env.league.rows("SELECT status FROM seasons WHERE id = ?", SEASON_ID)
    assert season["status"] == "COMPLETED"
    assert env.pro.posted == env.am.posted == []
    await switch_off(env)
    assert (len(env.pro.tries), len(env.am.tries)) == tries
    assert await _switched_off_lines(env) == ["Success"]
