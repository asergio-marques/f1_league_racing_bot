"""The note in a division's forecast channel that a round is called off, or was not held (#1206): when it
goes up, what comes down after it, how long it is still owed, and when it comes down itself.

The league is `weather_league`'s: Pro's round 3 is the one round whose weather falls due. A round is
called off with `/round cancel`; one that was not held has every session entered as such, which ends
it cancelled. The notes of a cancelled division and season are in `test_weather_off_and_over.py`.
"""
from __future__ import annotations

from datetime import timedelta

import pytest

from tests.support.change_queue import discard_job, run_queue, stopped_job
from tests.support.posts import start_again
from tests.support.queue_jobs import missing_access
from tests.support.season_league import (
    DIVISIONS,
    PRO,
    SEASON_ID,
    cancel_division,
    complete_season,
)
from tests.support.weather_posts import (
    ALL_RACED,
    ROUND,
    TRACK,
    amend,
    call_off,
    change,
    come_to,
    division_queue,
    drawn,
    fall_due,
    said,
    set_channel,
    showing,
    switch_off,
    weather_league,
)


def _note(called: str) -> str:
    """The note of Pro's round 3, *called* so, word for word."""
    return (f"📢 **Round 3 Cancelled: Pro**\n{called} has been cancelled. "
            "No weather forecast will be posted for it.")


async def _not_held(env) -> None:
    """Every session of the round is entered as not held, which ends it cancelled."""
    await change(env, "UPDATE rounds SET status = 'CANCELLED', not_held = 1 WHERE id = ?", ROUND)


@pytest.mark.parametrize("up", [
    "forecast", "mystery notice", "withdrawn notice", "forecast and withdrawn notice"])
async def test_the_note_goes_up_at_once_and_what_it_replaces_comes_down(tmp_path, up):
    """The round has its forecast, its mystery notice, the notice that its forecasts no longer stand, or
    the last beside a forecast posted again. It is called off. The note goes up at once, silently and
    notifying nobody, and everything else of the round comes down after it. Phase 1's moment, where it
    is still to come, brings nothing."""
    env = await weather_league(tmp_path, mystery=up == "mystery notice")
    await fall_due(env, 1)
    if up == "withdrawn notice":
        await amend(env, days=8)
    elif up == "forecast and withdrawn notice":
        await fall_due(env, 2)
        await come_to(env, hours=24)
        await amend(env, days=4)
    standing, before = len(env.pro.posted), len(env.events)
    assert standing == (2 if up == "forecast and withdrawn notice" else 1)

    await call_off(env)

    [note] = env.pro.posted
    assert note.content == _note(f"Round 3 ({'Mystery' if up == 'mystery notice' else TRACK})")
    assert (env.pro.tries[-1].silent, env.pro.tries[-1].notifies) == (True, [])
    assert [what for what, _channel, _message in env.events[before:]] == [
        "post", *["delete"] * standing]
    if up == "withdrawn notice":
        await fall_due(env, 1)
        assert env.pro.posted == [note] and len(env.events) == before + 2


@pytest.mark.parametrize("mystery", [False, True], ids=["a normal round", "a mystery round"])
async def test_a_round_with_nothing_up_gets_its_note_when_its_first_forecast_was_due(
    tmp_path, mystery,
):
    """The round is called off six days before it, with nothing up. Nothing is posted until Phase 1's
    moment, five days before it. The note then goes up, silently and notifying nobody. Nothing is
    drawn, then or at the moments of Phases 2 and 3, and the note is posted once."""
    env = await weather_league(tmp_path, mystery=mystery)
    await come_to(env, days=6)
    await call_off(env)
    await come_to(env, days=5, minutes=1)
    assert env.pro.tries == []

    await fall_due(env, 1, 2, 3)
    await start_again(env)

    assert [each.content for each in env.pro.posted] == [
        _note(f"Round 3 ({'Mystery' if mystery else TRACK})")]
    [sent] = env.pro.tries
    assert (sent.silent, sent.notifies) == (True, [])
    assert await drawn(env) == []


@pytest.mark.parametrize("its_forecast", ["was discarded", "is still stuck"])
async def test_a_round_called_off_after_its_first_forecast_was_due_gets_its_note_at_once(
    tmp_path, its_forecast,
):
    """#1029: Phase 1 fell due and its forecast was refused, so that nothing is up. A league admin has
    discarded it, or it is still stuck. The round is called off four days before it. The note goes up
    as soon as the channel takes posts, the race being still ahead, and the forecast never does."""
    env = await weather_league(tmp_path)
    env.pro.fails = missing_access()
    await fall_due(env, 1)
    if its_forecast == "was discarded":
        await discard_job(env.bot, lane=division_queue(PRO))
        env.pro.fails = None
    await come_to(env, days=4)

    await call_off(env)
    if its_forecast == "is still stuck":
        env.pro.fails = None
        await come_to(env, days=3, hours=23)

    assert showing(env.pro) == ["note"]
    assert await stopped_job(env.db_path) is None


@pytest.mark.parametrize("why", ["it is refused", "no channel is set"])
@pytest.mark.parametrize("replaces, until, shows", [
    pytest.param(False, {"minutes": 1}, ["note"], id="nothing to replace, a minute before the race"),
    pytest.param(False, {"minutes": 0}, [], id="nothing to replace, as the race starts"),
    pytest.param(True, {"hours": -23, "minutes": -59}, ["note"],
                 id="a forecast to replace, within a day after the round"),
    pytest.param(True, {"hours": -24}, [], id="a forecast to replace, a day after the round"),
])
async def test_a_note_that_cannot_go_up_is_owed_only_so_long(tmp_path, why, replaces, until, shows):
    """The round is called off, and its note is refused, or Pro has no forecast channel set. What it is to
    replace, a forecast, stays up meanwhile. Once the bot can post, the note goes up and the forecast
    comes down. Where the note has nothing of its round to replace, it is dropped as the race starts;
    where it has, from a day after the round's start, when the forecast comes down without it.
    Nothing is stuck then. Where no channel is set, the log channel names `/weather channel`."""
    env = await weather_league(tmp_path)
    if replaces:
        await fall_due(env, 1)
    await come_to(env, days=4 if replaces else 6)
    if why == "it is refused":
        env.pro.fails = missing_access()
    else:
        await change(env, "UPDATE divisions SET forecast_channel_id = NULL WHERE id = ?", PRO)
    await call_off(env)
    await come_to(env, days=3)
    assert showing(env.pro) == ([1] if replaces else [])
    if why == "it is refused":
        assert await stopped_job(env.db_path, division_queue(PRO)) is not None
    else:
        assert any("/weather channel" in line for line in await said(env))

    if why == "it is refused":
        env.pro.fails = None
        await come_to(env, **until)
    else:
        await come_to(env, **until)
        await set_channel(env, DIVISIONS[PRO][3].forecast)

    assert showing(env.pro) == shows
    assert await stopped_job(env.db_path) is None


@pytest.mark.parametrize("back, shows", [
    pytest.param({"hours": 1}, ["note"], id="the race still ahead"),
    pytest.param({"hours": -1}, [], id="the race already started"),
])
async def test_a_note_due_while_the_bot_was_off_goes_up_only_before_the_race(tmp_path, back, shows):
    """The round is called off six days before it, with nothing up, and the bot is then off past the
    moment of its note. Started again an hour before the race, it posts the note; an hour after the
    race has started, it does not."""
    env = await weather_league(tmp_path)
    await come_to(env, days=6)
    await call_off(env)

    env.clock.now = env.race - timedelta(**back)
    await start_again(env)

    assert showing(env.pro) == shows


@pytest.mark.parametrize("then", [
    "weather is switched off", "its division is cancelled", "its season is completed"])
async def test_a_note_not_yet_due_is_not_owed_once_weather_or_the_division_is_over(tmp_path, then):
    """The round is called off six days before it, with nothing up, so that its note waits for Phase 1's
    moment. Before then weather is switched off, Pro is cancelled, or every other round is final and the
    season is completed. The round's note never goes up."""
    env = await weather_league(tmp_path)
    await come_to(env, days=6)
    await call_off(env)
    if then == "weather is switched off":
        await switch_off(env)
    elif then == "its division is cancelled":
        await cancel_division(env.league, "Pro")
    else:
        for sql, values in ALL_RACED:
            await env.league.write(sql, *values)
        await complete_season(env.league)
        await run_queue(env.bot)
        [season] = await env.league.rows("SELECT status FROM seasons WHERE id = ?", SEASON_ID)
        assert season["status"] == "COMPLETED"
    assert not env.league.errors, env.league.errors

    await fall_due(env, 1, 2, 3)

    assert "note" not in showing(env.pro)
    assert await stopped_job(env.db_path) is None


async def test_a_discarded_note_lets_what_it_replaces_come_down(tmp_path):
    """The round's forecast is up as it is called off, and Pro's forecast channel refuses the note. The
    forecast stays. A league admin discards the note: the forecast comes down, and neither a restart
    nor Phase 2's moment puts the note up."""
    env = await weather_league(tmp_path)
    await fall_due(env, 1)
    env.pro.fails = missing_access()
    await call_off(env)
    assert showing(env.pro) == [1]

    await discard_job(env.bot, lane=division_queue(PRO))
    env.pro.fails = None
    await start_again(env)
    await fall_due(env, 2)

    assert showing(env.pro) == []


async def test_the_note_of_a_round_called_off_comes_down_a_day_after_it(tmp_path):
    """#989: the round is called off with a forecast up, and its note replaces it. The note is still there
    a minute before 24 hours after the round's start, and is deleted then. A restart does not bring it
    back."""
    env = await weather_league(tmp_path)
    await fall_due(env, 1)
    await call_off(env)
    await come_to(env, hours=-23, minutes=-59)
    assert showing(env.pro) == ["note"]

    await come_to(env, hours=-24)
    await start_again(env)

    assert showing(env.pro) == [] and len(env.pro.tries) == 2


@pytest.mark.parametrize("given, ended, shows", [
    pytest.param(True, 2, [3, "note"], id="a forecast up"),
    pytest.param(False, 2, ["note"], id="nothing up"),
    pytest.param(True, 25, [], id="over a day after it"),
])
async def test_a_round_not_held_gets_its_note_as_it_ends(tmp_path, given, ended, shows):
    """The race has started, its latest forecast up or nothing at all, and hours later every session is
    entered as not held. The note goes up as the round ends, silently, and the forecast stays beside
    it; but not from a day after the round. 24 hours after the round's start both come down."""
    env = await weather_league(tmp_path)
    if given:
        await fall_due(env, 1, 2, 3)
        assert showing(env.pro) == [3]
    await come_to(env, hours=-ended)

    await _not_held(env)
    assert showing(env.pro) == shows
    if shows:
        assert env.pro.posted[-1].content == _note(f"Round 3 ({TRACK})")
        assert (env.pro.tries[-1].silent, env.pro.tries[-1].notifies) == (True, [])
        await come_to(env, hours=-23, minutes=-59)
        assert showing(env.pro) == shows

    await come_to(env, hours=-max(24, ended))
    assert showing(env.pro) == []
    assert len([each for each in env.pro.tries if "Cancelled" in each.content]) == ("note" in shows)


async def test_the_note_up_is_edited_where_the_round_s_number_changes(tmp_path):
    """The round was called off with a forecast up, and its note is there. Its number changes from 3 to 7.
    The same message is edited to name round 7, and nobody is notified."""
    env = await weather_league(tmp_path)
    await fall_due(env, 1)
    await call_off(env)
    [note] = env.pro.posted
    before = len(env.events)

    await change(env, "UPDATE rounds SET round_number = 7 WHERE id = ?", ROUND)

    assert env.pro.posted == [note]
    assert note.content == _note(f"Round 3 ({TRACK})").replace("Round 3", "Round 7")
    assert [what for what, _channel, _message in env.events[before:]] == ["edit"]


async def test_a_forecast_still_being_sent_as_its_round_is_called_off_waits_for_the_note(tmp_path):
    """Discord is slow to take Phase 1's forecast, and the round is called off meanwhile. The
    forecast then goes up, and Pro's forecast channel refuses the note. The forecast stays up until
    a league admin discards the note."""
    import asyncio
    import time

    from tests.support.change_queue import restart_queue
    from tests.support.queue_jobs import until
    from tests.support.season_league import cancel_round

    env = await weather_league(tmp_path)
    env.pro.fails = lambda this: missing_access() if this.content.startswith("📢") else None
    sending = env.pro.hold()
    env.clock.now = env.race - env.before[1]
    await restart_queue(env.bot)
    await until(sending.entered.is_set)
    await cancel_round(env.league, "Pro", 3)
    deadline = time.monotonic() + 5
    while (await env.league.rows(
            "SELECT status FROM rounds WHERE id = ?", ROUND))[0]["status"] != "CANCELLED":
        assert time.monotonic() < deadline, "the round was not called off"
        await asyncio.sleep(0.02)

    sending.release.set()
    while (await stopped_job(env.db_path) or {}).get("notice_message_id") is None:
        assert time.monotonic() < deadline, "the note's stop was not told"
        await asyncio.sleep(0.02)
    await env.bot.change_queue.stop()
    await run_queue(env.bot)
    assert showing(env.pro) == [1]

    await discard_job(env.bot, lane=division_queue(PRO))

    assert showing(env.pro) == []


async def test_the_line_for_a_cancelled_division_with_no_forecast_channel_goes_at_once(tmp_path):
    """Pro has no forecast channel set and is cancelled. The log channel has the line naming the
    command that sets one as soon as the queue has run, without the retry loop."""
    env = await weather_league(tmp_path)
    await change(env, "UPDATE divisions SET forecast_channel_id = NULL WHERE id = ?", PRO)

    await cancel_division(env.league, "Pro")
    await run_queue(env.bot)

    lines = [line for line in env.bot.log_channel.sent if "Not notified: **Pro** forecast" in line]
    assert len(lines) == 1 and "`/weather channel`" in lines[0], env.bot.log_channel.sent
