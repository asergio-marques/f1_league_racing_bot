"""The forecast a division holds for a round (#1206): one at a time, the latest whose draw stands, put up
as it is drawn and taken down a day after the round.

The league is `weather_league`'s: Pro's round 3 is the one round whose weather falls due. When each
phase is drawn is in `test_draw_step.py`, the notice that the forecasts no longer stand in
`test_withdrawn_notice_post.py`, and what holds for every post, whatever its kind, in
`tests/framework/test_poster.py` and the files beside it.
"""
from __future__ import annotations

import io
from datetime import timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import discord
import pytest

from tests.support.change_queue import discard_job, http_error, stopped_job
from tests.support.post_samples import recorded
from tests.support.posts import only_a_picture, start_again
from tests.support.queue_jobs import missing_access
from tests.support.season_league import DIVISIONS, PRO, PRO_ROLE, SEASON_ID, round_id
from tests.support.switches import answer_switch
from tests.support.weather_posts import (
    AM_ROUND,
    FORECAST,
    MENTION,
    ROUND,
    TITLES,
    TRACK,
    amend,
    calculations,
    change,
    come_to,
    division_queue,
    drawn,
    fall_due,
    payload_of,
    pictures_due,
    race_too,
    rearmed,
    said,
    set_channel,
    showing,
    weather_league,
)


async def _refused_and_discarded(env, phase: int) -> None:
    """*phase* falls due while the bot may not post in Pro's forecast channel, and a league admin
    discards its forecast; the bot may then post again."""
    env.pro.fails = missing_access()
    await fall_due(env, phase)
    await discard_job(env.bot, lane=division_queue(PRO))
    env.pro.fails = None


@pytest.mark.parametrize("manner", ["text", "picture"])
async def test_each_forecast_goes_up_as_it_is_drawn_and_the_one_before_it_comes_down(
    tmp_path, monkeypatch, manner,
):
    """Phases 1, 2 and 3 fall due in turn. Each forecast is posted, notifying Pro's role and nobody
    else, and then the one before it is deleted, so that one stands. As text it begins with the
    mention of the role and has its phase's title; as a picture its message says the mention alone."""
    env = await weather_league(tmp_path)
    if manner == "picture":
        pictures_due(env, monkeypatch)

    for phase in (1, 2, 3):
        await fall_due(env, phase)
        [up] = env.pro.posted
        if manner == "picture":
            assert (up.content, up.file) == (MENTION, f"{ROUND}-{phase}.png")
        else:
            assert up.content.startswith(f"{MENTION} ") and TITLES[phase] in up.content
            assert up.file is None

    assert [what for what, _channel, _message in env.events] == [
        "post", "post", "delete", "post", "delete"]
    assert [this.notifies for this in env.pro.tries] == [[PRO_ROLE]] * 3


@pytest.mark.parametrize("phase", [1, 2, 3])
async def test_a_forecast_s_picture_shows_what_its_text_would_say(tmp_path, monkeypatch, phase):
    """Pro's round 3 has a qualifying, then a race. Its *phase* falls due with pictures on. The picture
    is handed the phase's title, the chance of rain Phase 1 drew and, from Phase 2 on, each session
    by name with its weather, and from Phase 3 its slots and how they are summed up."""
    from leaguebot.weather.utils.message_builder import (
        format_rain_probability,
        format_session_weather_type,
        format_slot_sequence,
    )

    env = await weather_league(tmp_path)
    handed = pictures_due(env, monkeypatch)

    await fall_due(env, *range(1, phase + 1))

    values = handed[-1]["values"]
    assert (handed[-1]["round"], handed[-1]["phase"]) == (ROUND, phase)
    assert values.description == TITLES[phase]
    assert values.rain_probability == format_rain_probability((await payload_of(env, 1))["rpc"])
    draws = (await payload_of(env, phase)).get("session_draws", [])
    kind = {1: "", 2: "slot", 3: "slot_type"}[phase]
    assert [(each.label, each.weather_type, tuple(each.slots), each.summary)
            for each in values.sessions] == [
        (label, format_session_weather_type(draw[kind]), tuple(draw.get("slots", ())),
         format_slot_sequence(draw["slots"]) if phase == 3 else None)
        for label, draw in zip(("Qualifying", "Race"), draws)]
    assert len(draws) == (0 if phase == 1 else 2)


@pytest.mark.parametrize("why", ["it cannot be drawn", "Discord refuses it",
                                 "the bot may not attach files", "pictures are off"])
async def test_a_forecast_without_its_picture_goes_up_as_text_at_once(tmp_path, monkeypatch, why):
    """Phase 1 falls due, and its picture cannot be drawn, its template being too small, or is refused
    by Discord as too large, or the bot lacks Attach Files in Pro's forecast channel. The text goes up
    in the same try, and nothing is stuck. One line in the log channel names the round and the phase,
    with the reason: what the drawing gave, that the picture is too large, or the permission missing
    and the channel. Where the league has pictures off, the text goes up and no line is written."""
    env = await weather_league(tmp_path)
    reasons = {"it cannot be drawn": ["the template file is too small"],
               "Discord refuses it": ["too large"],
               "the bot may not attach files": ["Attach Files", env.pro.mention]}
    if why == "it cannot be drawn":
        pictures_due(env, monkeypatch,
                     line=f"⚠️ Weather image — round 3 in **Pro**, phase 1: {reasons[why][0]}")
    elif why == "Discord refuses it":
        pictures_due(env, monkeypatch)
        env.pro.fails = only_a_picture(
            http_error(status=413, text="Request entity too large", code=40005))
    elif why == "the bot may not attach files":
        pictures_due(env, monkeypatch)
        env.pro.permissions_for.return_value = discord.Permissions(
            view_channel=True, send_messages=True)
        env.pro.fails = only_a_picture(missing_access())

    await fall_due(env, 1)

    assert showing(env.pro) == [1]
    assert await stopped_job(env.db_path) is None
    told = [line for line in await said(env) if "Calculation Log" not in line]
    if why == "pictures are off":
        assert told == []
    else:
        [line] = told
        assert "round 3" in line.lower() and "phase 1" in line.lower()
        assert all(reason in line for reason in reasons[why])


async def test_a_host_without_inkscape_is_told_what_puts_the_forecast_s_picture_right(tmp_path):
    """The league has weather's pictures on, and Inkscape, which draws them, is not installed on the
    machine running the bot. Phase 1's forecast goes up as text. One line in the log channel names the
    round and the phase, and says that the host must install Inkscape and that the next forecast then
    has its picture."""
    from leaguebot.image.models.image_module import Problem, RenderOutcome

    absent = "Inkscape is not installed on this host."
    env = await weather_league(tmp_path)
    answer_switch(env.bot.module_service, "images", True)
    env.bot.image_config_service.get_toggles = AsyncMock(return_value={"weather": True})
    env.bot.image_validity_service.template_reports = AsyncMock(return_value={
        "weather_p1_template": SimpleNamespace(valid=True, reason=None)})
    env.bot.image_render_service.render = AsyncMock(return_value=RenderOutcome(
        problem=Problem(kind="CONVERTER_ABSENT", detail=absent)))

    await fall_due(env, 1)

    assert showing(env.pro) == [1]
    assert await recorded(env, FORECAST) == ["UP"]
    [line] = [each for each in await said(env) if absent in each]
    assert "⚠️ Weather image — round 3 in **Pro**, phase 1" in line
    assert ("the host must install it; once it has, the next forecast is posted with its picture"
            in line)


@pytest.mark.parametrize("picture", ["drawn with a stand-in image", "not drawn"])
async def test_what_a_picture_has_to_say_is_told_once_however_often_the_forecast_is_refused(
    tmp_path, monkeypatch, picture,
):
    """Phase 1's picture is drawn with a stand-in for an image the league has not given, or cannot be
    drawn, and its line says so. Pro's forecast channel refuses the forecast, picture and text, try
    after try; where the picture was not drawn, the notice of the stuck forecast says that too. Two
    hours later the channel takes it, as the picture where there is one. The picture's own line is in
    the log channel once."""
    line = f"⚠️ Weather image — round 3 in **Pro**, phase 1: {picture}"
    env = await weather_league(tmp_path)

    async def _attach(*_args, **_kwargs):
        file = discord.File(io.BytesIO(b"png"), filename="forecast.png")
        return (file if picture != "not drawn" else None), (line,)

    monkeypatch.setattr(env.bot.image_drawing, "attach_forecast", _attach)
    env.pro.fails = missing_access()
    await fall_due(env, 1)
    await come_to(env, days=4, hours=23)
    await come_to(env, days=4, hours=22, minutes=30)
    if picture == "not drawn":
        assert any("picture could not be drawn" in each for each in await said(env)
                   if line not in each)

    env.pro.fails = None
    await come_to(env, days=4, hours=22)

    [up] = env.pro.posted
    assert up.file == (None if picture == "not drawn" else "forecast.png")
    assert len([each for each in await said(env) if line in each]) == 1


async def test_a_forecast_takes_down_whichever_earlier_one_is_up(tmp_path):
    """#1025: Phase 1's forecast is up. Phase 2's is refused, and a league admin discards it: Phase 1's
    stays. Phase 3's then goes up, and Phase 1's comes down after it."""
    env = await weather_league(tmp_path)
    await fall_due(env, 1)
    await _refused_and_discarded(env, 2)
    assert showing(env.pro) == [1]

    await fall_due(env, 3)

    assert showing(env.pro) == [3]
    assert [what for what, _channel, _message in env.events] == ["post", "post", "delete"]


async def test_a_replaced_forecast_that_cannot_be_deleted_is_named_by_its_own_phase(tmp_path):
    """Phase 2's forecast has replaced Phase 1's, which Discord refuses to delete, and a league admin
    discards that deletion. The log channel's line names the Phase 1 forecast of round 3, which is
    the one left up, and not Phase 2's."""
    env = await weather_league(tmp_path)
    await fall_due(env, 1)
    env.pro.fails_delete = missing_access()
    await fall_due(env, 2)
    assert showing(env.pro) == [1, 2]

    await discard_job(env.bot, lane=division_queue(PRO))

    [line] = [each.lower() for each in await said(env) if "| Discarded" in each]
    assert "phase 1 forecast of round 3" in line and "phase 2" not in line


@pytest.mark.parametrize("given, hours_before, away, left, discarded", [
    pytest.param((1, 2), 24, {"days": 4}, 1, False, id="Phase 1, which Phase 2 had replaced"),
    pytest.param((1, 2, 3), 1, {"days": 1}, 2, False, id="Phase 2, which Phase 3 had replaced"),
    pytest.param((1, 2), 24, {"days": 4}, 1, True, id="Phase 1, which had been discarded"),
])
async def test_a_round_moved_later_gets_back_the_latest_forecast_that_still_holds(
    tmp_path, given, hours_before, away, left, discarded,
):
    """#1024: the round is moved later, so that its latest forecast no longer holds and the one before
    it does. That one had been deleted when it was replaced, or a league admin had discarded it. The
    latest comes down, and the one before goes up with the figures it had, showing the mention of
    Pro's role and notifying nobody. The notice that the forecasts no longer stand is beside it."""
    from leaguebot.weather.utils.message_builder import forecast_text

    env = await weather_league(tmp_path)
    if discarded:
        await _refused_and_discarded(env, 1)
        await fall_due(env, *given[1:])
    else:
        await fall_due(env, *given)
    await come_to(env, hours=hours_before)
    drew = await payload_of(env, left)

    await amend(env, **away)

    assert sorted(map(str, showing(env.pro))) == [str(left), "withdrawn"]
    [again] = [each for each in env.pro.posted if TITLES[left] in each.content]
    assert again.content == forecast_text(left, PRO_ROLE, drew)
    [*_, sent] = [this for this in env.pro.tries if this.content == again.content]
    assert sent.notifies == []
    assert await payload_of(env, left) == drew


async def test_a_discarded_forecast_comes_back_only_with_a_rearming(tmp_path):
    """Phase 1's forecast is refused, and a league admin discards it. Neither a restart nor an
    amendment that withdraws nothing, here an hour later, puts it up. Armed again, the round has it
    back, notifying nobody."""
    env = await weather_league(tmp_path)
    await _refused_and_discarded(env, 1)
    await come_to(env, days=4)
    await start_again(env)
    await amend(env, days=4, hours=1)
    assert showing(env.pro) == []

    await rearmed(env)

    assert showing(env.pro) == [1]
    assert env.pro.tries[-1].notifies == []


@pytest.mark.parametrize("how", ["the bot was off", "the round is brought forward"])
async def test_of_several_phases_due_at_once_only_the_latest_is_posted(tmp_path, how):
    """Nothing was given yet, and an hour before the race all three phases are due: the bot had been
    off since before the first, or the round is brought forward. Each is drawn and logged, in order,
    and the last alone is posted, so that the drivers are notified once."""
    env = await weather_league(tmp_path)
    if how == "the bot was off":
        env.clock.now = env.race - env.before[3] / 2
        await start_again(env)
    else:
        await amend(env, hours=1)

    assert await drawn(env) == await calculations(env) == [1, 2, 3]
    assert showing(env.pro) == [3]
    assert [this.notifies for this in env.pro.tries] == [[PRO_ROLE]]


async def test_a_forecast_still_stuck_as_the_race_starts_is_never_posted(tmp_path):
    """Phase 2's forecast is up, and Phase 3's is refused until the race has started. It is then
    dropped, and nothing is stuck any more. Phase 2's stays up."""
    env = await weather_league(tmp_path)
    await fall_due(env, 1, 2)
    env.pro.fails = missing_access()
    await fall_due(env, 3)
    assert await stopped_job(env.db_path, division_queue(PRO)) is not None

    env.pro.fails = None
    await come_to(env, minutes=0)

    assert await stopped_job(env.db_path) is None
    assert showing(env.pro) == [2]
    assert await drawn(env) == [1, 2, 3]


async def test_a_forecast_stuck_as_its_draw_is_withdrawn_is_never_posted(tmp_path):
    """Phase 1 is drawn, and Pro's forecast channel refuses its forecast. The round is moved to eight days
    away, so that the draw no longer stands. The channel takes posts again: the forecast is not
    posted, and nothing is stuck."""
    env = await weather_league(tmp_path)
    env.pro.fails = missing_access()
    await fall_due(env, 1)
    await come_to(env, days=4)
    assert await stopped_job(env.db_path, division_queue(PRO)) is not None
    await amend(env, days=8)

    env.pro.fails = None
    await come_to(env, days=7)

    assert 1 not in showing(env.pro)
    assert await drawn(env) == []
    assert await stopped_job(env.db_path) is None


async def test_a_discarded_forecast_whose_phase_falls_due_again_goes_up(tmp_path, monkeypatch):
    """Phase 1's forecast is refused, and a league admin discards it. Four days before the race the
    round is moved to eight days away, so that its draw is withdrawn, and Phase 1's new moment then
    comes. The chance of rain drawn is the same as before, so that the forecast reads word for word
    like the one discarded. It goes up all the same, notifying Pro's role."""
    monkeypatch.setattr("random.betavariate", lambda _alpha, _beta: 0.42)
    env = await weather_league(tmp_path)
    await _refused_and_discarded(env, 1)
    discarded, drew = env.pro.tries[0].content, await payload_of(env, 1)
    await come_to(env, days=4)
    await amend(env, days=8)
    assert 1 not in showing(env.pro)

    await fall_due(env, 1)

    assert showing(env.pro) == [1]
    assert (env.pro.tries[-1].content, env.pro.tries[-1].notifies) == (discarded, [PRO_ROLE])
    assert await payload_of(env, 1) == drew


@pytest.mark.parametrize("latest, ended, bot_is", [
    (1, "raced", "running"),
    (1, "no session held", "running"),
    (3, "raced", "running"),
    (3, "no session held", "running"),
    (3, "raced", "off"),
])
async def test_the_forecast_up_comes_down_a_day_after_the_round(tmp_path, latest, ended, bot_is):
    """The round's latest forecast is that of Phase 1, a league admin having discarded the later ones,
    or of Phase 3. The round is raced, or ends cancelled because none of its sessions was held. The
    forecast stays up until 24 hours after the round's start, and is then deleted. Where the bot is
    off as those 24 hours end, the forecast is deleted once it starts, six hours later."""
    env = await weather_league(tmp_path)
    await fall_due(env, 1)
    for phase in (2, 3):
        if latest == 1:
            await _refused_and_discarded(env, phase)
        else:
            await fall_due(env, phase)
    await come_to(env, hours=-2)
    if ended == "raced":
        await change(env, "UPDATE rounds SET status = 'AWAITING_REPORT_VERDICTS' WHERE id = ?", ROUND)
    else:
        await change(env, "UPDATE rounds SET status = 'CANCELLED', not_held = 1 WHERE id = ?", ROUND)

    await come_to(env, hours=-23, minutes=-59)
    assert [each for each in showing(env.pro) if each != "note"] == [latest]

    if bot_is == "off":
        env.clock.now = env.race + timedelta(hours=30)
        await start_again(env)
    else:
        await come_to(env, hours=-24)
    assert showing(env.pro) == []


async def test_a_forecast_with_no_channel_is_dropped_as_the_race_starts(tmp_path):
    """Pro has no forecast channel as Phase 1 falls due. The phase is drawn, and its forecast waits. An
    hour after the race has started `/weather channel` is run: the forecast does not go up, and
    nothing is stuck."""
    env = await weather_league(tmp_path)
    await env.league.write("UPDATE divisions SET forecast_channel_id = NULL WHERE id = ?", PRO)
    await fall_due(env, 1)
    assert await drawn(env) == [1]

    await come_to(env, hours=-1)
    await set_channel(env, DIVISIONS[PRO][3].forecast)

    assert env.pro.tries == []
    assert await stopped_job(env.db_path) is None


async def test_a_forecast_too_long_for_one_message_is_one_forecast(tmp_path):
    """The round's circuit has a name of some 1,900 characters, so that Phase 1's forecast takes
    several messages. All are of the one forecast: its record holds each, and when Phase 2's goes up
    they all come down."""
    env = await weather_league(tmp_path)
    long_name = TRACK + " " + "x" * 1900
    await env.league.write("UPDATE tracks SET name = ? WHERE name = ?", long_name, TRACK)
    await env.league.write("UPDATE rounds SET track_name = ? WHERE id = ?", long_name, ROUND)
    await fall_due(env, 1)
    parts = [message.id for message in env.pro.posted]
    assert len(parts) > 1 and TITLES[1] in env.pro.posted[0].content
    [record] = await env.league.rows("SELECT * FROM posts WHERE kind = ?", FORECAST)
    assert record["message_ids"] == str(parts)

    await fall_due(env, 2)

    left = [message.id for message in env.pro.posted]
    assert left and not set(left) & set(parts)


async def test_a_stuck_forecast_holds_back_its_own_division_alone(tmp_path):
    """Pro's round 3 and round 4 and Am's round 3 are raced at the same time. Pro's forecast channel
    refuses posts. Am's forecast goes up, a change to the league is saved, and Pro's two wait. Once
    Pro's channel takes posts, both go up, a minute later."""
    env = await weather_league(tmp_path)
    await race_too(env, round_id(PRO, 4))
    await race_too(env, AM_ROUND)
    env.pro.fails = missing_access()

    await fall_due(env, 1)
    await change(env, "UPDATE divisions SET name = 'Amateur' WHERE name = 'Am'")

    assert showing(env.am) == [1] and showing(env.pro) == []
    assert {this.content for this in env.pro.tries} == {env.pro.tries[0].content}
    assert await env.league.rows("SELECT 1 FROM divisions WHERE name = 'Amateur'")

    env.pro.fails = None
    await come_to(env, days=4, hours=23, minutes=59)
    assert showing(env.pro) == [1, 1]


@pytest.mark.parametrize("sql, value, mention", [
    pytest.param("UPDATE rounds SET round_number = ? WHERE id = ?", (7, ROUND), MENTION,
                 id="the round's number"),
    pytest.param("UPDATE divisions SET mention_role_id = ? WHERE id = ?", (899, PRO), "<@&899>",
                 id="the division's role"),
])
async def test_a_forecast_up_is_edited_where_what_it_shows_changes(
    tmp_path, monkeypatch, sql, value, mention,
):
    """Phase 1's forecast is up as a picture. The round's number changes from 3 to 7, or Pro's role is
    replaced. The same message is edited, its picture drawn afresh where the number changed and its
    mention that of the role Pro now has. Nothing is posted, so nobody is notified."""
    env = await weather_league(tmp_path)
    handed = pictures_due(env, monkeypatch)
    await fall_due(env, 1)
    [before] = [message.id for message in env.pro.posted]

    await change(env, sql, *value)

    [up] = env.pro.posted
    assert (up.id, up.content, up.file) == (before, mention, f"{ROUND}-1.png")
    assert [what for what, _channel, _message in env.events] == ["post", "edit"]
    assert len(handed) == 2 or mention != MENTION


async def test_a_bug_in_one_round_s_forecast_leaves_it_and_the_others_alone(tmp_path):
    """Phase 1's forecast of Pro's round 3 is up, and what was drawn for it can no longer be read. Am's
    round 3 then falls due, and more is saved. Pro's forecast stays as it is, Am's goes up, every save
    is made, and one line in the log channel says so, naming Pro's round 3."""
    env = await weather_league(tmp_path)
    await fall_due(env, 1)
    before = len(await said(env))

    await change(env, "UPDATE phase_results SET payload = 'not JSON' WHERE round_id = ?", ROUND)
    await race_too(env, AM_ROUND)
    await change(env, "UPDATE divisions SET name = 'Amateur' WHERE name = 'Am'")

    assert (showing(env.pro), showing(env.am)) == ([1], [1])
    assert len(env.pro.tries) == 1
    assert await env.league.rows("SELECT 1 FROM divisions WHERE name = 'Amateur'")
    [line] = [each for each in (await said(env))[before:] if "Pro" in each]
    assert "round 3" in line
    assert await stopped_job(env.db_path) is None


async def test_no_weather_is_given_before_the_placements_are_confirmed(tmp_path):
    """The season is still in Placements as Phase 1's moment comes. Nothing is drawn or posted. A day
    later the round is moved to eight days away, and the placements are confirmed, every phase being
    still to come: nothing is given yet. Phase 1 is drawn and posted at its new moment."""
    env = await weather_league(tmp_path)
    await env.league.write(
        "UPDATE seasons SET status = 'SETUP', stage = 'PLACEMENTS' WHERE id = ?", SEASON_ID)
    await fall_due(env, 1)
    await come_to(env, days=4)
    assert await drawn(env) == showing(env.pro) == []

    env.race = env.clock.now + timedelta(days=8)
    await change(env, "UPDATE rounds SET scheduled_at = ? WHERE id = ?",
                 env.race.astimezone(timezone.utc).isoformat(), ROUND)
    await change(
        env, "UPDATE seasons SET status = 'ACTIVE', stage = 'ONGOING' WHERE id = ?", SEASON_ID)
    assert await drawn(env) == showing(env.pro) == []

    await fall_due(env, 1)
    assert await drawn(env) == showing(env.pro) == [1]


async def test_a_round_whose_date_cannot_be_read_is_named_once_and_stops_no_other(tmp_path):
    """AM's round 3 holds a date that cannot be read. Saves follow while Pro's Phase 1 falls due. The
    log channel names AM's round once, and Pro's forecast is drawn and posted."""
    env = await weather_league(tmp_path)
    await change(env, "UPDATE rounds SET scheduled_at = 'not a date' WHERE id = ?", AM_ROUND)

    await fall_due(env, 1)

    assert showing(env.pro) == await drawn(env) == [1]
    assert await drawn(env, AM_ROUND) == showing(env.am) == []
    [line] = [each for each in await said(env) if "stopped it working out" in each]
    assert "the forecast of round 3 in **Am**" in line


async def test_a_fault_in_reading_every_forecast_names_them_as_a_league_reads_them(
    tmp_path, monkeypatch,
):
    """Reading the forecasts fails on a fault of the bot's own as Pro's Phase 1 falls due. The log
    channel's line calls them "the forecasts", and shows no name of the bot's own for them."""
    from leaguebot.weather.services.forecast_post import ForecastPost

    env = await weather_league(tmp_path)

    async def broken(*_args):
        raise RuntimeError("a fault in reading them")

    monkeypatch.setattr(ForecastPost, "read", broken)
    await fall_due(env, 1)

    [line] = [each for each in await said(env) if "stopped it working out" in each]
    assert "stopped it working out the forecasts, so" in line
