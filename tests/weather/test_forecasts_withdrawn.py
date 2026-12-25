"""A mid-season weather switch-off withdraws the forecasts still standing (#801).

Switching weather off mid-season replaces the live season's standing forecasts with one silent
note per division, mentioning nobody, posted first, and then deletes each forecast, every part of
one and every mystery round notice, raced rounds' included, each from the channel it was posted
in. The switch-off asks the withdrawal as a change of weather's own (`FORECASTS_WITHDRAWN`), whose
steps run while weather is off; a deletion Discord refuses stops the queue, and a Discard names it
for deletion by hand.

The league is `ongoing_league`'s with weather on: season 3 being raced, Pro's round 1 raced 30 days
ago and round 2 three days ago, rounds 3 and 4 still to come; Pro's forecast channel is 605 and
Am's 705. Each test records the forecasts standing (`posted_forecast`), runs `/module disable
weather` as a league manager through the module cog's handler on the builder's bot, and runs the
queue.
"""
from __future__ import annotations

import json
from typing import Any
from unittest.mock import AsyncMock

import pytest

from tests.support.change_queue import (
    change_rows,
    discard_job,
    run_queue,
    step_rows,
    stopped_job,
)
from tests.support.season_league import (
    AM,
    DIVISIONS,
    PRO,
    SEASON_ID,
    ongoing_league,
    posted_forecast,
    round_id,
    set_module_flag,
)

PRO_FORECAST = DIVISIONS[PRO][3].forecast
AM_FORECAST = DIVISIONS[AM][3].forecast

#: Pro's note, word for word.
PRO_NOTE = (
    "📢 **Weather Forecasts Withdrawn: Pro**\n"
    "The weather module has been switched off. The forecasts posted here are no longer valid, "
    "and no further forecasts will be posted this season."
)

#: The switch-off's reply, as it reads with nothing standing.
DISABLED = "✅ Weather module disabled. All scheduled weather jobs have been cancelled."
#: The line the reply gains where a forecast stands.
REPLACED = "The forecasts still posted will be replaced by a note that they are no longer valid."


async def _league(tmp_path: Any) -> Any:
    """The league of the module docstring, its round jobs removing the weather jobs it is
    asked to."""
    league = await ongoing_league(tmp_path, weather=True)
    league.bot.round_jobs.cancel_live_rounds = AsyncMock(return_value={})
    return league


async def _switch_off(league: Any, *, run: bool = True) -> Any:
    """`/module disable weather` as a league manager; the queue run to its end where *run*."""
    from leaguebot.core.cogs.module_cog import ModuleCog
    from tests.support.settings_league import interaction

    asked = interaction(league.bot, "module disable")
    await ModuleCog(league.bot)._disable_weather(asked)
    if run:
        await run_queue(league.bot)
    return asked


async def _withdrawals(league: Any) -> list[dict[str, Any]]:
    """Every withdrawal asked of the queue, in order."""
    from leaguebot.weather.services.forecasts_withdrawn import FORECASTS_WITHDRAWN

    return [row for row in await change_rows(league.db_path) if row["kind"] == FORECASTS_WITHDRAWN]


async def _forecast_rows(league: Any) -> list[int]:
    """The message id of every forecast recorded, in order."""
    return [int(row["message_id"]) for row in await league.rows(
        "SELECT message_id FROM forecast_messages ORDER BY message_id")]


def _sends(league: Any, cid: int) -> list[Any]:
    return list(league.channel(cid).send.await_args_list)


def _text(send: Any) -> str:
    return str(send.args[0]) if send.args else str(send.kwargs.get("content", ""))


def _silent_and_unmentioned(send: Any) -> bool:
    mentions = send.kwargs.get("allowed_mentions")
    return (send.kwargs.get("silent") is True and mentions is not None
            and not mentions.everyone and not mentions.users and not mentions.roles)


async def _standing_in_pro(league: Any) -> dict[str, int]:
    """Pro has round 2's Phase 3 forecast (raced three days ago, 9203), round 3's Phase 2
    forecast posted in two parts (9302 and 9312), and round 4's mystery round notice (9400)."""
    await posted_forecast(league, round_id(PRO, 2), 3, 9203)
    await posted_forecast(league, round_id(PRO, 3), 2, 9302)
    await league.write(
        "UPDATE forecast_messages SET message_ids = ? WHERE message_id = 9302",
        json.dumps([9302, 9312]),
    )
    channel = league.channel(PRO_FORECAST)
    channel.seed(9312, "Phase 2 forecast, part 2")
    await posted_forecast(league, round_id(PRO, 4), 0, 9400)
    return {"phase 3": 9203, "phase 2": 9302, "phase 2 part 2": 9312, "notice": 9400}


async def test_the_withdrawal_s_steps_run_while_weather_is_off(tmp_path):
    """Pro's round 3 has its Phase 1 forecast (9301) standing. Weather is switched off and the
    queue runs: the withdrawal's steps run with the flag down rather than being dropped as not
    due, so its note is posted and the forecast deleted, and none of its steps is dropped."""
    league = await _league(tmp_path)
    await posted_forecast(league, round_id(PRO, 3), 1, 9301)

    await _switch_off(league)

    [withdrawal] = await _withdrawals(league)
    assert withdrawal["state"] == "DONE"
    steps = await step_rows(league.db_path, withdrawal["id"])
    assert steps and all(step["done_at"] for step in steps)
    assert not any((step["result"] or {}).get("dropped") for step in steps)
    assert [_text(send) for send in _sends(league, PRO_FORECAST)] == [PRO_NOTE]
    assert 9301 not in league.channel(PRO_FORECAST).messages


@pytest.mark.parametrize("am_notice", [
    pytest.param(False, id="Am with nothing up"),
    pytest.param(True, id="Am with an invalidation notice alone up", marks=pytest.mark.xfail(
        strict=True, reason="#917: no invalidation notice can be recorded as standing")),
])
async def test_a_weather_switch_off_replaces_each_standing_forecast_with_one_note_per_division(
    tmp_path, am_notice,
):
    """Pro has round 2's Phase 3 forecast (raced three days ago), round 3's Phase 2 forecast in
    two parts and round 4's mystery round notice standing; Am has none, or has only the notice
    that its round 3's forecasts no longer stand (9704). Weather is switched off
    and the queue runs: the reply gains the line that the forecasts still posted will be replaced
    by a note; the log channel holds the switch-off's Success line, then the withdrawal's own
    line, "Forecasts withdrawn", under the same member and command, with nothing beneath it;
    Pro's forecast channel is sent one note, silent and mentioning nobody, before anything is
    deleted; then every message, both parts of Phase 2 included, is deleted from it and no
    forecast record is left. Nothing is sent to Am's forecast channel where it had nothing up;
    where the notice was, the same silent note is posted, then the notice deleted. What weather
    keeps stays: round 2's recorded Phase 3 result, Pro's forecast channel and the league's phase
    deadlines (Phase 1 four days out, Phase 2 one day, Phase 3 three hours)."""
    from tests.support.change_queue import MEMBER_ID
    from tests.support.settings_league import last_said, log_lines

    league = await _league(tmp_path)
    standing = await _standing_in_pro(league)
    if am_notice:
        await posted_forecast(league, round_id(AM, 3), 4, 9704)
    await league.write(
        "INSERT INTO phase_results (round_id, phase_number, payload, status, created_at) "
        "VALUES (?, 3, '{}', 'ACTIVE', ?)", round_id(PRO, 2), league.clock.now.isoformat())
    await league.write("INSERT OR REPLACE INTO weather_pipeline_config "
                       "(id, phase_1_days, phase_2_days, phase_3_hours) VALUES (1, 4, 1, 3)")

    asked = await _switch_off(league)

    assert last_said(asked) == f"{DISABLED}\n{REPLACED}"

    assert await stopped_job(league.db_path) is None
    assert [line for line in await log_lines(league) if "/module disable weather" in line] == [
        f"`Admin` (`<@{MEMBER_ID}>`) | /module disable weather | Success",
        f"`Admin` (`<@{MEMBER_ID}>`) | /module disable weather | Forecasts withdrawn",
    ]
    [note] = _sends(league, PRO_FORECAST)
    assert _text(note) == PRO_NOTE
    assert _silent_and_unmentioned(note)
    events = [(kind, mid) for kind, cid, mid in league.events if cid == PRO_FORECAST]
    assert events[0][0] == "send"
    assert sorted(mid for kind, mid in events[1:] if kind == "delete") == sorted(standing.values())
    assert not set(standing.values()) & set(league.channel(PRO_FORECAST).messages)
    assert await _forecast_rows(league) == []
    if am_notice:
        [am_note] = _sends(league, AM_FORECAST)
        assert _text(am_note) == PRO_NOTE.replace("Withdrawn: Pro", "Withdrawn: Am")
        assert _silent_and_unmentioned(am_note)
        am_events = [(kind, mid) for kind, cid, mid in league.events if cid == AM_FORECAST]
        assert [kind for kind, _ in am_events] == ["send", "delete"]
        assert am_events[1] == ("delete", 9704)
    else:
        assert _sends(league, AM_FORECAST) == []
    results = await league.rows("SELECT round_id, phase_number, status FROM phase_results")
    assert results == [{"round_id": round_id(PRO, 2), "phase_number": 3, "status": "ACTIVE"}]
    [pro] = await league.rows("SELECT forecast_channel_id FROM divisions WHERE id = ?", PRO)
    assert pro["forecast_channel_id"] == PRO_FORECAST
    assert await league.rows(
        "SELECT phase_1_days, phase_2_days, phase_3_hours FROM weather_pipeline_config"
    ) == [{"phase_1_days": 4, "phase_2_days": 1, "phase_3_hours": 3}]


async def test_a_weather_switch_off_with_no_forecast_standing_posts_nothing(tmp_path):
    """No forecast stands in either division. Weather is switched off and the queue runs: the
    reply has no word of a withdrawal, the withdrawal is asked, the log channel holds the
    switch-off's Success line alone, and nothing is sent to or deleted from either forecast
    channel."""
    from tests.support.change_queue import MEMBER_ID
    from tests.support.settings_league import last_said, log_lines

    league = await _league(tmp_path)

    asked = await _switch_off(league)

    assert last_said(asked) == DISABLED
    assert await log_lines(league) == [
        f"`Admin` (`<@{MEMBER_ID}>`) | /module disable weather | Success"]
    assert len(await _withdrawals(league)) == 1
    assert _sends(league, PRO_FORECAST) == []
    assert _sends(league, AM_FORECAST) == []
    assert not [event for event in league.events
                if event[1] in (PRO_FORECAST, AM_FORECAST)]


async def _earlier_season_forecast(league: Any) -> None:
    """Season 2 (id 6), completed, had a Pro of its own (division 61) whose round 1 (611) left
    its Phase 3 forecast (9611) recorded in channel 605."""
    await league.write("INSERT INTO seasons (id, season_number, start_date, status, stage) "
                       "VALUES (6, 2, '2025-01-01', 'COMPLETED', 'COMPLETED')")
    await league.write("INSERT INTO divisions (id, season_id, name, mention_role_id, tier, status, "
                       "forecast_channel_id) VALUES (61, 6, 'Pro', 901, 1, 'FINISHED', ?)",
                       PRO_FORECAST)
    await league.write("INSERT INTO rounds (id, division_id, round_number, format, track_name, "
                       "scheduled_at) VALUES (611, 61, 1, 'NORMAL', 'Silverstone', "
                       "'2025-03-01T14:00:00+00:00')")
    await league.write("INSERT INTO forecast_messages (round_id, division_id, phase_number, "
                       "message_id, channel_id, posted_at) VALUES (611, 61, 3, 9611, ?, "
                       "'2025-03-01T12:00:00+00:00')", PRO_FORECAST)
    league.channel(PRO_FORECAST).seed(9611, "last season's Phase 3 forecast")


async def test_only_the_live_season_s_forecasts_are_withdrawn(tmp_path):
    """Pro's round 3 has its Phase 1 forecast (9301) standing, and a completed earlier season's
    round left its Phase 3 forecast (9611) recorded. Weather is switched off and the queue runs:
    9301 is deleted and its record dropped, while 9611 and its record are left alone."""
    league = await _league(tmp_path)
    await posted_forecast(league, round_id(PRO, 3), 1, 9301)
    await _earlier_season_forecast(league)

    await _switch_off(league)

    assert await _withdrawals(league)
    assert 9301 not in league.channel(PRO_FORECAST).messages
    assert 9611 in league.channel(PRO_FORECAST).messages
    assert ("delete", PRO_FORECAST, 9611) not in league.events
    assert await _forecast_rows(league) == [9611]


async def test_a_forecast_deletion_refused_at_a_switch_off_stops_the_queue_and_a_discard_names_it(
    tmp_path,
):
    """Pro's round 3 has its Phase 1 forecast (9301) standing, which Discord refuses to delete.
    Weather is switched off and the queue runs: the note is posted, then the queue stops at the
    forecast's `delete_forecast` job, the forecast and its record kept. A league admin discards
    it: the log names the Phase 1 forecast of round 3 for deletion by hand, with its link."""
    from tests.support.season_league import SERVER_ID

    league = await _league(tmp_path)
    await posted_forecast(league, round_id(PRO, 3), 1, 9301)
    league.undeletable.add(9301)

    await _switch_off(league)

    stopped = await stopped_job(league.db_path)
    assert stopped is not None, "the queue did not stop at the refused deletion"
    assert stopped["name"] == "delete_forecast"
    assert [_text(send) for send in _sends(league, PRO_FORECAST)] == [PRO_NOTE]
    assert 9301 in league.channel(PRO_FORECAST).messages
    assert await _forecast_rows(league) == [9301]

    await discard_job(league.bot)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert 9301 in league.channel(PRO_FORECAST).messages
    assert (
        "The Phase 1 forecast of round 3 could not be deleted: delete it by hand "
        f"(https://discord.com/channels/{SERVER_ID}/{PRO_FORECAST}/9301)."
    ) in league.log()


@pytest.mark.parametrize("undone", [
    pytest.param("weather on", id="weather switched back on"),
    pytest.param("season over", id="no season live"),
])
async def test_a_withdrawal_run_after_weather_came_back_on_is_not_due(tmp_path, undone):
    """Pro's round 3 has its Phase 1 forecast (9301) standing. Weather is switched off and the
    queue run only until the withdrawal is asked; before it runs, weather is switched back on, or
    the season is no longer live. The withdrawal is then dropped as not due: no note is sent,
    and 9301 and its record stand."""
    league = await _league(tmp_path)
    await posted_forecast(league, round_id(PRO, 3), 1, 9301)
    await _switch_off(league, run=False)
    for _ in range(50):
        if await _withdrawals(league):
            break
        await run_queue(league.bot, steps=1)
    [withdrawal] = await _withdrawals(league)
    assert withdrawal["state"] == "QUEUED"

    if undone == "weather on":
        await set_module_flag(league.db_path, "weather", True)
    else:
        await league.write("UPDATE seasons SET status = 'COMPLETED', stage = 'COMPLETED' "
                           "WHERE id = ?", SEASON_ID)
    await run_queue(league.bot)

    [withdrawal] = await _withdrawals(league)
    assert withdrawal["state"] == "DROPPED"
    assert _sends(league, PRO_FORECAST) == []
    assert 9301 in league.channel(PRO_FORECAST).messages
    assert await _forecast_rows(league) == [9301]


async def test_a_division_with_no_forecast_channel_set_has_its_forecasts_deleted_with_no_note_named_in_the_log(
    tmp_path,
):
    """Pro's round 3 has its Phase 1 forecast (9301) standing in channel 605, and Pro's forecast
    channel has since been unset. Weather is switched off and the queue runs: no note is sent,
    9301 is still deleted from 605, where it was posted, and its record dropped, and the log
    names Pro and the command that sets its forecast channel, `/weather channel`."""
    league = await _league(tmp_path)
    await posted_forecast(league, round_id(PRO, 3), 1, 9301)
    await league.write("UPDATE divisions SET forecast_channel_id = NULL WHERE id = ?", PRO)

    await _switch_off(league)

    assert await stopped_job(league.db_path) is None
    assert _sends(league, PRO_FORECAST) == []
    assert ("delete", PRO_FORECAST, 9301) in league.events
    assert await _forecast_rows(league) == []
    log = league.log()
    assert "**Pro**" in log and "`/weather channel`" in log
