"""The weather module produces nothing while it is switched off — issue #113.

A module that is off shall produce nothing, whatever path arrives at it: a timed job, a restart, or a
command that amends work arranged while it was on [COR-MOD-021]. Nothing done
meanwhile shall be recorded as that module's work, so that switching it on later does not find its
work already done [COR-MOD-023].

`/round amend` broke both halves: it re-ran any forecast whose horizon had passed without asking
whether weather was on, and marked the phase done, so the later enable skipped it for good.

These tests hold the gate at both ends — inside the three phase draws, where it holds for every
route in, and in `/round amend`'s change on the change queue. That a league with weather on has its
forecasts, and is told of those an amendment withdrew, is in `test_draw_step.py`,
`test_forecast_post.py` and `test_withdrawn_notice_post.py`.
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

import pytest

from leaguebot.framework.db.database import get_connection, run_migrations
from tests.support.change_queue import run_queue
from tests.support.season_league import (
    AM,
    DIVISIONS,
    amend_round,
    ongoing_league,
    round_id,
)
from tests.support.weather_posts import (
    ROUND,
    amend,
    calculations,
    drawn,
    fall_due,
    showing,
    weather_league,
)

SEEDED_TRACK = "Bahrain International Circuit"


# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------

async def _make_db(tmp_path: str) -> str:
    db_path = os.path.join(tmp_path, "test.db")
    await run_migrations(db_path)
    return db_path


async def _seed(
    db_path: str,
    *,
    server_id: int = 1,
    scheduled_at: datetime | None = None,
    phase1_done: int = 0,
) -> tuple[int, int]:
    """Insert server_config, season, division and one round.

    *scheduled_at* defaults to a time far enough in the past that all three phase horizons
    (T−5 days, T−2 days, T−2 hours) have passed. It is computed from the real clock rather
    than pinned to a date, so the test cannot rot into passing.

    Returns ``(division_id, round_id)``.
    """
    if scheduled_at is None:
        scheduled_at = datetime.now(timezone.utc) - timedelta(days=1)
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO server_configs "
            "(server_id, manager_role_id, interaction_channel_id, log_channel_id, "
            " weather_module_enabled) VALUES (?, 100, 200, 300, 0)",
            (server_id,),
        )
        await db.execute(
            "INSERT INTO seasons (id, season_number, start_date, status) "
            "VALUES (1, 1, '2026-01-01', 'ACTIVE')"
        )
        await db.execute(
            "INSERT INTO divisions (id, season_id, name, tier, forecast_channel_id, mention_role_id) "
            "VALUES (1, 1, 'Div A', 1, 999, 555)"
        )
        await db.execute(
            "INSERT INTO rounds "
            "(id, division_id, round_number, format, track_name, scheduled_at, phase1_done) "
            "VALUES (1, 1, 1, 'NORMAL', ?, ?, ?)",
            (SEEDED_TRACK, scheduled_at.isoformat(), phase1_done),
        )
        await db.commit()
    return 1, 1


async def _set_weather(db_path: str, enabled: bool, server_id: int = 1) -> None:
    async with get_connection(db_path) as db:
        await db.execute(
            "UPDATE server_configs SET weather_module_enabled = ? WHERE server_id = ?",
            (int(enabled), server_id),
        )
        await db.commit()


async def _phase_state(db_path: str, round_id: int = 1) -> tuple[int, int, int, int]:
    """Return ``(phase1_done, phase2_done, phase3_done, phase_results_rows)``."""
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT phase1_done, phase2_done, phase3_done FROM rounds WHERE id = ?",
            (round_id,),
        )
        row = await cursor.fetchone()
        counter = await db.execute(
            "SELECT COUNT(*) AS n FROM phase_results WHERE round_id = ?", (round_id,)
        )
        count = await counter.fetchone()
    return row["phase1_done"], row["phase2_done"], row["phase3_done"], count["n"]


# ---------------------------------------------------------------------------
# The gate inside the draws
# ---------------------------------------------------------------------------
#
# A phase is drawn by a job of the change queue, on the connection its save hands it (#439,
# slice 6). The draw reads weather's switch on that connection as a backstop to the change's own
# check, so that nothing is drawn or recorded while weather is off, whatever route asked for it.


def _drawer(phase: int):
    """Phase *phase*'s draw, written on the connection it is handed."""
    from leaguebot.weather.services import phase1_service, phase2_service, phase3_service

    return {1: phase1_service.draw_phase1_on, 2: phase2_service.draw_phase2_on,
            3: phase3_service.draw_phase3_on}[phase]


async def _draw(db_path: str, phase: int):
    """Draw *phase* of round 1 on a save this opens and commits; gives the `Drawn`."""
    async with get_connection(db_path) as db:
        drawn = await _drawer(phase)(db, 1, now=datetime.now(timezone.utc))
        await db.commit()
    return drawn


@pytest.mark.parametrize("phase", [1, 2, 3], ids=["phase1", "phase2", "phase3"])
async def test_phase_runner_produces_nothing_while_weather_is_disabled(phase, tmp_path):
    """Nothing computed and nothing recorded, for every phase, and no calculation line."""
    db_path = await _make_db(str(tmp_path))
    await _seed(db_path)

    drawn = await _draw(db_path, phase)

    assert drawn.payload is None and drawn.line is None and not drawn.blocked
    assert await _phase_state(db_path) == (0, 0, 0, 0)


# ---------------------------------------------------------------------------
# The gate in /round amend's change on the change queue — issue #113 as reported
# ---------------------------------------------------------------------------
#
# Each runs `/round amend` through the cog, as admin 77, presses its Confirm and runs the queue, "now"
# pinned to the league's clock: for Pro's round 3 in `weather_league`, or, where a forecast was given
# before weather was switched off, for Am's round 3 (id 223) in `ongoing_league`.

AM_3 = round_id(AM, 3)
AM_FORECAST = DIVISIONS[AM][3].forecast


async def _amended_league(tmp_path, *, weather: bool, at: timedelta, phase1_done: int = 0):
    """The ongoing league with weather as asked, Am's round 3 falling *at* from "now" at
    `SEEDED_TRACK`, its Phase 1 marked performed where *phase1_done*."""
    league = await ongoing_league(tmp_path, weather=weather)
    await league.write(
        "UPDATE rounds SET scheduled_at = ?, track_name = ?, phase1_done = ? WHERE id = ?",
        (league.clock.now + at).astimezone(timezone.utc).isoformat(), SEEDED_TRACK, phase1_done,
        AM_3,
    )
    return league


async def _amend(league, **fields: str) -> None:
    """Run `/round amend` for Am's round 3, press its Confirm, and run the queue."""
    press = await amend_round(league, "Am", 3, **fields)
    assert press is not None, "nothing was offered"
    assert not league.errors, league.errors
    await run_queue(league.bot)


def _moment(league, delta: timedelta) -> str:
    return (league.clock.now + delta).strftime("%Y-%m-%dT%H:%M:%S")


def _success_lines(league) -> list[str]:
    return [line for line in league.bot.log_channel.sent if "| /round amend | Success" in line]


async def test_amend_round_runs_no_overdue_phase_while_weather_is_disabled(tmp_path):
    """The reported defect: amending a round drew and posted a forecast with weather off.

    Weather off; Pro's round 3, ten days out with no phase performed, has its track amended and is
    brought forward to an hour from now, every phase's moment passed: nothing is drawn, logged or
    posted. The knock-on: a phase recorded as done while the module was off could never be redone, so
    no phase, and no moment of one, is recorded."""
    env = await weather_league(tmp_path)
    await env.league.switch("weather", False)

    await amend(env, track="Bahrain International Circuit", hours=1)

    assert await calculations(env) == env.pro.tries == []
    assert await _phase_state(env.db_path, ROUND) == (0, 0, 0, 0)


#: A round close enough that its first forecast is out, and the delay that withdraws it.
#
# The notice follows what the amendment actually took away, so the test needs a round
# where something *is* taken away: Phase 1 falls five days before the round, so at three days
# out it has been performed, and moving the round a month out puts it back in the future — it
# would not have run under the new moment, so the forecast drawn for it is withdrawn. Thirty-one
# days, not thirty: Am's round 1 is seeded thirty days out, and two rounds of one division may
# not share a moment.
_NOTICE_ROUND_AT = timedelta(days=3)
_NOTICE_DELAYED_TO = timedelta(days=31)


async def test_amend_round_posts_no_invalidation_notice_while_weather_is_disabled(tmp_path):
    """The same rule by a second route: weather on, phases run, weather off, round amended.

    Am's round 3, three days out with its Phase 1 performed, is moved a month out with weather
    off: nothing is posted to Am's forecast channel, and the amendment's own line, which is not
    weather output, is written once."""
    league = await _amended_league(
        tmp_path, weather=False, at=_NOTICE_ROUND_AT, phase1_done=1
    )

    await _amend(league, scheduled_at=_moment(league, _NOTICE_DELAYED_TO))

    assert league.texts(AM_FORECAST) == []
    assert len(_success_lines(league)) == 1


@pytest.mark.xfail(strict=True, reason="#1206: no forecast is put up as its phase is drawn yet")
async def test_amend_round_posts_no_notice_when_every_forecast_still_stands(tmp_path):
    """Nothing withdrawn, nothing announced.

    A round whose phases would all have run under its new moment loses no forecast, so the
    division is told nothing — the one in its channel is still the one that stands. Before the
    phases were judged one at a time, every amendment announced that the forecasts had been
    thrown away whether or not any had.

    Weather on; Pro's round 3, two hours out with its three phases given, is brought forward to an
    hour from now: every moment stays behind us, so nothing is withdrawn, drawn again or posted.
    """
    env = await weather_league(tmp_path)
    await fall_due(env, 1, 2, 3)
    posted, tries = list(env.pro.posted), len(env.pro.tries)
    assert showing(env.pro) == [3]

    await amend(env, hours=1)

    assert env.pro.posted == posted and len(env.pro.tries) == tries
    assert await drawn(env) == await calculations(env) == [1, 2, 3]


# ---------------------------------------------------------------------------
# A phase falling due for a cancelled round does nothing (#439 slice 4b, F2)
# ---------------------------------------------------------------------------
#
# A cancellation removes the round's timed work before it records the round cancelled, but a
# phase already running, or one fired late, reaches the runner all the same. The runner reads the
# round again, and does nothing for a round that is cancelled or whose division is.

async def _cancel(db_path: str, what: str) -> None:
    async with get_connection(db_path) as db:
        if what == "round":
            await db.execute("UPDATE rounds SET status = 'CANCELLED' WHERE id = 1")
        else:
            await db.execute("UPDATE divisions SET status = 'CANCELLED' WHERE id = 1")
        await db.commit()


@pytest.mark.parametrize("what", ["round", "division"])
@pytest.mark.parametrize("phase", [1, 2, 3], ids=["phase1", "phase2", "phase3"])
async def test_a_phase_for_a_cancelled_round_posts_and_writes_nothing(tmp_path, phase, what):
    """Weather is on and round 1 of Div A has had every earlier phase drawn. The round, or Div A,
    is then cancelled, and the phase is drawn: nothing is drawn or recorded, no calculation line
    is given, and the earlier phases' record stands as it was."""
    db_path = await _make_db(str(tmp_path))
    await _seed(db_path)
    await _set_weather(db_path, True)
    for earlier in range(1, phase):
        await _draw(db_path, earlier)
    before = await _phase_state(db_path)
    await _cancel(db_path, what)

    drawn = await _draw(db_path, phase)

    assert drawn.payload is None and drawn.line is None
    assert await _phase_state(db_path) == before
