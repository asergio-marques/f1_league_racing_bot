"""`build_season_status` — the text of `/season status`, where every round of the season being
raced stands (#717).

Core reads the season's divisions and rounds and lays them out; each module that is on hands back,
through the `round_progress_read` hook, its own progress of each round as a record (core's
`RoundProgress`): its heading, its own word for where the round stands, and its steps, each done,
pending, passed over or in hand on the change queue, keyed by the kind of job it is armed under.
Core writes each step: done; due at the time the scheduler holds its job for, or at the round's
moment plus the step's lead (read through `round_leads_read`) where none is held, with "no
timer"; passed over. Where any step has no timer, a closing line names the remedy.

These are the review's tests (`/test-mode review`, retired by #717), moved here and each kept to
its case. The status is built on the bot the entry point builds, whose readers are the builder's,
over core's round jobs on a real scheduler started paused. The status is judged at `NOW`.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest
from apscheduler.jobstores.memory import MemoryJobStore
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from leaguebot.core.services.seasons.season_service import SeasonService
from leaguebot.framework.db.database import get_connection, run_migrations
from leaguebot.framework.services.jobs.scheduler import SchedulerService
from tests.support.change_queue import league_bot
from tests.support.round_jobs import (
    check_in_leads,
    forecast_leads,
    round_jobs_over,
    submission_lead,
)
from tests.support.season_status import (
    CALLED_OFF,
    CHECK_IN,
    CLEARED,
    CLOSED,
    DONE,
    DUE,
    FORECASTS,
    NEXT,
    NO_TIMER,
    NOT_CALLED_YET,
    NOT_OPEN_YET,
    PASSED_OVER,
    REARM_REMEDY,
    RESULTS,
    division_line,
    module_line,
    round_block,
    round_blocks,
    ts,
)

#: The moment the status is judged at, as the command hands it from the change queue's clock.
NOW = datetime(2026, 3, 20, 12, 0, tzinfo=timezone.utc)


def at(days: float = 0, hours: float = 0, *, now: datetime = NOW) -> datetime:
    """A moment *days* and *hours* from *now*."""
    return now + timedelta(days=days, hours=hours)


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
    last_notice_hours: int = 24,
    stage: str = "ONGOING",
    season_number: int = 1,
) -> str:
    """The season being raced, the league's season *season_number* at *stage*, started 1 March
    2026, with Division A (1) and Division B (2), and the modules given switched on; attendance
    calls its check-in 5 days before a round, sends its last notice *last_notice_hours* before (0
    for none) and closes it 2 hours before.

    Each round is a dict: `id`, `division` (1 unless given), `format` (NORMAL), `track` (Bahrain;
    None for none), `at` (its race moment), `status` (NOT_RUN), `not_held`, `phases` (the
    weather phases drawn, none unless given), `forecast` (the phase whose forecast stands, if
    any), `call` (its check-in call, last notice where one is sent, and distribution posted and
    standing), and `cleared` (its check-in taken down). Its number is its id."""
    db_path = str(tmp_path / "status.db")
    await run_migrations(db_path)
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO server_configs (server_id, manager_role_id, interaction_channel_id, "
            "log_channel_id, weather_module_enabled) VALUES (1, 100, 200, 300, ?)",
            (int(weather),),
        )
        await db.execute(
            "INSERT INTO seasons (id, season_number, start_date, status, stage) "
            "VALUES (1, ?, '2026-03-01', 'ACTIVE', ?)",
            (season_number, stage),
        )
        await db.execute(
            "INSERT INTO divisions (id, season_id, name, tier, mention_role_id, "
            "forecast_channel_id, status) VALUES (1, 1, 'Division A', 1, 11, 21, 'ACTIVE'), "
            "(2, 1, 'Division B', 2, 12, 22, 'ACTIVE')"
        )
        if attendance:
            await db.execute(
                "INSERT INTO attendance_config (id, module_enabled, rsvp_notice_days, "
                "rsvp_last_notice_hours, rsvp_deadline_hours) VALUES (1, 1, 5, ?, 2)",
                (last_notice_hours,),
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
                    r["id"], r.get("division", 1), r["id"], r.get("format", "NORMAL"),
                    r.get("track", "Bahrain"), r["at"].isoformat(),
                    int(1 in phases), int(2 in phases), int(3 in phases),
                    r.get("status", "NOT_RUN"), int(r.get("cleared", False)),
                    int(r.get("not_held", False)),
                ),
            )
            if r.get("forecast"):
                await db.execute(
                    "INSERT INTO forecast_messages (round_id, division_id, phase_number, "
                    "message_id, posted_at) VALUES (?, ?, ?, ?, '2026-03-01T00:00:00')",
                    (r["id"], r.get("division", 1), r["forecast"], 800 + r["id"]),
                )
            if r.get("call"):
                await db.execute(
                    "INSERT INTO rsvp_embed_messages (round_id, division_id, message_id, "
                    "channel_id, posted_at, last_notice_msg_ids, distribution_msg_ids) "
                    "VALUES (?, ?, ?, 'ch1', '2026-03-01T00:00:00', ?, ?)",
                    (
                        r["id"], r.get("division", 1), f"call{r['id']}",
                        json.dumps(["last"]) if last_notice_hours else None,
                        json.dumps([f"dist{r['id']}"]),
                    ),
                )
        await db.commit()
    return db_path


async def _arm(
    db_path: str,
    jobs: Any,
    round_ids: list[int],
    *,
    weather: bool = False,
    attendance: bool = False,
    results: bool = False,
) -> None:
    """Arm *round_ids* as approval arms them, through core's round jobs, against `NOW`: weather's
    forecasts 5 days, 2 days and 2 hours before and its clean-up a day after; the check-in called
    5 days before, its last notice 24 hours and its deadline 2 hours before, and its clean-up a
    day after; the results submission at the round's moment."""
    season_service = SeasonService(db_path)
    for round_id in round_ids:
        rnd = await season_service.get_round(round_id)
        assert rnd is not None
        leads: tuple[Any, ...] = ()
        if weather:
            leads += forecast_leads()
        if attendance:
            leads += check_in_leads()
        if results:
            leads += (submission_lead(),)
        jobs.arm_leads(rnd, leads, 1, rnd.division_id, NOW)


async def _status(db_path: str, jobs: Any, *, now: datetime = NOW, progress: Any = None) -> str:
    """The status of the season on *db_path* judged at *now*, read through the bot's
    `round_progress_read` (or the stand-in *progress*) and its `round_leads_read`."""
    from leaguebot.core.services.seasons.season_progress import build_season_status

    bot = await league_bot(db_path, round_jobs=jobs, real_config=True)
    return await build_season_status(
        db_path,
        jobs,
        now=now,
        round_progress_read=progress if progress is not None else bot.round_progress_read,
        round_leads_read=bot.round_leads_read,
    )


def _progress(heading: str, state: str | None, *steps: tuple[str, str, str]) -> Any:
    """A module's progress of one round: its *heading*, its own word *state*, and its *steps*,
    each (label, kind, the name of its `StepState`)."""
    from leaguebot.core.models.round_progress import RoundProgress, StepProgress, StepState

    return RoundProgress(
        heading=heading,
        state=state,
        steps=tuple(
            StepProgress(label=label, kind=kind, state=getattr(StepState, name))
            for label, kind, name in steps
        ),
    )


def _progress_hook(*modules: dict[int, Any], handed_to: list | None = None) -> Any:
    """A `round_progress_read` hook with one stand-in subscriber per *modules* entry, each
    handing back the progress it is given, by round id; each records the ids of the rounds, the
    moment and the scheduler's jobs it was handed in *handed_to*, where given."""
    from leaguebot.framework.utils.hooks import AwaitedHook

    hook = AwaitedHook()
    for progress in modules:
        async def subscriber(db_path, rounds, *, now, queued, _progress=progress):
            if handed_to is not None:
                handed_to.append((sorted(r.round_id for r in rounds), now, set(queued)))
            return _progress
        hook.subscribe(subscriber)
    return hook


# ---------------------------------------------------------------------------
# The forecasts
# ---------------------------------------------------------------------------


async def test_the_status_marks_a_round_s_forecast_phases_done_or_due(tmp_path, jobs) -> None:
    """Weather is on. Round 1 (Monaco) races in a week; its Phase 1 forecast has been drawn, and
    its forecasts are armed as approval arms them. Its forecasts line reads Phase 1 done, and
    Phases 2 and 3 and the clean-up due at their jobs' times."""
    race = at(days=7)
    db_path = await _season(
        tmp_path, [{"id": 1, "at": race, "track": "Monaco", "phases": (1,)}], weather=True
    )
    await _arm(db_path, jobs, [1], weather=True)

    status = await _status(db_path, jobs)

    assert module_line(round_block(status, "Division A", 1), FORECASTS) == (
        f"{FORECASTS} — {DONE} Phase 1 done · {DUE} Phase 2 due {ts(race - timedelta(days=2))} "
        f"· {DUE} Phase 3 due {ts(race - timedelta(hours=2))} "
        f"· {DUE} Clean-up due {ts(race + timedelta(days=1))}"
    )


async def test_the_status_shows_a_mystery_round_s_notice_not_its_phases(tmp_path, jobs) -> None:
    """Weather is on. Round 1 is a mystery round, with no track, racing in a week, its forecasts
    armed as approval arms them. Its block reads "Mystery" for its track, and its forecasts line
    the mystery notice due 5 days before the race and the clean-up a day after; no phase."""
    race = at(days=7)
    db_path = await _season(
        tmp_path, [{"id": 1, "at": race, "format": "MYSTERY", "track": None}], weather=True
    )
    await _arm(db_path, jobs, [1], weather=True)

    status = await _status(db_path, jobs)

    block = round_block(status, "Division A", 1)
    assert block[0] == f"**Round 1** · Mystery · {ts(race)}"
    assert module_line(block, FORECASTS) == (
        f"{FORECASTS} — {DUE} Mystery notice due {ts(race - timedelta(days=5))} "
        f"· {DUE} Clean-up due {ts(race + timedelta(days=1))}"
    )
    assert "Phase" not in status


@pytest.mark.parametrize(
    "phases,forecast,shown",
    [
        pytest.param((1, 2), None, "due", id="phase-3-to-come"),
        pytest.param((1, 2, 3), 3, "due", id="forecast-standing"),
        pytest.param((1, 2, 3), 2, "due", id="earlier-phase-standing"),
        pytest.param((1, 2, 3), None, "done", id="taken-down"),
    ],
)
async def test_the_status_shows_the_forecast_clean_up(
    tmp_path, jobs, phases, forecast, shown
) -> None:
    """Weather is on. Round 1 (Bahrain) races in a week, its forecasts armed as approval arms
    them; Phases 1 and 2 have been drawn, and Phase 3 too unless it is still to come; a forecast
    of the phase given stands, or none. Where a forecast stands, or Phase 3 is still to come, the
    clean-up is due a day after the race; where Round 1's Phase 3 was drawn but its Phase 2
    forecast stands, the clean-up deletes whichever of Phases 1 to 3 is still recorded (owner,
    2026-10-12), so it is still due; where every forecast has been taken down, it is done."""
    race = at(days=7)
    db_path = await _season(
        tmp_path, [{"id": 1, "at": race, "phases": phases, "forecast": forecast}], weather=True
    )
    await _arm(db_path, jobs, [1], weather=True)

    status = await _status(db_path, jobs)

    expected = (
        f"{DUE} Clean-up due {ts(race + timedelta(days=1))}" if shown == "due"
        else f"{DONE} Clean-up done"
    )
    assert module_line(round_block(status, "Division A", 1), FORECASTS).endswith(expected)


async def test_the_status_shows_no_weather_step_while_weather_is_off(tmp_path, jobs) -> None:
    """Every module is off. Round 1 (Monaco) and round 2, a mystery round with no track, race in
    a week. Nothing of the weather module is armed while it is off, and advance runs none of it,
    so the status lists both rounds with no forecasts line, and no mystery notice — as it shows no
    check-in while attendance is off (decided 2026-09-24, #426)."""
    db_path = await _season(tmp_path, [
        {"id": 1, "at": at(days=7), "track": "Monaco"},
        {"id": 2, "at": at(days=7), "format": "MYSTERY", "track": None},
    ])

    status = await _status(db_path, jobs)

    assert round_block(status, "Division A", 1)[0] == f"**Round 1** · Monaco · {ts(at(days=7))}"
    assert round_block(status, "Division A", 2)[0] == f"**Round 2** · Mystery · {ts(at(days=7))}"
    assert FORECASTS not in status
    assert "Mystery notice" not in status


async def test_the_status_marks_a_raced_round_s_weather_steps_as_passed_over(tmp_path, jobs) -> None:
    """Weather is on, and it is noon on 12 October 2026; no job is held. Round 1 (Bahrain) was
    raced an hour ago with none of its phases drawn; round 2 (Monza), raced an hour ago too, had
    Phases 1 and 2 drawn, Phase 3 never, and its Phase 2 forecast stands; round 3, a mystery
    round with no track, was raced an hour ago and its notice never went out; round 4 (Spa) races
    in a week. Advance passes over the weather steps of a raced round (the change queue drops
    them, A25), so each undone one reads passed over, not "no timer": round 1's clean-up has
    nothing standing to delete and is done, round 2's still has its Phase 2 forecast to delete
    and no timer. Round 4's steps all read due with no timer, and the status ends with the
    remedy."""
    now = datetime(2026, 10, 12, 12, 0, tzinfo=timezone.utc)
    raced, spa = at(hours=-1, now=now), at(days=7, now=now)
    db_path = await _season(tmp_path, [
        {"id": 1, "at": raced},
        {"id": 2, "at": raced, "track": "Monza", "phases": (1, 2), "forecast": 2},
        {"id": 3, "at": raced, "format": "MYSTERY", "track": None},
        {"id": 4, "at": spa, "track": "Spa"},
    ], weather=True)

    status = await _status(db_path, jobs, now=now)

    def line(number: int) -> str:
        return module_line(round_block(status, "Division A", number), FORECASTS)

    assert line(1) == (
        f"{FORECASTS} — {PASSED_OVER} Phase 1 passed over · {PASSED_OVER} Phase 2 passed over "
        f"· {PASSED_OVER} Phase 3 passed over · {DONE} Clean-up done"
    )
    assert line(2) == (
        f"{FORECASTS} — {DONE} Phase 1 done · {DONE} Phase 2 done "
        f"· {PASSED_OVER} Phase 3 passed over "
        f"· {NO_TIMER} Clean-up due {ts(raced + timedelta(days=1))} — no timer"
    )
    assert line(3).startswith(f"{FORECASTS} — {PASSED_OVER} Mystery notice passed over")
    assert line(4) == (
        f"{FORECASTS} — {NO_TIMER} Phase 1 due {ts(spa - timedelta(days=5))} — no timer "
        f"· {NO_TIMER} Phase 2 due {ts(spa - timedelta(days=2))} — no timer "
        f"· {NO_TIMER} Phase 3 due {ts(spa - timedelta(hours=2))} — no timer "
        f"· {NO_TIMER} Clean-up due {ts(spa + timedelta(days=1))} — no timer"
    )
    assert status.splitlines()[-1] == REARM_REMEDY


# ---------------------------------------------------------------------------
# The check-in
# ---------------------------------------------------------------------------


async def test_the_status_shows_a_standing_check_in_as_still_to_clear(tmp_path, jobs) -> None:
    """Attendance is on. Round 1 (Monaco) races in a week, its check-in armed as approval arms
    it; its call, last notice and distribution have been posted and still stand. Its check-in
    reads "closed", the call, the last notice and the deadline done, and the clean-up due a day
    after the race."""
    race = at(days=7)
    db_path = await _season(
        tmp_path, [{"id": 1, "at": race, "track": "Monaco", "call": True}], attendance=True
    )
    await _arm(db_path, jobs, [1], attendance=True)

    status = await _status(db_path, jobs)

    assert module_line(round_block(status, "Division A", 1), CHECK_IN) == (
        f"{CHECK_IN} — {CLOSED}: {DONE} Call done · {DONE} Last notice done "
        f"· {DONE} Deadline done · {DUE} Clean-up due {ts(race + timedelta(days=1))}"
    )


async def test_the_status_shows_a_cleared_check_in_as_done_throughout(tmp_path, jobs) -> None:
    """Attendance is on. Round 1 (Monaco) races in a week, nothing armed but its start, which
    approval arms whatever the modules, and its check-in has been taken down: its record went
    with its messages, which would otherwise read as a call still to come. Its check-in reads
    "cleared", every step done, and there is no remedy line."""
    db_path = await _season(
        tmp_path, [{"id": 1, "at": at(days=7), "track": "Monaco", "cleared": True}],
        attendance=True,
    )
    await _arm(db_path, jobs, [1], results=True)

    status = await _status(db_path, jobs)

    assert module_line(round_block(status, "Division A", 1), CHECK_IN) == (
        f"{CHECK_IN} — {CLEARED}: {DONE} Call done · {DONE} Last notice done "
        f"· {DONE} Deadline done · {DONE} Clean-up done"
    )
    assert "no timer" not in status


async def test_the_status_leaves_out_a_switched_off_last_notice(tmp_path, jobs) -> None:
    """Attendance is on with its last notice set to 0, so none is sent. Round 1 (Monaco) races in
    a week, its call and distribution posted and standing; round 2 (Spa) races in a fortnight and
    its check-in has been taken down. A step the league has switched off is left out rather than
    marked, as a module's steps are while it is off (decided 2026-09-24, #426): neither round's
    check-in names a last notice, round 1's reads "closed" with its call and deadline done, and
    round 2's "cleared" with its call, deadline and clean-up done."""
    db_path = await _season(tmp_path, [
        {"id": 1, "at": at(days=7), "track": "Monaco", "call": True},
        {"id": 2, "at": at(days=14), "track": "Spa", "cleared": True},
    ], attendance=True, last_notice_hours=0)

    status = await _status(db_path, jobs)

    assert "Last notice" not in status
    assert module_line(round_block(status, "Division A", 1), CHECK_IN).startswith(
        f"{CHECK_IN} — {CLOSED}: {DONE} Call done · {DONE} Deadline done · "
    )
    assert module_line(round_block(status, "Division A", 2), CHECK_IN) == (
        f"{CHECK_IN} — {CLEARED}: {DONE} Call done · {DONE} Deadline done · {DONE} Clean-up done"
    )


# ---------------------------------------------------------------------------
# Each step's job
# ---------------------------------------------------------------------------


async def _season_armed_as_approval_arms_it(tmp_path, jobs: Any) -> tuple[str, datetime]:
    """Weather, the check-in and results on; round 1 (Monaco) and round 2, a mystery round with
    no track, in Division A, and round 3 (Spa) in Division B, all racing in a week; every one of
    their jobs armed. The database and the race."""
    race = at(days=7)
    db_path = await _season(tmp_path, [
        {"id": 1, "at": race, "track": "Monaco"},
        {"id": 2, "at": race, "format": "MYSTERY", "track": None},
        {"id": 3, "at": race, "track": "Spa", "division": 2},
    ], weather=True, attendance=True, results=True)
    await _arm(db_path, jobs, [1, 2, 3], weather=True, attendance=True, results=True)
    return db_path, race


async def test_every_step_whose_job_is_held_reads_due_at_its_time(tmp_path, jobs) -> None:
    """Every step of a season armed as approval arms it has its job held: each reads due at its
    job's time, a mystery round's notice and its clean-up among them; the check-in "not called
    yet" and the results "not open yet"; nothing reads "no timer"."""
    db_path, race = await _season_armed_as_approval_arms_it(tmp_path, jobs)

    status = await _status(db_path, jobs)

    def due(label: str, **lead: float) -> str:
        return f"{DUE} {label} due {ts(race + timedelta(**lead))}"

    check_in = (
        f"{CHECK_IN} — {NOT_CALLED_YET}: {due('Call', days=-5)} · "
        f"{due('Last notice', hours=-24)} · {due('Deadline', hours=-2)} · "
        f"{due('Clean-up', days=1)}"
    )
    results = f"{RESULTS} — {NOT_OPEN_YET}: {due('Submission')}"
    phases = (
        f"{FORECASTS} — {due('Phase 1', days=-5)} · {due('Phase 2', days=-2)} · "
        f"{due('Phase 3', hours=-2)} · {due('Clean-up', days=1)}"
    )
    for division, number, forecasts in (
        ("Division A", 1, phases),
        ("Division A", 2, (
            f"{FORECASTS} — {due('Mystery notice', days=-5)} · {due('Clean-up', days=1)}"
        )),
        ("Division B", 3, phases),
    ):
        block = round_block(status, division, number)
        assert module_line(block, FORECASTS) == forecasts
        assert module_line(block, CHECK_IN) == check_in
        assert module_line(block, RESULTS) == results
    assert NO_TIMER not in status


@pytest.mark.parametrize(
    "round_id,kind,heading,label,lead",
    [
        (1, "weather_p1", FORECASTS, "Phase 1", timedelta(days=-5)),
        (1, "weather_p2", FORECASTS, "Phase 2", timedelta(days=-2)),
        (1, "weather_p3", FORECASTS, "Phase 3", timedelta(hours=-2)),
        (1, "cleanup", FORECASTS, "Clean-up", timedelta(days=1)),
        (1, "results", RESULTS, "Submission", timedelta(0)),
        (1, "rsvp_notice", CHECK_IN, "Call", timedelta(days=-5)),
        (1, "rsvp_last_notice", CHECK_IN, "Last notice", timedelta(hours=-24)),
        (1, "rsvp_deadline", CHECK_IN, "Deadline", timedelta(hours=-2)),
        (1, "rsvp_cleanup", CHECK_IN, "Clean-up", timedelta(days=1)),
        (2, "weather_p1", FORECASTS, "Mystery notice", timedelta(days=-5)),
        (2, "cleanup", FORECASTS, "Clean-up", timedelta(days=1)),
    ],
    ids=[
        "p1", "p2", "p3", "forecast-cleanup", "results", "call", "last-notice", "deadline",
        "check-in-cleanup", "mystery-notice", "mystery-cleanup",
    ],
)
async def test_a_job_taken_from_the_store_reads_as_no_timer(
    tmp_path, jobs, round_id, kind, heading, label, lead
) -> None:
    """A season armed as approval arms it (as above), with one job then taken from the store.
    The step it was armed for reads due at the round's moment plus its lead, with "no timer", and
    no other step of the round does: each step reads its own job and no other. A mystery round's
    notice is armed as `weather_p1`, so taking that job is what leaves its notice without one;
    its clean-up is armed as `cleanup`, as any round's is."""
    db_path, race = await _season_armed_as_approval_arms_it(tmp_path, jobs)
    jobs.cancel_round(round_id, only=frozenset({kind}))

    status = await _status(db_path, jobs)

    block = round_block(status, "Division A", round_id)
    assert f"{NO_TIMER} {label} due {ts(race + lead)} — no timer" in module_line(block, heading)
    assert "\n".join(block).count("no timer") == 1, block


# ---------------------------------------------------------------------------
# Core's layout
# ---------------------------------------------------------------------------


async def test_the_status_lists_a_division_s_rounds_in_the_order_they_race(tmp_path, jobs) -> None:
    """Every module is off. Division A holds round 1 (Monza), a fortnight ahead, and round 2
    (Bahrain), added after it but three days ahead. The status lists round 2 above round 1: a
    division's rounds in the order they race, not the order they were added."""
    db_path = await _season(tmp_path, [
        {"id": 1, "at": at(days=14), "track": "Monza"},
        {"id": 2, "at": at(days=3)},
    ])

    status = await _status(db_path, jobs)

    assert [block[0] for block in round_blocks(status, "Division A")] == [
        f"**Round 2** · Bahrain · {ts(at(days=3))}",
        f"**Round 1** · Monza · {ts(at(days=14))}",
    ]


async def test_core_lays_out_the_progress_each_module_hands_the_status(tmp_path, jobs) -> None:
    """Round 1 (Bahrain, Division A) and round 3 (Imola, Division B) race in three days and round
    2 (Jeddah, Division A) in seven; only round 1's results submission is armed. Two stand-in
    modules hand back their progress. The first, headed "Stand-in", reads round 1 "warming up"
    with step A done and step B (kind `results`) pending, and round 3 with no word of its own,
    step A passed over and step D (kind `results`) pending. The second, headed "Other", reads
    round 1's step C done and round 2 "all set" with step C (kind `results`) in hand on the
    change queue. Each round is listed under its division with a line per module that handed it
    anything, in the order the modules signed up: its heading, its word where it has one, and
    each step: done; due at its job's time (round 1's step B); in hand, due at its lead from the
    round's moment and with no "no timer" (round 2); passed over; or due with "no timer" (round
    3's step D, no job held). The status ends with the remedy. Each module is handed the
    season's rounds, the moment and the jobs the scheduler holds."""
    db_path = await _season(tmp_path, [
        {"id": 1, "at": at(days=3)},
        {"id": 2, "at": at(days=7), "track": "Jeddah"},
        {"id": 3, "at": at(days=3), "track": "Imola", "division": 2},
    ])
    await _arm(db_path, jobs, [1], results=True)
    handed: list = []
    hook = _progress_hook(
        {
            1: _progress("Stand-in", "warming up",
                         ("Step A", "kind_a", "DONE"), ("Step B", "results", "PENDING")),
            3: _progress("Stand-in", None,
                         ("Step A", "kind_a", "PASSED_OVER"), ("Step D", "results", "PENDING")),
        },
        {
            1: _progress("Other", None, ("Step C", "results", "DONE")),
            2: _progress("Other", "all set", ("Step C", "results", "IN_HAND")),
        },
        handed_to=handed,
    )

    status = await _status(db_path, jobs, progress=hook)

    assert round_blocks(status, "Division A") == [
        [
            f"**Round 1** · Bahrain · {ts(at(days=3))}",
            f"Stand-in — warming up: {DONE} Step A done · {DUE} Step B due {ts(at(days=3))}",
            f"Other — {DONE} Step C done",
        ],
        [
            f"**Round 2** · Jeddah · {ts(at(days=7))}",
            f"Other — all set: {DUE} Step C due {ts(at(days=7))}",
        ],
    ]
    assert round_blocks(status, "Division B") == [[
        f"**Round 3** · Imola · {ts(at(days=3))}",
        f"Stand-in — {PASSED_OVER} Step A passed over "
        f"· {NO_TIMER} Step D due {ts(at(days=3))} — no timer",
    ]]
    assert status.splitlines()[-1] == REARM_REMEDY
    assert handed == [([1, 2, 3], NOW, {(1, "results")})] * 2


async def test_the_status_lists_a_called_off_round_and_reads_a_round_without_a_track_as_mystery(
    tmp_path, jobs
) -> None:
    """Division A has round 1, with no track yet, racing in three days; round 2 (Jeddah), in five
    days but called off; and round 3 (Miami), raced yesterday and ended because every session was
    entered as not held. Division B was cancelled after round 5 (Monza) was raced twelve hours
    ago, now awaiting its results, and called off round 4 (Imola), which was to race in three days;
    the cancellation removed round 5's clean-ups, so the scheduler holds no job for them. A
    stand-in module reads every round's step A done, and two more hand round 5 its forecast
    clean-up and its check-in clean-up still pending. Division A's rounds are listed by race time:
    round 3 with its line (it was raced, not called off), round 1 with "Mystery" for its track and
    its line, and round 2 as the one line "called off". Division B's line marks it cancelled with
    no round remaining; round 5 keeps its lines, its two clean-ups passed over and neither without
    a timer, and round 4 is the one line "called off". No remedy closes the status."""
    db_path = await _season(tmp_path, [
        {"id": 1, "at": at(days=3), "track": None},
        {"id": 2, "at": at(days=5), "track": "Jeddah", "status": "CANCELLED"},
        {"id": 3, "at": at(days=-1), "track": "Miami", "status": "CANCELLED", "not_held": True},
        {"id": 4, "at": at(days=3), "track": "Imola", "division": 2, "status": "CANCELLED"},
        {"id": 5, "at": at(hours=-12), "track": "Monza", "division": 2,
         "status": "AWAITING_RESULTS"},
    ], weather=True, attendance=True)
    async with get_connection(db_path) as db:
        await db.execute("UPDATE divisions SET status = 'CANCELLED' WHERE id = 2")
        await db.commit()
    hook = _progress_hook(
        {rid: _progress("Stand-in", None, ("Step A", "kind_a", "DONE")) for rid in range(1, 6)},
        {5: _progress("Forecasts", None, ("Clean-up", "cleanup", "PENDING"))},
        {5: _progress("Check-in", None, ("Clean-up", "rsvp_cleanup", "PENDING"))},
    )

    status = await _status(db_path, jobs, progress=hook)

    assert round_blocks(status, "Division A") == [
        [f"**Round 3** · Miami · {ts(at(days=-1))}", f"Stand-in — {DONE} Step A done"],
        [f"**Round 1** · Mystery · {ts(at(days=3))}", f"Stand-in — {DONE} Step A done"],
        [f"**Round 2** · Jeddah · {CALLED_OFF} called off"],
    ]
    division_b = division_line(status, "Division B")
    assert "CANCELLED" in division_b.upper()
    assert division_b.endswith(f"{NEXT} Next round: None remaining")
    assert round_blocks(status, "Division B") == [
        [
            f"**Round 5** · Monza · {ts(at(hours=-12))}",
            f"Stand-in — {DONE} Step A done",
            f"Forecasts — {PASSED_OVER} Clean-up passed over",
            f"Check-in — {PASSED_OVER} Clean-up passed over",
        ],
        [f"**Round 4** · Imola · {CALLED_OFF} called off"],
    ]
    assert "no timer" not in status
    assert REARM_REMEDY not in status


async def test_the_status_shows_the_clean_ups_a_division_s_cancellation_did_as_done(
    tmp_path, jobs
) -> None:
    """Weather and attendance are on. Division B was cancelled after its round 1 (Monza) was
    raced twelve hours ago, its results in and its verdicts awaited; the cancellation took down its
    Phase 3 forecast and its check-in call, and no job is held for it. Round 1's forecasts and its
    check-in, "cleared", both read done throughout, the two clean-ups included, rather than passed
    over, and nothing reads "no timer"."""
    db_path = await _season(tmp_path, [
        {"id": 1, "at": at(hours=-12), "track": "Monza", "division": 2, "phases": (1, 2, 3),
         "status": "AWAITING_REPORT_VERDICTS", "cleared": True},
    ], weather=True, attendance=True)
    async with get_connection(db_path) as db:
        await db.execute("UPDATE divisions SET status = 'CANCELLED' WHERE id = 2")
        await db.commit()

    status = await _status(db_path, jobs)

    block = round_block(status, "Division B", 1)
    assert module_line(block, FORECASTS) == (
        f"{FORECASTS} — {DONE} Phase 1 done · {DONE} Phase 2 done · {DONE} Phase 3 done "
        f"· {DONE} Clean-up done"
    )
    assert module_line(block, CHECK_IN) == (
        f"{CHECK_IN} — {CLEARED}: {DONE} Call done · {DONE} Last notice done "
        f"· {DONE} Deadline done · {DONE} Clean-up done"
    )
    assert "no timer" not in status


@pytest.mark.parametrize("stage, header", [
    pytest.param("ONGOING", "**Season 2 — Ongoing**", id="ongoing"),
    pytest.param("ONGOING_SIGNUPS", "**Season 2 — Ongoing, signups open**", id="signups open"),
    pytest.param("ONGOING_PLACEMENTS", "**Season 2 — Ongoing, placements**", id="placements"),
    pytest.param(
        "PENDING_COMPLETION", "**Season 2 — Pending completion**", id="pending completion"
    ),
])
async def test_the_status_heads_the_season_by_its_number_and_its_stage_in_words(
    tmp_path, jobs, stage, header,
) -> None:
    """The season being raced, stored under id 1, is the league's season 2, and stands at one of
    the stages of an active season, with one round in Division A. The status heads it by its
    number and its stage in the words a league knows it by, and never by its stored status."""
    db_path = await _season(
        tmp_path, [{"id": 1, "at": at(days=7)}], season_number=2, stage=stage
    )

    status = await _status(db_path, jobs, progress=_progress_hook())

    assert status.splitlines()[0] == header
    assert "ACTIVE" not in status


@pytest.mark.parametrize("called_off", [
    pytest.param(False, id="no rounds at all"),
    pytest.param(True, id="every round called off"),
])
async def test_the_status_of_a_season_without_rounds_to_race(tmp_path, jobs, called_off) -> None:
    """The season being raced has no rounds at all; or only round 1 and round 2 of Division A,
    both called off. A stand-in module would read any round's step A done. Neither division has
    a next round ("None remaining"); Division A lists its called-off rounds, each as one line,
    or nothing; and no module's line appears."""
    rounds = [
        {"id": 1, "at": at(days=3), "status": "CANCELLED"},
        {"id": 2, "at": at(days=5), "track": "Jeddah", "status": "CANCELLED"},
    ] if called_off else []
    db_path = await _season(tmp_path, rounds)
    hook = _progress_hook({1: _progress("Stand-in", None, ("Step A", "kind_a", "DONE")),
                           2: _progress("Stand-in", None, ("Step A", "kind_a", "DONE"))})

    status = await _status(db_path, jobs, progress=hook)

    for division in ("Division A", "Division B"):
        assert division_line(status, division) == (
            f"**{division}** — {NEXT} Next round: None remaining"
        )
    assert round_blocks(status, "Division A") == ([
        [f"**Round 1** · Bahrain · {CALLED_OFF} called off"],
        [f"**Round 2** · Jeddah · {CALLED_OFF} called off"],
    ] if called_off else [])
    assert round_blocks(status, "Division B") == []
    assert "Stand-in" not in status


# ---------------------------------------------------------------------------
# The builder signs the modules up
# ---------------------------------------------------------------------------


async def test_the_builder_signs_weather_attendance_and_results_up_for_their_round_progress(
    tmp_path, monkeypatch,
) -> None:
    """Weather, attendance and results each hand back their progress of round 1. The hook as the
    builder makes it asks all three in the order the status lays their lines out (weather's
    forecasts, attendance's check-in, then results), each handed the database, the rounds, the
    moment the status judges at and the jobs the scheduler holds, and gathers what each hands
    back."""
    from tests.support.round_progress_hook import round_progress_read

    asked: list[tuple] = []
    for module, where in (
        ("weather", "leaguebot.weather.services.round_progress"),
        ("attendance", "leaguebot.attendance.services.hooks.round_progress"),
        ("results", "leaguebot.results.services.module.round_progress"),
    ):
        async def answer(db_path, rounds, *, now, queued, _module=module):
            asked.append((_module, db_path, rounds, now, queued))
            return {1: _module}
        monkeypatch.setattr(f"{where}.round_progress", answer)
    db_path = str(tmp_path / "signed_up.db")
    rounds: list = []
    queued = {(1, "weather_p1")}

    answers = await round_progress_read().call(db_path, rounds, now=NOW, queued=queued)

    assert asked == [
        (module, db_path, rounds, NOW, queued) for module in ("weather", "attendance", "results")
    ]
    assert answers == [{1: "weather"}, {1: "attendance"}, {1: "results"}]
