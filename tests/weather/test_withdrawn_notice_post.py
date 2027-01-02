"""The notice that the forecasts posted for a round no longer stand (#1206): put up where an amendment
withdraws one, kept until a forecast given after the amendment is up, and replaced by the notice of a
later amendment.

The league is `weather_league`'s: Pro's round 3 is the one round whose weather falls due. Which
forecast stands beside the notice is in `test_forecast_post.py`, and what a cancellation, the module
switched off and the end of a season do with it in `test_weather_off_and_over.py`.
"""
from __future__ import annotations

import pytest

from leaguebot.utils.messages import discord_ts
from tests.support.change_queue import discard_job, run_queue
from tests.support.posts import start_again
from tests.support.queue_jobs import missing_access
from tests.support.season_league import PRO, PRO_ROLE, amend_round
from tests.support.weather_posts import (
    MENTION,
    ROUND,
    TITLES,
    TRACK,
    amend,
    change,
    come_to,
    division_queue,
    fall_due,
    pictures_due,
    rearmed,
    showing,
    weather_league,
)

OTHER_TRACK = "Bahrain International Circuit"
FOLLOWS = "An updated forecast will be posted automatically."
NONE_FOLLOWS = "It is now a mystery round, so no updated forecast will be posted."


def _notice(called: str, *lines: str, mention: str = f"{MENTION} ") -> str:
    """The notice, word for word, of the round *called* so, the *lines* saying what changed and what
    follows."""
    return "\n".join([
        f"{mention}⚠️ **Weather Forecast Invalidated**",
        f"{called} has been amended, and the forecasts posted for it no longer stand.", *lines])


async def _withdrawn(env) -> None:
    """Phase 1's forecast goes up, and a day later the round is moved to eight days away: the forecast
    comes down, and the notice alone is up."""
    await fall_due(env, 1)
    await come_to(env, days=4)
    await amend(env, days=8)
    assert showing(env.pro) == ["withdrawn"]


async def _refused_and_discarded(env) -> None:
    """A league admin discards the post Pro's forecast channel refused; the bot may then post again."""
    await discard_job(env.bot, lane=division_queue(PRO))
    env.pro.fails = None


@pytest.mark.parametrize("league_has", ["pictures off", "pictures on", "no role for Pro"])
async def test_a_withdrawn_forecast_gives_way_to_the_notice(tmp_path, monkeypatch, league_has):
    """Phase 1's forecast is up, as a picture where the league has them on. The round is moved to eight
    days away and given another circuit. The forecast comes down, and the notice goes up: text in
    either case, it begins with the mention of Pro's role, notifies that role alone, and lists the
    circuit and the date, old and new. Where Pro has no role set, it mentions and notifies nobody."""
    env = await weather_league(tmp_path)
    if league_has == "no role for Pro":
        await env.league.write("UPDATE divisions SET mention_role_id = 0 WHERE id = ?", PRO)
    if league_has == "pictures on":
        pictures_due(env, monkeypatch)
    await fall_due(env, 1)
    await come_to(env, days=4)
    was = env.race

    await amend(env, track=OTHER_TRACK, days=8)

    [up] = env.pro.posted
    assert up.file is None
    assert up.content == _notice(
        f"Round 3 ({OTHER_TRACK})", f"**Track:** {TRACK} → {OTHER_TRACK}",
        f"**Date:** {discord_ts(was)} → {discord_ts(env.race)}", FOLLOWS,
        mention="" if league_has == "no role for Pro" else f"{MENTION} ")
    assert env.pro.tries[-1].notifies == ([] if league_has == "no role for Pro" else [PRO_ROLE])


async def test_the_notice_names_the_round_by_the_number_its_amendment_gives_it(tmp_path):
    """Phase 1's forecast is up, and the round is moved past round 4, so that it becomes round 4. The
    forecast comes down, and the notice calls it round 4 and names the date alone."""
    env = await weather_league(tmp_path)
    await fall_due(env, 1)
    await come_to(env, days=4)
    was = env.race

    await amend(env, days=400)

    [numbered] = await env.league.rows("SELECT round_number FROM rounds WHERE id = ?", ROUND)
    assert numbered["round_number"] == 4
    assert [each.content for each in env.pro.posted] == [_notice(
        f"Round 4 ({TRACK})", f"**Date:** {discord_ts(was)} → {discord_ts(env.race)}", FOLLOWS)]


async def test_the_notice_stays_beside_a_forecast_posted_again_until_the_next_is_given(tmp_path):
    """#1024: Phases 1 and 2 were given, and a day before the race the round is moved to four days away,
    so that Phase 1's forecast is posted again with the notice beside it. Both are there after a
    restart and up to Phase 2's new moment. Phase 2's forecast then goes up, and both come down after
    it."""
    env = await weather_league(tmp_path)
    await fall_due(env, 1, 2)
    await come_to(env, hours=24)
    await amend(env, days=4)
    await start_again(env)
    await come_to(env, days=2, minutes=1)
    assert sorted(map(str, showing(env.pro))) == ["1", "withdrawn"]
    before = len(env.events)

    await fall_due(env, 2)

    assert showing(env.pro) == [2]
    assert [what for what, _channel, _message in env.events[before:]] == ["post", "delete", "delete"]


@pytest.mark.parametrize("amended", ["circuit", "format", "date"])
async def test_a_later_amendment_replaces_the_notice(tmp_path, amended):
    """The notice is up, and no forecast. The round is amended again: its circuit, its format or its
    date. A new notice goes up, naming that change alone and notifying Pro's role again, and the one
    before it comes down after it."""
    env = await weather_league(tmp_path)
    await _withdrawn(env)
    was, before = env.race, len(env.events)

    track, how, line = {
        "circuit": (OTHER_TRACK, {"track": OTHER_TRACK},
                    lambda: f"**Track:** {TRACK} → {OTHER_TRACK}"),
        "format": (TRACK, {"format": "SPRINT"}, lambda: "**Format:** Normal → Sprint"),
        "date": (TRACK, {"days": 9},
                 lambda: f"**Date:** {discord_ts(was)} → {discord_ts(env.race)}"),
    }[amended]
    await amend(env, **how)

    [up] = env.pro.posted
    assert up.content == _notice(f"Round 3 ({track})", line(), FOLLOWS)
    assert [what for what, _channel, _message in env.events[before:]] == ["post", "delete"]
    assert env.pro.tries[-1].notifies == [PRO_ROLE]


async def test_a_later_amendment_replaces_the_notice_beside_a_forecast_too(tmp_path):
    """Phase 1's forecast stands again beside the notice. The round is moved an hour later, which
    withdraws nothing. The forecast stays as it is, and a new notice, naming the date alone and
    notifying Pro's role, replaces the first."""
    env = await weather_league(tmp_path)
    await fall_due(env, 1, 2)
    await come_to(env, hours=24)
    await amend(env, days=4)
    was = env.race
    [forecast] = [each for each in env.pro.posted if TITLES[1] in each.content]
    [first] = [each for each in env.pro.posted if each is not forecast]

    await amend(env, days=4, hours=1)

    assert forecast in env.pro.posted and first not in env.pro.posted
    [notice] = [each for each in env.pro.posted if each is not forecast]
    assert notice.content == _notice(
        f"Round 3 ({TRACK})", f"**Date:** {discord_ts(was)} → {discord_ts(env.race)}", FOLLOWS)
    assert env.pro.tries[-1].notifies == [PRO_ROLE]


async def test_an_amendment_that_changes_nothing_by_the_time_it_runs_leaves_the_notice(tmp_path):
    """The notice is up, and no forecast. A league admin confirms an amendment of the round to another
    circuit, and the round has been given that circuit by the time it runs, so that it changes
    nothing. The notice stays as it is, and nothing is posted."""
    env = await weather_league(tmp_path)
    await _withdrawn(env)
    [notice], tried = env.pro.posted, len(env.pro.tries)

    press = await amend_round(env.league, "Pro", 3, track=OTHER_TRACK)
    assert press is not None
    await env.league.write("UPDATE rounds SET track_name = ? WHERE id = ?", OTHER_TRACK, ROUND)
    await run_queue(env.bot)

    assert env.pro.posted == [notice]
    assert len(env.pro.tries) == tried


async def test_the_notice_stays_up_where_the_next_forecast_is_not(tmp_path):
    """The notice is up as Phase 1 falls due again. Its forecast is refused, and the notice stays; a
    league admin discards the forecast, and it still stays. Phase 2's goes up, and the notice comes
    down."""
    env = await weather_league(tmp_path)
    await _withdrawn(env)
    env.pro.fails = missing_access()
    await fall_due(env, 1)
    assert showing(env.pro) == ["withdrawn"]
    await _refused_and_discarded(env)
    await start_again(env)
    assert showing(env.pro) == ["withdrawn"]

    await fall_due(env, 2)

    assert showing(env.pro) == [2]


async def test_a_round_made_a_mystery_round_has_a_notice_that_promises_nothing(tmp_path):
    """Phase 1's forecast is up, and the round is made a mystery round and moved to eight days away. The
    notice names the date and the format, and says that no updated forecast will be posted. Moved
    again, to nine days away, the round gets a new one naming the date alone. The mystery notice then
    goes up at Phase 1's moment, and the notice comes down. Moved once more, the round has the mystery
    notice alone, and nothing more is posted."""
    env = await weather_league(tmp_path)
    await fall_due(env, 1)
    await come_to(env, days=4)
    first = env.race
    await amend(env, format="MYSTERY", days=8)
    second = env.race
    assert [each.content for each in env.pro.posted] == [_notice(
        "Round 3 (Mystery)", f"**Date:** {discord_ts(first)} → {discord_ts(second)}",
        "**Format:** Normal → Mystery", NONE_FOLLOWS)]

    await amend(env, days=9)
    assert [each.content for each in env.pro.posted] == [_notice(
        "Round 3 (Mystery)", f"**Date:** {discord_ts(second)} → {discord_ts(env.race)}",
        NONE_FOLLOWS)]

    await fall_due(env, 1)
    assert showing(env.pro) == ["mystery"]
    tries = len(env.pro.tries)
    await amend(env, days=7)
    await fall_due(env, 1)
    assert showing(env.pro) == ["mystery"] and len(env.pro.tries) == tries


async def test_a_round_made_a_mystery_round_within_phase_1_s_deadline_is_told_before_its_mystery_notice(
    tmp_path,
):
    """The notice is up, and no forecast: Phase 1's was withdrawn as the round was moved to eight days
    away. The round is then made a mystery round and moved to four days away, which is past Phase 1's
    moment, so that its mystery notice is due at once. Pro's forecast channel is sent a new notice that
    the forecasts no longer stand, saying that none will follow, and then the mystery notice. Both
    notices that they no longer stand come down, and the mystery notice alone is left.

    A round whose Phase 1 draw still stands at its new moment cannot be made a mystery round
    [WTH-AMD-002], so its forecasts are withdrawn by an amendment of their own first."""
    env = await weather_league(tmp_path)
    await _withdrawn(env)
    first, tries = env.race, len(env.pro.tries)

    await amend(env, format="MYSTERY", days=4)

    told, mystery = env.pro.tries[tries:]
    assert told.content == _notice(
        "Round 3 (Mystery)", f"**Date:** {discord_ts(first)} → {discord_ts(env.race)}",
        "**Format:** Normal → Mystery", NONE_FOLLOWS)
    assert TITLES["mystery"] in mystery.content
    assert showing(env.pro) == ["mystery"]


async def test_a_discarded_notice_comes_back_only_with_a_rearming(tmp_path):
    """Pro's forecast channel refuses posts as the round is moved to eight days away, and a league admin
    discards the notice. Neither a restart nor moving the round again, which withdraws nothing, puts
    one up. Armed again, the round has it, notifying nobody."""
    env = await weather_league(tmp_path)
    await fall_due(env, 1)
    await come_to(env, days=4)
    env.pro.fails = missing_access()
    await amend(env, days=8)
    await _refused_and_discarded(env)
    await start_again(env)
    await amend(env, days=9)
    assert showing(env.pro) == []

    await rearmed(env)

    assert showing(env.pro) == ["withdrawn"]
    assert env.pro.tries[-1].notifies == []


async def test_a_notice_still_stuck_as_the_race_starts_promises_nothing(tmp_path):
    """The notice is refused until the race has started. It then goes up, naming the date, and no longer
    says that an updated forecast will be posted."""
    env = await weather_league(tmp_path)
    await fall_due(env, 1)
    await come_to(env, days=4)
    was = env.race
    env.pro.fails = missing_access()
    await amend(env, days=8)
    await come_to(env, hours=1)
    env.pro.fails = None

    await come_to(env, hours=-1)

    assert [each.content for each in env.pro.posted] == [_notice(
        f"Round 3 ({TRACK})", f"**Date:** {discord_ts(was)} → {discord_ts(env.race)}")]


@pytest.mark.parametrize("sql, value, number, mention", [
    pytest.param("UPDATE rounds SET round_number = ? WHERE id = ?", (7, ROUND), 7, MENTION,
                 id="the round's number"),
    pytest.param("UPDATE divisions SET mention_role_id = ? WHERE id = ?", (899, PRO), 3, "<@&899>",
                 id="the division's role"),
])
async def test_the_notice_up_is_edited_where_the_round_s_number_changes(
    tmp_path, sql, value, number, mention,
):
    """The notice is up. The round's number changes from 3 to 7, or Pro's role is replaced. The same
    message is edited to name round 7, or to begin with the mention of the role Pro now has, the rest
    of it as it was. Nothing is posted, so nobody is notified."""
    env = await weather_league(tmp_path)
    await _withdrawn(env)
    [up] = env.pro.posted
    was, before = up.content, len(env.events)

    await change(env, sql, *value)

    assert env.pro.posted == [up]
    assert up.content == was.replace("Round 3", f"Round {number}").replace(MENTION, mention)
    assert [what for what, _channel, _message in env.events[before:]] == ["edit"]


async def test_the_notice_still_up_comes_down_a_day_after_the_round(tmp_path):
    """The notice is up, and a league admin discards the forecast of every phase after it. It stays up
    through the race, comes down 24 hours after the round's start, and a restart does not bring it
    back."""
    env = await weather_league(tmp_path)
    await _withdrawn(env)
    for phase in (1, 2, 3):
        env.pro.fails = missing_access()
        await fall_due(env, phase)
        await _refused_and_discarded(env)
    await change(env, "UPDATE rounds SET status = 'AWAITING_REPORT_VERDICTS' WHERE id = ?", ROUND)
    await come_to(env, hours=-23, minutes=-59)
    assert showing(env.pro) == ["withdrawn"]

    await come_to(env, hours=-24)
    await start_again(env)

    assert showing(env.pro) == []
