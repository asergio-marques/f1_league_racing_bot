"""`/weather channel` on a division with weather's posts up (#1206, #688): they move with the channel,
notifying nobody.

The league is `weather_league`'s; Pro's forecasts are sent to another channel, `NEW`, while round 3
has something up, stuck or discarded. The move of each kind of post by itself is in
`tests/framework/test_every_post_kind.py`, and what the command accepts in
`test_weather_channel_command.py`.
"""
from __future__ import annotations

import pytest

from leaguebot.weather.cogs.weather_cog import WeatherCog
from tests.support.change_queue import discard_job, run_queue, stopped_job
from tests.support.queue_jobs import missing_access
from tests.support.season_league import PRO, PRO_ROLE, run_division_channel_command
from tests.support.weather_posts import (
    amend,
    come_to,
    division_queue,
    fall_due,
    league_channel,
    pictures_due,
    set_channel,
    showing,
    weather_league,
)

#: The channels Pro's forecasts are sent to in place of their own.
NEW, NEWER = 7051, 7052
#: The command's own words as Pro's forecasts go to `NEW` in place of its first channel.
CHANNEL_SET = f"✅ Weather forecast channel for **Pro** updated to <#{NEW}>."


def _reply(asking) -> list[str]:
    """Every line of the manager's reply as it reads now."""
    return str(asking.edit_original_response.await_args_list[-1].kwargs["content"]).split("\n")


@pytest.mark.parametrize("up", ["forecast as a picture", "forecast and withdrawn notice"])
async def test_what_is_up_moves_with_the_channel(tmp_path, monkeypatch, up):
    """Pro's round 3 has its forecast as a picture, or its forecast and the notice that the others no
    longer stand. `/weather channel` sends Pro's forecasts to another channel. Each is there as it
    stood, notifying nobody, and then deleted from the old one."""
    env = await weather_league(tmp_path)
    new = league_channel(env, NEW)
    if up == "forecast as a picture":
        pictures_due(env, monkeypatch)
    await fall_due(env, 1)
    if up == "forecast and withdrawn notice":
        await fall_due(env, 2)
        await come_to(env, hours=24)
        await amend(env, days=4)
    stood = sorted((each.content, each.file or "") for each in env.pro.posted)
    assert len(stood) == (2 if up == "forecast and withdrawn notice" else 1)
    before = len(env.events)

    await set_channel(env, NEW)

    assert env.pro.posted == []
    assert sorted((each.content, each.file or "") for each in new.posted) == stood
    assert [this.notifies for this in new.tries] == [[]] * len(stood)
    moved = [(what, channel) for what, channel, _message in env.events[before:]]
    assert moved[0] == ("post", NEW) and moved[-1] == ("delete", env.pro.id)
    assert len(moved) == 2 * len(stood)


async def test_the_next_forecast_replaces_the_one_that_moved(tmp_path):
    """Phase 1's forecast has moved to another channel with `/weather channel`. Phase 2's goes up there,
    notifying Pro's role, and Phase 1's comes down. The old channel gets nothing more."""
    env = await weather_league(tmp_path)
    new = league_channel(env, NEW)
    await fall_due(env, 1)
    await set_channel(env, NEW)
    assert showing(new) == [1]

    await fall_due(env, 2)

    assert showing(new) == [2] and new.tries[-1].notifies == [PRO_ROLE]
    assert env.pro.posted == [] and len(env.pro.tries) == 1


async def test_a_forecast_stuck_in_the_old_channel_goes_up_in_the_new_at_once(tmp_path):
    """Pro's forecast channel refuses Phase 1's forecast, which is stuck. `/weather channel` sends Pro's
    forecasts to another channel, the old one refusing still. The forecast goes up there without
    waiting for its next try, notifying Pro's role as it never was up, and nothing is stuck. The
    manager's reply says that the channel is set and, beneath, that round 3's forecast is posted."""
    env = await weather_league(tmp_path)
    new = league_channel(env, NEW)
    env.pro.fails = missing_access()
    await fall_due(env, 1)
    assert await stopped_job(env.db_path, division_queue(PRO)) is not None

    asking = await set_channel(env, NEW)

    assert showing(new) == [1]
    assert new.tries[0].notifies == [PRO_ROLE]
    assert await stopped_job(env.db_path) is None
    own, between, beneath = _reply(asking)
    assert (own, between) == (CHANNEL_SET, "")
    assert "forecast of round 3" in beneath and "is posted" in beneath


async def test_the_reply_says_that_the_new_channel_refuses_the_forecast(tmp_path):
    """Phase 1's forecast is stuck in Pro's old channel. `/weather channel` names another, which refuses
    it too. The manager's reply says that the channel is set and, beneath, that round 3's forecast
    isn't up. Five minutes after that is put right it goes up, and the line beneath says that it is
    posted, the command's own words still above it."""
    env = await weather_league(tmp_path)
    new = league_channel(env, NEW)
    env.pro.fails = new.fails = missing_access()
    await fall_due(env, 1)

    asking = await set_channel(env, NEW)
    assert showing(new) == []
    own, between, beneath = _reply(asking)
    assert (own, between) == (CHANNEL_SET, "")
    assert "forecast of round 3" in beneath and "isn't up" in beneath

    new.fails = None
    env.clock.advance(minutes=5)
    await run_queue(env.bot)
    assert showing(new) == [1]
    own, between, beneath = _reply(asking)
    assert (own, between) == (CHANNEL_SET, "")
    assert "forecast of round 3" in beneath and "is posted" in beneath


async def test_a_discarded_forecast_does_not_come_back_in_the_new_channel(tmp_path):
    """Phase 1's forecast was refused, and a league admin discarded it. `/weather channel` sends Pro's
    forecasts to another channel: nothing goes up there until Phase 2's does."""
    env = await weather_league(tmp_path)
    new = league_channel(env, NEW)
    env.pro.fails = missing_access()
    await fall_due(env, 1)
    await discard_job(env.bot, lane=division_queue(PRO))

    await set_channel(env, NEW)
    assert new.tries == []

    await fall_due(env, 2)
    assert showing(new) == [2]


@pytest.mark.parametrize("back", [False, True], ids=["to a third channel", "back to the first"])
async def test_two_channel_commands_at_once_leave_one_forecast_in_the_last(tmp_path, back):
    """Phase 1's forecast is up. A league manager runs `/weather channel` naming another channel. A
    second names a third one before that is carried out, or the one Pro had once it is saved and
    before the forecast has moved. The forecast ends up once, in the channel named last, which is
    Pro's, and nobody is notified again."""
    env = await weather_league(tmp_path)
    new, newer = league_channel(env, NEW), league_channel(env, NEWER)
    await fall_due(env, 1)
    last = env.pro if back else newer

    await run_division_channel_command(
        env.league, WeatherCog, WeatherCog.channel, "weather channel", new.id)
    if back:
        await run_queue(env.bot, steps=1)
        [pro] = await env.league.rows("SELECT forecast_channel_id FROM divisions WHERE id = ?", PRO)
        assert pro["forecast_channel_id"] == new.id
        assert showing(env.pro) == [1] and showing(new) == []
    await run_division_channel_command(
        env.league, WeatherCog, WeatherCog.channel, "weather channel", last.id)
    await run_queue(env.bot)

    assert {channel.id: showing(channel) for channel in (env.pro, new, newer)} == {
        channel.id: [1] if channel is last else [] for channel in (env.pro, new, newer)}
    notified = [this for channel in (env.pro, new, newer) for this in channel.tries if this.notifies]
    assert len(notified) == 1
    [pro] = await env.league.rows("SELECT forecast_channel_id FROM divisions WHERE id = ?", PRO)
    assert pro["forecast_channel_id"] == last.id
