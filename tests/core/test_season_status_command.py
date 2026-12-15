"""`/season status` — where every round of the season being raced stands (#717).

The status heads the season by its number, its stage in words and its start date; names each
division's next round by date; and lists every round of every division by race time, a round the
league called off as one line, every other round with a line from each module that is on: its
forecasts, its check-in and its results, each step done, due, passed over or due with no timer.
Each module's part is its own record, asked of it through the hook core declares (architecture.md,
"How modules and core fit together"), so the command is run on the bot the entry point builds,
whose every reader is the builder's, over core's round jobs on a real scheduler started paused.
The change queue's clock is pinned at `NOW`.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from apscheduler.jobstores.memory import MemoryJobStore
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from leaguebot.core.cogs.season_cog import SeasonCog
from leaguebot.core.services.seasons.season_service import SeasonService
from leaguebot.framework.db.database import get_connection, run_migrations
from leaguebot.framework.services.jobs.scheduler import SchedulerService
from tests.support.change_queue import league_bot, league_queue
from tests.support.round_jobs import (
    check_in_leads,
    forecast_leads,
    round_jobs_over,
    submission_lead,
)
from tests.support.season_status import (
    BY_ADVANCE,
    CALLED_OFF,
    CHECK_IN,
    CLEARED,
    DONE,
    DUE,
    FINAL,
    FORECASTS,
    IN_APPEALS,
    IN_REPORTS,
    NEXT,
    NO_TIMER,
    NOT_CALLED_YET,
    NOT_HELD,
    NOT_OPEN_YET,
    PASSED_OVER,
    REARM_REMEDY,
    RESULTS,
    ROUND_START,
    TO_ENTER,
    division_line,
    module_line,
    round_block,
    round_blocks,
    ts,
)
from tests.support.undecorate import undecorate

SERVER_ID = 10_920

#: The change queue's clock, which the status judges every round at.
NOW = datetime(2026, 3, 20, 12, 0, tzinfo=timezone.utc)


def at(days: float = 0, hours: float = 0) -> datetime:
    """A moment *days* and *hours* from `NOW`."""
    return NOW + timedelta(days=days, hours=hours)


@pytest.fixture
async def jobs():
    """Core's round jobs over a `SchedulerService` on a real APScheduler, in memory and started
    paused, so that it holds jobs with their fire times and nothing it holds can fire."""
    service = SchedulerService.__new__(SchedulerService)
    service._scheduler = AsyncIOScheduler(jobstores={"default": MemoryJobStore()}, timezone="UTC")
    service._scheduler.start(paused=True)
    yield round_jobs_over(service, "unread.db")
    service._scheduler.shutdown(wait=False)


async def _season(
    tmp_path,
    rounds: list[dict[str, Any]],
    *,
    weather: bool = False,
    attendance: bool = False,
    results: bool = False,
    test_mode: bool = False,
    season_number: int = 1,
    stage: str = "ONGOING",
    notice_days: int = 4,
    cancelled_division: bool = False,
) -> str:
    """The season being raced, the league's season *season_number* at *stage*, started 1 March
    2026, with divisions Pro (11) and Am (12) — and Old (13), cancelled, where
    *cancelled_division* — and the modules given switched on; attendance calls its check-in
    *notice_days* before a round, sends its last notice 24 hours before and closes it 2 hours
    before.

    Each round is a dict: `id`, `division` (11 unless given), `number` (its id unless given),
    `format` (NORMAL), `track` (Monza; None for none), `at` (its race moment), `status`
    (NOT_RUN), `phases` (the weather phases drawn, none unless given), `cleared` (its check-in
    taken down), `not_held` and `sessions` ({session type: stored status} of its entered
    results, each session type as results stores it, `FEATURE_QUALIFYING` and so on)."""
    db_path = str(tmp_path / "status.db")
    await run_migrations(db_path)
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO server_configs (server_id, manager_role_id, interaction_channel_id, "
            "log_channel_id, weather_module_enabled, test_mode_active) "
            "VALUES (?, 900, 100, 101, ?, ?)",
            (SERVER_ID, int(weather), int(test_mode)),
        )
        await db.execute(
            "INSERT INTO seasons (id, season_number, start_date, status, stage) "
            "VALUES (1, ?, '2026-03-01', 'ACTIVE', ?)",
            (season_number, stage),
        )
        await db.execute(
            "INSERT INTO divisions (id, season_id, name, tier, mention_role_id, status) "
            "VALUES (11, 1, 'Pro', 1, 555, 'ACTIVE'), (12, 1, 'Am', 2, 556, 'ACTIVE')"
        )
        if cancelled_division:
            await db.execute(
                "INSERT INTO divisions (id, season_id, name, tier, mention_role_id, status) "
                "VALUES (13, 1, 'Old', 3, 557, 'CANCELLED')"
            )
        if attendance:
            await db.execute(
                "INSERT INTO attendance_config (id, module_enabled, rsvp_notice_days, "
                "rsvp_last_notice_hours, rsvp_deadline_hours) VALUES (1, 1, ?, 24, 2)",
                (notice_days,),
            )
        if results:
            await db.execute(
                "INSERT INTO results_module_config (id, module_enabled) VALUES (1, 1)"
            )
        for r in rounds:
            phases = r.get("phases", ())
            await db.execute(
                "INSERT INTO rounds (id, division_id, round_number, format, track_name, "
                "scheduled_at, phase1_done, phase2_done, phase3_done, status, checkin_cleared, "
                "not_held) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    r["id"], r.get("division", 11), r.get("number", r["id"]),
                    r.get("format", "NORMAL"), r.get("track", "Monza"), r["at"].isoformat(),
                    int(1 in phases), int(2 in phases), int(3 in phases),
                    r.get("status", "NOT_RUN"), int(r.get("cleared", False)),
                    int(r.get("not_held", False)),
                ),
            )
            for session_type, status in r.get("sessions", {}).items():
                await db.execute(
                    "INSERT INTO session_results (round_id, division_id, session_type, status) "
                    "VALUES (?, ?, ?, ?)",
                    (r["id"], r.get("division", 11), session_type, status),
                )
        await db.commit()
    return db_path


async def _arm(
    db_path: str,
    jobs: Any,
    round_id: int,
    *,
    weather: bool = False,
    attendance: bool = False,
    results: bool = False,
    notice_days: int = 4,
) -> None:
    """Arm *round_id*'s jobs as approval arms them, through core's round jobs, against `NOW`:
    weather's forecasts at 5 days, 2 days and 2 hours and its clean-up a day after; the check-in
    called *notice_days* before, its last notice 24 hours and its deadline 2 hours before, and
    its clean-up a day after; the results submission at the round's moment, which approval arms
    whatever the modules, save under test mode with results on and weather off."""
    rnd = await SeasonService(db_path).get_round(round_id)
    assert rnd is not None
    leads: tuple[Any, ...] = ()
    if weather:
        leads += forecast_leads()
    if attendance:
        leads += check_in_leads(notice_days=notice_days)
    if results:
        leads += (submission_lead(),)
    jobs.arm_leads(rnd, leads, 1, rnd.division_id, NOW)


async def _status(db_path: str, jobs: Any) -> MagicMock:
    """`/season status` run by a league manager on the server, the change queue's clock at
    `NOW`; the interaction it answered."""
    bot = await league_bot(db_path, round_jobs=jobs, real_config=True)
    league_queue(bot, db_path, now=NOW)
    cog = SeasonCog.__new__(SeasonCog)
    cog.bot = bot
    interaction = MagicMock()
    interaction.guild_id = SERVER_ID
    interaction.response.send_message = AsyncMock()
    interaction.followup.send = AsyncMock()
    await undecorate(SeasonCog.season_status)(cog, interaction)
    return interaction


def _parts(interaction: MagicMock) -> list[str]:
    """The reply's parts, the response first and the follow-ups after it."""
    return [
        call.args[0]
        for call in (
            *interaction.response.send_message.await_args_list,
            *interaction.followup.send.await_args_list,
        )
    ]


async def _reply(db_path: str, jobs: Any) -> str:
    return "\n\n".join(_parts(await _status(db_path, jobs)))


# ---------------------------------------------------------------------------
# The season and its divisions
# ---------------------------------------------------------------------------


async def test_with_no_season_being_raced_the_status_says_so(tmp_path, jobs):
    """A11. The server has no season at all. `/season status` replies, to the manager alone,
    that no season is being raced."""
    db_path = str(tmp_path / "no_season.db")
    await run_migrations(db_path)

    interaction = await _status(db_path, jobs)

    interaction.response.send_message.assert_awaited_once_with(
        "ℹ️ No season is being raced on this server.", ephemeral=True
    )


@pytest.mark.xfail(strict=True, reason="#717: the status is headed by the season's ID, not its "
                   "number, stage in words and start date")
async def test_the_status_heads_the_season_by_number_stage_in_words_and_start_date(
    tmp_path, jobs
):
    """A10. The season being raced is stored under id 1 but is the league's season 3, open for
    signups, started 1 March 2026, with one round. The reply opens with "Season 3 — Ongoing,
    signups open" and "Started 1 March 2026", and never shows the season's stored id."""
    db_path = await _season(
        tmp_path, [{"id": 1, "at": at(days=3)}], season_number=3, stage="ONGOING_SIGNUPS"
    )

    reply = await _reply(db_path, jobs)

    assert reply.split("\n\n")[0] == (
        "**Season 3 — Ongoing, signups open**\nStarted 1 March 2026"
    )
    assert "ID" not in reply


@pytest.mark.xfail(strict=True, reason="#717: the next round passes over mystery rounds and "
                   "rounds whose forecasts are drawn rather than going by date")
async def test_a_division_s_next_round_is_its_next_by_date_a_mystery_round_included(
    tmp_path, jobs
):
    """A1, and the first half of A12. Weather is off, so no forecast is ever drawn. Pro's round
    1 (Monza) was raced a week ago and is final; round 2, a mystery round, races in three days;
    round 3 (Spa) in ten. Pro's next round is round 2, the mystery round, with its date — not
    round 1, whose forecasts were never drawn, as it read until now."""
    db_path = await _season(tmp_path, [
        {"id": 1, "at": at(days=-7), "status": "FINAL"},
        {"id": 2, "at": at(days=3), "format": "MYSTERY", "track": None},
        {"id": 3, "at": at(days=10), "track": "Spa"},
    ])

    reply = await _reply(db_path, jobs)

    assert division_line(reply, "Pro") == (
        f"**Pro** — {NEXT} Next round: Round 2 · Mystery · {ts(at(days=3))}"
    )


@pytest.mark.xfail(strict=True, reason="#717: a division whose rounds are all raced reads its "
                   "next round by forecasts drawn, and the line has no next-round mark")
async def test_a_division_with_no_round_ahead_has_none_remaining_and_a_cancelled_one_is_marked(
    tmp_path, jobs
):
    """A2. Pro's only round was raced a week ago and is final, weather off, so its forecasts were
    never drawn; Am's round races in three days; the division Old was cancelled. Pro has no next
    round ("None remaining"), Am's is its round, and Old's line marks it cancelled."""
    db_path = await _season(tmp_path, [
        {"id": 1, "at": at(days=-7), "status": "FINAL"},
        {"id": 2, "division": 12, "number": 1, "at": at(days=3), "track": "Imola"},
    ], cancelled_division=True)

    reply = await _reply(db_path, jobs)

    assert division_line(reply, "Pro") == f"**Pro** — {NEXT} Next round: None remaining"
    assert division_line(reply, "Am") == (
        f"**Am** — {NEXT} Next round: Round 1 · Imola · {ts(at(days=3))}"
    )
    assert "CANCELLED" in division_line(reply, "Old").upper()


@pytest.mark.xfail(strict=True, reason="#717: under test mode a round whose results have begun "
                   "is still named as next")
async def test_under_test_mode_a_round_whose_results_have_begun_is_no_longer_next(
    tmp_path, jobs
):
    """A12 (its mystery half is A1's). Test mode is on and `/test-mode advance` has raced Pro's
    round 1 (Monza) early: it is two days ahead by its date but awaits results. Round 2 (Spa)
    races in nine days. Pro's next round is round 2."""
    db_path = await _season(tmp_path, [
        {"id": 1, "at": at(days=2), "status": "AWAITING_RESULTS"},
        {"id": 2, "at": at(days=9), "track": "Spa"},
    ], test_mode=True, results=True)

    reply = await _reply(db_path, jobs)

    assert division_line(reply, "Pro") == (
        f"**Pro** — {NEXT} Next round: Round 2 · Spa · {ts(at(days=9))}"
    )


# ---------------------------------------------------------------------------
# Every round, by race time
# ---------------------------------------------------------------------------


@pytest.mark.xfail(strict=True, reason="#717: the status lists no rounds")
async def test_every_round_is_listed_by_race_time_and_a_called_off_round_as_one_line(
    tmp_path, jobs
):
    """A3. Weather and results are on. Pro's round 1 (Monza) races in a fortnight; round 2
    (Bahrain), added after it, in three days; round 3 (Silverstone) in a week but the league
    called it off; round 4 (Miami) was raced yesterday and ended with every session entered as
    not held. Am's round 1 (Imola) races in three days. Pro's rounds are listed by race time —
    4, 2, 3, 1 — round 3 as the one line "called off", with no date and no module line; round 4
    is not called off but keeps its lines, its results "not held". Am's round follows Pro's."""
    db_path = await _season(tmp_path, [
        {"id": 1, "at": at(days=14)},
        {"id": 2, "at": at(days=3), "track": "Bahrain"},
        {"id": 3, "at": at(days=7), "track": "Silverstone", "status": "CANCELLED"},
        {"id": 4, "at": at(days=-1), "track": "Miami", "status": "CANCELLED", "not_held": True,
         "sessions": {"FEATURE_QUALIFYING": "CANCELLED", "FEATURE_RACE": "CANCELLED"}},
        {"id": 5, "division": 12, "number": 1, "at": at(days=3), "track": "Imola"},
    ], weather=True, results=True)

    reply = await _reply(db_path, jobs)

    pro = round_blocks(reply, "Pro")
    assert [block[0].split("**")[1] for block in pro] == [
        "Round 4", "Round 2", "Round 3", "Round 1"
    ]
    assert pro[0][0] == f"**Round 4** · Miami · {ts(at(days=-1))}"
    assert pro[2] == [f"**Round 3** · Silverstone · {CALLED_OFF} called off"]
    assert "not held" in module_line(pro[0], RESULTS)
    assert module_line(pro[0], FORECASTS)
    assert [block[0] for block in round_blocks(reply, "Am")] == [
        f"**Round 1** · Imola · {ts(at(days=3))}"
    ]
    assert reply.index("**Pro**") < reply.index("**Am**")


# ---------------------------------------------------------------------------
# Each step: done, due, passed over, or with no timer
# ---------------------------------------------------------------------------


@pytest.mark.xfail(strict=True, reason="#717: the status shows no round's steps")
async def test_each_pending_step_reads_due_at_its_moment(tmp_path, jobs):
    """A4. Attendance calls its check-in 4 days before a round. Pro's round 1 (Monza) races in a
    week, nothing of its check-in has happened, and every check-in job is held, armed as approval
    arms them, with its round's start. Its check-in reads "not called yet", and each step due at the round's moment plus
    its lead: the call 4 days before, the last notice 24 hours before, the deadline 2 hours
    before, the clean-up a day after. Nothing reads "no timer", and there is no closing line."""
    db_path = await _season(tmp_path, [{"id": 1, "at": at(days=7)}], attendance=True)
    await _arm(db_path, jobs, 1, attendance=True, results=True)

    reply = await _reply(db_path, jobs)

    race = at(days=7)
    assert module_line(round_block(reply, "Pro", 1), CHECK_IN) == (
        f"{CHECK_IN} — {NOT_CALLED_YET}: "
        f"{DUE} Call due {ts(race - timedelta(days=4))} · "
        f"{DUE} Last notice due {ts(race - timedelta(hours=24))} · "
        f"{DUE} Deadline due {ts(race - timedelta(hours=2))} · "
        f"{DUE} Clean-up due {ts(race + timedelta(hours=24))}"
    )
    assert "no timer" not in reply
    assert "/round rearm" not in reply


@pytest.mark.xfail(strict=True, reason="#717: the status reads no job's own time")
async def test_a_held_step_reads_its_job_s_own_time(tmp_path, jobs):
    """A13. Attendance calls its check-in 4 days before a round today, but Pro's round 1 (Monza),
    a week ahead, was armed while it called 6 days before, and that job is still held. The call
    reads due at the job's own time, 6 days before the race, not 4."""
    db_path = await _season(tmp_path, [{"id": 1, "at": at(days=7)}], attendance=True)
    await _arm(db_path, jobs, 1, attendance=True, notice_days=6)

    reply = await _reply(db_path, jobs)

    line = module_line(round_block(reply, "Pro", 1), CHECK_IN)
    assert f"{DUE} Call due {ts(at(days=1))} ·" in line
    assert ts(at(days=3)) not in line


@pytest.mark.parametrize("test_mode", [
    pytest.param(
        False, id="live",
        marks=pytest.mark.xfail(strict=True, reason="#717: a step with no timer is not shown, "
                                "nor the rearm commands"),
    ),
    pytest.param(
        True, id="test mode",
        marks=pytest.mark.xfail(strict=True, reason="#717: a step with no timer is not shown, "
                                "nor `/test-mode advance`"),
    ),
])
async def test_a_step_with_no_timer_says_so_and_the_status_ends_with_its_remedy(
    tmp_path, jobs, test_mode
):
    """A5 and A6. Attendance calls its check-in 4 days before a round. Pro's round 1 (Monza)
    races in a week; every check-in job is armed, with its round's start, but the call's has
    been lost. The call reads
    due 4 days before the race with "no timer"; the other steps read due. The reply's last line
    names the remedy: outside test mode `/round rearm` for that round or `/season rearm` from a
    league admin, as the mock-up words it; under test mode `/test-mode advance` alone."""
    db_path = await _season(
        tmp_path, [{"id": 1, "at": at(days=7)}], attendance=True, test_mode=test_mode
    )
    await _arm(db_path, jobs, 1, attendance=True, results=True)
    jobs.cancel_round(1, only=frozenset({"rsvp_notice"}))

    reply = await _reply(db_path, jobs)

    line = module_line(round_block(reply, "Pro", 1), CHECK_IN)
    assert f"{NO_TIMER} Call due {ts(at(days=3))} — no timer · " in line
    assert line.count("no timer") == 1
    assert f"{DUE} Deadline due {ts(at(days=7, hours=-2))}" in line
    last = reply.splitlines()[-1]
    if test_mode:
        assert last.startswith(NO_TIMER) and "`/test-mode advance`" in last
        assert "/round rearm" not in reply
    else:
        assert last == REARM_REMEDY


@pytest.mark.xfail(strict=True, reason="#717: a check-in step in hand on the change queue is "
                   "not shown as due")
async def test_a_check_in_step_in_hand_on_the_change_queue_reads_due_with_no_remedy(
    tmp_path, jobs
):
    """A14, the check-in. Pro's round 1 (Monza) races in a week, its check-in jobs and its start
    armed. An
    advance has asked the change queue for the call, taking its job, and it waits there unrun.
    The call reads due 4 days before the race, without "no timer", and there is no closing
    line."""
    db_path = await _season(tmp_path, [{"id": 1, "at": at(days=7)}], attendance=True)
    await _arm(db_path, jobs, 1, attendance=True, results=True)
    jobs.cancel_round(1, only=frozenset({"rsvp_notice"}))
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO queued_changes (kind, dedup_key, payload, origin, state, what) "
            "VALUES ('attendance.check_in.call', 'attendance.check_in.call:1', ?, 'BOT', "
            "'QUEUED', 'a check-in step')",
            (json.dumps({"round_id": 1}),),
        )
        await db.commit()

    reply = await _reply(db_path, jobs)

    line = module_line(round_block(reply, "Pro", 1), CHECK_IN)
    assert f"{DUE} Call due {ts(at(days=3))} ·" in line
    assert "no timer" not in reply
    assert "will not happen by itself" not in reply


@pytest.mark.xfail(strict=True, reason="#717: a submission left to `/test-mode advance` is not "
                   "shown as such")
async def test_a_submission_left_to_advance_reads_run_by_advance_with_no_remedy(tmp_path, jobs):
    """A14, the submission. Test mode is on, results on and weather off, so a round's results
    submission is armed by no job and left to `/test-mode advance`. Pro's round 1 (Monza) races
    in a week. Its results read "not open yet" and the submission due at the race, run by
    `/test-mode advance`; nothing reads "no timer" and there is no closing line."""
    db_path = await _season(
        tmp_path, [{"id": 1, "at": at(days=7)}], results=True, test_mode=True
    )

    reply = await _reply(db_path, jobs)

    assert module_line(round_block(reply, "Pro", 1), RESULTS) == (
        f"{RESULTS} — {NOT_OPEN_YET}: "
        f"{BY_ADVANCE} Submission due {ts(at(days=7))} — run by `/test-mode advance`"
    )
    assert "no timer" not in reply
    assert "will not happen by itself" not in reply


@pytest.mark.xfail(strict=True, reason="#717: a held submission is not shown as due")
async def test_a_submission_still_held_under_test_mode_with_weather_off_reads_due_at_its_job(
    tmp_path, jobs
):
    """A14, the submission still armed. Test mode is on, results on and weather off, but Pro's
    round 1 (Monza), a week ahead, still holds its submission job, armed while weather was on.
    The advance opens by hand only a submission never armed (core specification, "What
    confirming placements does"), so this one reads plainly "due" at its job's time, with no
    "run by `/test-mode advance`", no "no timer" and no closing line."""
    db_path = await _season(
        tmp_path, [{"id": 1, "at": at(days=7)}], results=True, test_mode=True
    )
    await _arm(db_path, jobs, 1, results=True)

    reply = await _reply(db_path, jobs)

    assert module_line(round_block(reply, "Pro", 1), RESULTS) == (
        f"{RESULTS} — {NOT_OPEN_YET}: {DUE} Submission due {ts(at(days=7))}"
    )
    assert BY_ADVANCE not in reply
    assert "no timer" not in reply
    assert "will not happen by itself" not in reply


# ---------------------------------------------------------------------------
# A raced round, and the results line through a round's life
# ---------------------------------------------------------------------------


@pytest.mark.xfail(strict=True, reason="#717: the status shows no raced round")
async def test_a_raced_round_keeps_its_forecast_check_in_and_results_lines(tmp_path, jobs):
    """A7. Weather, attendance and results are on; nothing is armed. Pro's round 1 (Monza) was
    raced three days ago and is final: Phases 1 and 3 were drawn and Phase 2 never, its forecast
    has been taken down, its check-in cleared, both its sessions' results in. Its block keeps
    every line: the forecasts with Phase 2 passed over, the check-in "cleared" with every step
    done, and its results line. Nothing reads "no timer"."""
    db_path = await _season(tmp_path, [
        {"id": 1, "at": at(days=-3), "status": "FINAL", "phases": (1, 3), "cleared": True,
         "sessions": {"FEATURE_QUALIFYING": "ACTIVE", "FEATURE_RACE": "ACTIVE"}},
    ], weather=True, attendance=True, results=True)

    reply = await _reply(db_path, jobs)

    block = round_block(reply, "Pro", 1)
    assert block[0] == f"**Round 1** · Monza · {ts(at(days=-3))}"
    assert module_line(block, FORECASTS) == (
        f"{FORECASTS} — {DONE} Phase 1 done · {PASSED_OVER} Phase 2 passed over "
        f"· {DONE} Phase 3 done · {DONE} Clean-up done"
    )
    assert module_line(block, CHECK_IN) == (
        f"{CHECK_IN} — {CLEARED}: {DONE} Call done · {DONE} Last notice done "
        f"· {DONE} Deadline done · {DONE} Clean-up done"
    )
    assert module_line(block, RESULTS)
    assert "no timer" not in reply


_QUALIFYING_IN_RACE_IN = f"{DONE} Qualifying in · {DONE} Race in"


@pytest.mark.parametrize("fmt,status,raced,sessions,shown", [
    pytest.param(
        "NORMAL", "NOT_RUN", False, {}, None, id="not open yet",
        marks=pytest.mark.xfail(strict=True, reason="#717: no results line"),
    ),
    pytest.param(
        "NORMAL", "AWAITING_RESULTS", True, {"FEATURE_QUALIFYING": "ACTIVE"},
        f"{TO_ENTER}: {DONE} Qualifying in · {DUE} Race pending", id="results to enter",
        marks=pytest.mark.xfail(strict=True, reason="#717: no results line"),
    ),
    pytest.param(
        "NORMAL", "AWAITING_REPORT_VERDICTS", True,
        {"FEATURE_QUALIFYING": "ACTIVE", "FEATURE_RACE": "ACTIVE"},
        f"{IN_REPORTS}: {_QUALIFYING_IN_RACE_IN}", id="in reports",
        marks=pytest.mark.xfail(strict=True, reason="#717: no results line"),
    ),
    pytest.param(
        "NORMAL", "AWAITING_APPEAL_VERDICTS", True,
        {"FEATURE_QUALIFYING": "ACTIVE", "FEATURE_RACE": "ACTIVE"},
        f"{IN_APPEALS}: {_QUALIFYING_IN_RACE_IN}", id="in appeals",
        marks=pytest.mark.xfail(strict=True, reason="#717: no results line"),
    ),
    pytest.param(
        "NORMAL", "FINAL", True, {"FEATURE_QUALIFYING": "ACTIVE", "FEATURE_RACE": "ACTIVE"},
        f"{FINAL}: {_QUALIFYING_IN_RACE_IN}", id="final",
        marks=pytest.mark.xfail(strict=True, reason="#717: no results line"),
    ),
    pytest.param(
        "NORMAL", "AWAITING_RESULTS", True, {"FEATURE_QUALIFYING": "CANCELLED"},
        f"{TO_ENTER}: {NOT_HELD} Qualifying not held · {DUE} Race pending",
        id="a session not held",
        marks=pytest.mark.xfail(strict=True, reason="#717: no results line"),
    ),
    pytest.param(
        "SPRINT", "AWAITING_RESULTS", True, {},
        f"{TO_ENTER}: {DUE} Sprint Qualifying pending · {DUE} Sprint Race pending · "
        f"{DUE} Feature Qualifying pending · {DUE} Feature Race pending",
        id="a sprint round",
        marks=pytest.mark.xfail(strict=True, reason="#717: no results line"),
    ),
])
async def test_the_results_line_follows_the_round_through_its_life(
    tmp_path, jobs, fmt, status, raced, sessions, shown
):
    """A15. Results alone is on. Pro's round 1 (Monza) either races in three days, its
    submission armed, or was raced a day ago and stands at a stage of its results, with some of
    its sessions entered (stored ACTIVE) or entered as not held (stored CANCELLED). Its results
    line reads the round's stage — not open yet, results to enter, in reports, in appeals, final
    — and, from the opening of the submission on, each of its sessions by name, in, pending or
    not held; a sprint round names its four sessions. Before the opening it reads the submission
    due at the race."""
    moment = at(days=-1) if raced else at(days=3)
    db_path = await _season(tmp_path, [
        {"id": 1, "at": moment, "format": fmt, "status": status, "sessions": sessions},
    ], results=True)
    if not raced:
        await _arm(db_path, jobs, 1, results=True)

    reply = await _reply(db_path, jobs)

    expected = shown if shown is not None else (
        f"{NOT_OPEN_YET}: {DUE} Submission due {ts(moment)}"
    )
    assert module_line(round_block(reply, "Pro", 1), RESULTS) == f"{RESULTS} — {expected}"


@pytest.mark.parametrize("off", [
    pytest.param("weather", id="weather off",
                 marks=pytest.mark.xfail(strict=True, reason="#717: the status shows no "
                                         "module's line")),
    pytest.param("attendance", id="attendance off",
                 marks=pytest.mark.xfail(strict=True, reason="#717: the status shows no "
                                         "module's line")),
    pytest.param("results", id="results off",
                 marks=pytest.mark.xfail(strict=True, reason="#717: the status shows no "
                                         "module's line")),
])
async def test_a_module_switched_off_shows_no_line_for_any_round(tmp_path, jobs, off):
    """A8. Two of weather, attendance and results are on and the third off. Pro's round 1
    (Monza) was raced a week ago and is final; round 2 (Spa) races in a week. Neither round has a
    line of the module that is off, and both have a line of each module that is on. (With results
    off, a round still shows its Round start line, which A16 pins.)"""
    on = {module: module != off for module in ("weather", "attendance", "results")}
    db_path = await _season(tmp_path, [
        {"id": 1, "at": at(days=-7), "status": "FINAL", "phases": (1, 2, 3), "cleared": True},
        {"id": 2, "at": at(days=7), "track": "Spa"},
    ], **on)

    reply = await _reply(db_path, jobs)

    headings = {"weather": FORECASTS, "attendance": CHECK_IN, "results": RESULTS}
    for number in (1, 2):
        block = round_block(reply, "Pro", number)
        for module, heading in headings.items():
            shown = [line for line in block[1:] if line.startswith(heading)]
            assert len(shown) == (1 if on[module] else 0), (module, block)


@pytest.mark.xfail(strict=True, reason="#717: with results off, a round's start is not shown")
async def test_with_results_off_each_round_shows_its_start_done_due_or_with_no_timer(
    tmp_path, jobs
):
    """A16. Results is off, and weather and attendance too. A round's start is armed whatever the
    modules, and is its one way off Not run. Pro's round 1 (Monza) was raced three days ago and its
    start, results being off, closed it as final; round 2 (Spa) races in a week, its start armed;
    round 3 (Imola) races in a fortnight, but its start's job has been lost. Each round shows a
    Round start line and no Results line: round 1's start done, round 2's due at its race, round
    3's due at its race with "no timer". The reply ends with the remedy."""
    db_path = await _season(tmp_path, [
        {"id": 1, "at": at(days=-3), "status": "FINAL"},
        {"id": 2, "at": at(days=7), "track": "Spa"},
        {"id": 3, "at": at(days=14), "track": "Imola"},
    ])
    await _arm(db_path, jobs, 2, results=True)
    await _arm(db_path, jobs, 3, results=True)
    jobs.cancel_round(3, only=frozenset({"results"}))

    reply = await _reply(db_path, jobs)

    assert round_block(reply, "Pro", 1)[1:] == [f"{ROUND_START} — {DONE} Start done"]
    assert round_block(reply, "Pro", 2)[1:] == [
        f"{ROUND_START} — {DUE} Start due {ts(at(days=7))}"
    ]
    assert round_block(reply, "Pro", 3)[1:] == [
        f"{ROUND_START} — {NO_TIMER} Start due {ts(at(days=14))} — no timer"
    ]
    assert RESULTS not in reply
    assert reply.splitlines()[-1] == REARM_REMEDY


# ---------------------------------------------------------------------------
# A long status
# ---------------------------------------------------------------------------


@pytest.mark.xfail(strict=True, reason="#717: the status is sent in one message, with no "
                   "rounds to part")
async def test_a_long_status_is_sent_in_private_parts_none_parting_a_round_from_its_steps(
    tmp_path, jobs
):
    """A9. Attendance is on and Pro has 24 rounds, a week apart from tomorrow, none armed — far
    more than one Discord message holds. The reply comes in several parts: the first as the
    response, the rest as follow-ups, every part private to the manager and within Discord's
    2000 characters; every round appears once, each in one part with its check-in line."""
    db_path = await _season(
        tmp_path,
        [{"id": n, "at": at(days=1 + 7 * (n - 1)), "track": f"Track {n}"} for n in range(1, 25)],
        attendance=True,
    )

    interaction = await _status(db_path, jobs)

    interaction.response.send_message.assert_awaited_once()
    assert interaction.response.send_message.await_args.kwargs.get("ephemeral") is True
    assert interaction.followup.send.await_count >= 1
    assert all(
        call.kwargs.get("ephemeral") is True
        for call in interaction.followup.send.await_args_list
    )
    parts = _parts(interaction)
    assert all(len(part) <= 2000 for part in parts)
    seen: list[str] = []
    for part in parts:
        for block in part.split("\n\n"):
            lines = [line.strip() for line in block.splitlines() if line.strip()]
            if lines and lines[0].startswith("**Round "):
                assert any(line.startswith(CHECK_IN) for line in lines[1:]), block
                seen.append(lines[0].split("**")[1])
    assert sorted(seen) == sorted(f"Round {n}" for n in range(1, 25))
