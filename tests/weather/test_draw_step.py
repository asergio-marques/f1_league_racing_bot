"""Weather's three phases drawn as their moments come (#1206): each once, recorded and logged in one
save, the earlier before the later, and never held up by a post.

The league is `weather_league`'s: Pro's round 3 is the one round whose weather falls due. What is
posted of a draw is in `test_forecast_post.py`, and the draws themselves, number by number, in
`test_phase1_draw.py` to `test_phase3_draw.py`.
"""
from __future__ import annotations

from datetime import timedelta

import pytest

from tests.support.change_queue import discard_job, stopped_job
from tests.support.posts import start_again, step_states
from tests.support.queue_jobs import missing_access
from tests.support.season_league import PRO
from tests.support.weather_posts import (
    ROUND,
    TRACK,
    amend,
    breaking_draws,
    calculations,
    come_to,
    division_queue,
    drawn,
    fall_due,
    phase_subject,
    rearmed,
    said,
    showing,
    weather_league,
)

@pytest.mark.parametrize("horizons", [
    pytest.param((5, 2, 2), id="the deadlines as they come"),
    pytest.param((7, 3, 4), id="the league's own deadlines"),
])
async def test_each_phase_is_drawn_once_as_its_moment_comes_whatever_is_stuck(tmp_path, horizons):
    """The bot may not post in Pro's forecast channel, so the first forecast is stuck. Each phase is
    drawn at the league's deadline for it all the same, not a minute before, once, with its
    calculation in the log channel."""
    env = await weather_league(tmp_path, horizons=horizons)
    env.pro.fails = missing_access()

    for phase, before in env.before.items():
        await come_to(env, hours=before.total_seconds() / 3600, minutes=1)
        assert await drawn(env) == list(range(1, phase))
        await fall_due(env, phase, phase)
        assert await drawn(env) == await calculations(env) == list(range(1, phase + 1))
        assert await step_states(env, phase_subject(ROUND, phase)) == ["DONE"]

    assert await stopped_job(env.db_path, division_queue(PRO)) is not None


@pytest.mark.parametrize("horizons, hours, mystery, phases, shows", [
    pytest.param((7, 2, 2), 144, False, [1], [1],
                 id="overdue by the league's longer deadline"),
    pytest.param((3, 2, 2), 96, False, [], [], id="not yet due by the league's shorter deadline"),
    pytest.param((7, 3, 12), 6, False, [1, 2, 3], [3],
                 id="every deadline of the league's passed"),
    pytest.param(None, 96, False, [1], [1],
                 id="no deadline set, so the usual ones"),
    pytest.param((7, 3, 12), 6, True, [], ["mystery"],
                 id="a mystery round"),
])
async def test_a_restart_gives_what_fell_due_by_the_league_s_own_deadlines(
    tmp_path, horizons, hours, mystery, phases, shows,
):
    """The bot was off since before anything of round 3 was due, and starts again so many *hours* before
    the race. It draws and logs each phase whose deadline, as the league has set it, has passed, and no
    other, and the last is up; of a mystery round only the notice is. A restart once judged every
    league by the usual 5 days, 2 days and 2 hours, whatever it had set (#111)."""
    env = await weather_league(tmp_path, mystery=mystery, horizons=horizons or (5, 2, 2))
    if horizons is None:
        await env.league.write("DELETE FROM weather_pipeline_config")
    env.clock.now = env.race - timedelta(hours=hours)

    await start_again(env)

    assert await drawn(env) == await calculations(env) == phases
    assert showing(env.pro) == shows


async def test_a_draw_that_cannot_be_saved_leaves_nothing_behind_and_is_made_after_a_restart(
    tmp_path, monkeypatch,
):
    """A fault in the bot strikes once Phase 1's draw has been written and before its save ends.
    There is no draw, no calculation in the log channel and no forecast, and the log channel names the
    phase and the round that are stuck. The fault mended, the phase is drawn when the bot next starts,
    once."""
    env = await weather_league(tmp_path)
    fails = breaking_draws(monkeypatch)
    fails[1] = RuntimeError("a fault in recording the draw")
    await fall_due(env, 1)
    assert await stopped_job(env.db_path, division_queue(PRO)) is not None
    assert await drawn(env) == await calculations(env) == showing(env.pro) == []
    assert any("phase 1" in line.lower() and "round 3" in line.lower() for line in await said(env))

    fails.clear()
    await start_again(env)

    assert await drawn(env) == await calculations(env) == showing(env.pro) == [1]


@pytest.mark.parametrize("what_comes, given", [
    pytest.param("the next phase falls due", [1, 2], id="the next phase falls due"),
    pytest.param("the round is amended", [1], id="the round is amended"),
    pytest.param("the round is armed again", [1], id="the round is armed again"),
    pytest.param("the bot is started again", [1], id="the bot is started again"),
])
async def test_a_discarded_draw_is_made_when_the_league_next_needs_it(
    tmp_path, monkeypatch, what_comes, given,
):
    """Phase 1's draw is stuck on a fault in the bot, and a league admin discards it. Time alone does
    not bring it back. It is drawn when Phase 2 falls due, before Phase 2 and logged before it; when
    the round is amended, here an hour later; when it is armed again; or when the bot next starts."""
    env = await weather_league(tmp_path)
    fails = breaking_draws(monkeypatch)
    fails[1] = RuntimeError("a fault in recording the draw")
    await fall_due(env, 1)
    await discard_job(env.bot, lane=division_queue(PRO))
    fails.clear()
    await come_to(env, days=4)
    assert await drawn(env) == []

    if what_comes == "the next phase falls due":
        await fall_due(env, 2)
    elif what_comes == "the round is amended":
        await amend(env, days=4, hours=1)
    elif what_comes == "the round is armed again":
        await rearmed(env)
    else:
        await start_again(env)

    assert await drawn(env) == await calculations(env) == given
    assert showing(env.pro) == given[-1:]


async def test_a_discarded_later_draw_lets_the_earlier_forecast_go_up_at_once(
    tmp_path, monkeypatch,
):
    """The bot is off until Phases 1 and 2 are both due. Phase 1 is drawn, and Phase 2's draw is
    stuck on a fault in the bot, so Phase 1's forecast waits. A league admin discards the draw, and
    nothing else is saved. Phase 1's forecast goes up at once."""
    env = await weather_league(tmp_path)
    fails = breaking_draws(monkeypatch)
    fails[2] = RuntimeError("a fault in recording the draw")
    await fall_due(env, 2)
    assert await drawn(env) == [1] and showing(env.pro) == []

    await discard_job(env.bot, lane=division_queue(PRO))

    assert showing(env.pro) == [1]


@pytest.mark.parametrize("blocking, value, line", [
    pytest.param("UPDATE rounds SET track_name = 'Nowhere Circuit' WHERE id = ?", ROUND,
                 "Phase 1 BLOCKED for round 3 in **Pro** (Nowhere Circuit)", id="unknown circuit"),
    pytest.param("UPDATE tracks SET sigma = 0.9 WHERE name = ?", TRACK,
                 f"Phase 1 BLOCKED for round 3 in **Pro** ({TRACK})", id="impossible distribution"),
    pytest.param("UPDATE rounds SET track_name = NULL WHERE id = ?", ROUND,
                 "Phase 1 BLOCKED for round 3 in **Pro**: the round names no circuit.",
                 id="no circuit"),
])
async def test_a_phase_that_cannot_be_drawn_says_so_and_holds_nothing_up(
    tmp_path, blocking, value, line,
):
    """Round 3's circuit is one the bot does not know, has figures no weather can be drawn from, or
    is not set. Phase 1's moment brings one line in the log channel that says so, naming the round;
    nothing is drawn or posted, and nothing is stuck."""
    env = await weather_league(tmp_path)
    await env.league.write(blocking, value)

    await fall_due(env, 1)

    assert len([each for each in await said(env) if line in each]) == 1
    assert await drawn(env) == showing(env.pro) == []
    assert await stopped_job(env.db_path) is None


@pytest.mark.parametrize("why", [
    "the race has started", "the round is cancelled", "its division is cancelled",
    "weather is off", "it is a mystery round", "it was stuck until the race had started",
])
async def test_a_phase_no_longer_due_is_not_drawn(tmp_path, monkeypatch, why):
    """Phase 1 is drawn five days before the race. Then the bot is off until an hour after the race's
    start, or the round or its division is cancelled, weather is switched off or the round becomes a
    mystery round; or Phase 2's draw is stuck on a fault in the bot, mended only an hour after the
    race's start. Neither Phase 2 nor Phase 3 is drawn or logged, and nothing is stuck."""
    env = await weather_league(tmp_path)
    fails = breaking_draws(monkeypatch)
    await fall_due(env, 1)
    assert await drawn(env) == [1]

    written = {
        "the round is cancelled": ("UPDATE rounds SET status = 'CANCELLED' WHERE id = ?", ROUND),
        "its division is cancelled": ("UPDATE divisions SET status = 'CANCELLED' WHERE id = ?", PRO),
        "it is a mystery round": ("UPDATE rounds SET format = 'MYSTERY' WHERE id = ?", ROUND),
    }
    if why in written:
        await env.league.write(*written[why])
    elif why == "weather is off":
        await env.league.switch("weather", False)
    elif why == "the race has started":
        await come_to(env, hours=-1)
    else:
        fails[2] = RuntimeError("a fault in recording the draw")
        await fall_due(env, 2)
        assert await stopped_job(env.db_path, division_queue(PRO)) is not None
        fails.clear()
        await come_to(env, hours=-1)
        await start_again(env)
    if env.clock.now < env.race:
        await fall_due(env, 2, 3)

    assert await drawn(env) == await calculations(env) == [1]
    assert await stopped_job(env.db_path) is None


async def test_a_phase_of_a_round_moved_is_drawn_at_its_new_moment(tmp_path):
    """Round 3 is moved three days later before anything is due: Phase 1 is drawn five days before the
    new date, and not at the moment it had. With Phase 2 drawn too, a day before the race, the round
    is moved to four days away: Phase 2's draw no longer stands, and Phase 2 has none until its new
    moment, two days before the race. It has one then."""
    env = await weather_league(tmp_path)
    await come_to(env, days=6)
    await amend(env, days=9)
    await come_to(env, days=7)
    assert await drawn(env) == []
    await fall_due(env, 1, 2)
    await come_to(env, days=1)
    assert await drawn(env) == [1, 2]

    await amend(env, days=4)
    assert await drawn(env) == [1]
    await come_to(env, days=3)
    assert await drawn(env) == [1]

    await fall_due(env, 2)
    assert await drawn(env) == [1, 2]
