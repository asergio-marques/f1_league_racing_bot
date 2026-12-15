"""Unit tests for test_mode_service — the real-driver count, queue ordering, and review summary."""

from __future__ import annotations

import os
from datetime import datetime, timezone, timedelta
from typing import Any

import pytest
from apscheduler.jobstores.memory import MemoryJobStore
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from leaguebot.framework.db.database import get_connection, run_migrations
from leaguebot.core.models.round import read_scheduled_at
from leaguebot.framework.services.jobs.scheduler import SchedulerService
from leaguebot.core.services.seasons.season_service import SeasonService
from leaguebot.core.services.test_mode.test_mode_service import (
    count_live_real_drivers,
    get_next_pending_phase,
    build_review_summary,
)
from tests.support.pending_steps_hook import pending_steps_read
from tests.support.review_marks_hook import review_marks_read

#: The moment every step is judged at, as the command hands it from the change queue's clock: one
#: reading, so that the rounds seeded relative to it and the reads judging them agree.
NOW = datetime.now(timezone.utc)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

async def _seed(db_path: str, rounds: list[dict]) -> None:
    """Seed a server_config, active season, and the supplied rounds list.

    Each round dict may contain:
        division_id  (default 1)
        format       (default 'NORMAL')
        track_name   (default 'Bahrain')
        scheduled_at (default NOW + 7 days)
        phase1_done  (default 0)
        phase2_done  (default 0)
        phase3_done  (default 0)
    """
    async with get_connection(db_path) as db:
        # Server config (test_mode_active starts at 0 via migration default)
        await db.execute(
            "INSERT INTO server_configs "
            "(server_id, manager_role_id, interaction_channel_id, log_channel_id) "
            "VALUES (1, 100, 200, 300)"
        )
        # Season
        await db.execute(
            "INSERT INTO seasons (id, start_date, status, season_number) "
            "VALUES (1, '2026-01-01', 'ACTIVE', 1)"
        )
        # Two divisions with deterministic ids
        await db.execute(
            "INSERT INTO divisions "
            "(id, season_id, name, mention_role_id, forecast_channel_id) "
            "VALUES (1, 1, 'Division A', 11, 21)"
        )
        await db.execute(
            "INSERT INTO divisions "
            "(id, season_id, name, mention_role_id, forecast_channel_id) "
            "VALUES (2, 1, 'Division B', 12, 22)"
        )

        default_sched = (
            NOW + timedelta(days=7)
        ).strftime("%Y-%m-%dT%H:%M:%S+00:00")

        for i, r in enumerate(rounds, start=1):
            await db.execute(
                "INSERT INTO rounds "
                "(id, division_id, round_number, format, track_name, scheduled_at, "
                " phase1_done, phase2_done, phase3_done) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    i,
                    r.get("division_id", 1),
                    i,  # round_number matches insertion index
                    r.get("format", "NORMAL"),
                    r.get("track_name", "Bahrain"),
                    r.get("scheduled_at", default_sched),
                    r.get("phase1_done", 0),
                    r.get("phase2_done", 0),
                    r.get("phase3_done", 0),
                ),
            )
            if r.get("mystery_notice_given"):
                await db.execute("UPDATE rounds SET mystery_notice_given = 1 WHERE id = ?", (i,))

        await db.commit()


# ---------------------------------------------------------------------------
# count_live_real_drivers
# ---------------------------------------------------------------------------

async def _add_driver(db_path: str, user_id: str, state: str, *, test: bool = False) -> None:
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO driver_profiles "
            "(discord_user_id, current_state, is_test_driver) VALUES (?, ?, ?)",
            (user_id, state, 1 if test else 0),
        )
        await db.commit()


async def test_an_empty_server_holds_no_real_drivers(tmp_path) -> None:
    db_path = str(tmp_path / "bot.db")
    await run_migrations(db_path)
    await _seed(db_path, [])

    assert await count_live_real_drivers(db_path) == 0


@pytest.mark.parametrize(
    "state",
    ["PENDING_SIGNUP_COMPLETION", "PENDING_ADMIN_APPROVAL", "UNASSIGNED", "ASSIGNED"],
)
async def test_every_live_state_counts(state: str, tmp_path) -> None:
    """Anyone the league is holding — mid-signup, approved or placed — is a real driver."""
    db_path = str(tmp_path / "bot.db")
    await run_migrations(db_path)
    await _seed(db_path, [])
    await _add_driver(db_path, "5001", state)

    assert await count_live_real_drivers(db_path) == 1


async def test_a_former_driver_does_not_count(tmp_path) -> None:
    """A retained NOT_SIGNED_UP row is someone who has left, not a driver in the league."""
    db_path = str(tmp_path / "bot.db")
    await run_migrations(db_path)
    await _seed(db_path, [])
    await _add_driver(db_path, "5002", "NOT_SIGNED_UP")

    assert await count_live_real_drivers(db_path) == 0


async def test_fake_drivers_do_not_count(tmp_path) -> None:
    db_path = str(tmp_path / "bot.db")
    await run_migrations(db_path)
    await _seed(db_path, [])
    await _add_driver(db_path, "9000000000000000001", "ASSIGNED", test=True)
    await _add_driver(db_path, "5003", "ASSIGNED")

    assert await count_live_real_drivers(db_path) == 1


# ---------------------------------------------------------------------------
# The test-mode nationality switch. `/test-mode nationality` flips it through the change
# queue, and its tests are the command's, in `test_test_mode_cog_roster.py`.
# ---------------------------------------------------------------------------

async def test_nationality_toggle_starts_on(tmp_path) -> None:
    """Migration 042 defaults it on, as the signup setting it parallels defaults on."""
    db_path = str(tmp_path / "bot.db")
    await run_migrations(db_path)
    await _seed(db_path, [])
    async with get_connection(db_path) as db:
        row = await (
            await db.execute(
                "SELECT test_mode_nationality_required FROM server_configs "
                "WHERE server_id = 1"
            )
        ).fetchone()
    assert row["test_mode_nationality_required"] == 1


# ---------------------------------------------------------------------------
# get_next_pending_phase — queue ordering
# ---------------------------------------------------------------------------

async def test_empty_queue_returns_none(tmp_path) -> None:
    """All phases done → get_next_pending_phase returns None."""
    db_path = str(tmp_path / "bot.db")
    await run_migrations(db_path)
    await _seed_with_weather(db_path, [
        {"phase1_done": 1, "phase2_done": 1, "phase3_done": 1},
    ])
    result = await get_next_pending_phase(
        db_path, _StubScheduler(), now=NOW, pending_steps_read=pending_steps_read(),
    )
    assert result is None


async def test_mystery_round_notice_pending_returns_entry(tmp_path) -> None:
    """Mystery round with notice unsent (phase1_done=0) returns a phase_number=0 entry, found
    from database state and named by the `weather_p1` kind its job is armed under."""
    db_path = str(tmp_path / "bot.db")
    await run_migrations(db_path)
    await _seed_with_weather(db_path, [
        {"format": "MYSTERY", "phase1_done": 0, "phase2_done": 0, "phase3_done": 0},
    ])
    result = await get_next_pending_phase(
        db_path, _StubScheduler(), now=NOW, pending_steps_read=pending_steps_read(),
    )
    assert result is not None
    assert result["phase_number"] == 0
    assert result["kind"] == "weather_p1"


async def test_mystery_round_notice_done_excluded(tmp_path) -> None:
    """Mystery round with notice already sent (mystery_notice_given=1, Phase 1 not drawn) must
    not appear in queue."""
    db_path = str(tmp_path / "bot.db")
    await run_migrations(db_path)
    await _seed_with_weather(db_path, [
        {"format": "MYSTERY", "mystery_notice_given": 1},
    ])
    result = await get_next_pending_phase(
        db_path, _StubScheduler(), now=NOW, pending_steps_read=pending_steps_read(),
    )
    assert result is None


async def test_earliest_scheduled_round_comes_first(tmp_path) -> None:
    """The round with the earlier scheduled_at is returned first."""
    earlier = (NOW + timedelta(days=5)).strftime(
        "%Y-%m-%dT%H:%M:%S+00:00"
    )
    later = (NOW + timedelta(days=10)).strftime(
        "%Y-%m-%dT%H:%M:%S+00:00"
    )
    db_path = str(tmp_path / "bot.db")
    await run_migrations(db_path)
    await _seed_with_weather(db_path, [
        {"track_name": "Monza",   "scheduled_at": later,   "phase1_done": 0},
        {"track_name": "Bahrain", "scheduled_at": earlier, "phase1_done": 0},
    ])
    result = await get_next_pending_phase(
        db_path, _StubScheduler(), now=NOW, pending_steps_read=pending_steps_read(),
    )
    assert result is not None
    assert result["track_name"] == "Bahrain"
    assert result["phase_number"] == 1


async def test_division_id_tiebreak_same_scheduled_at(tmp_path) -> None:
    """When two rounds have the same scheduled_at, lower division id comes first."""
    shared_sched = (NOW + timedelta(days=7)).strftime(
        "%Y-%m-%dT%H:%M:%S+00:00"
    )
    db_path = str(tmp_path / "bot.db")
    await run_migrations(db_path)
    await _seed_with_weather(db_path, [
        # division_id=2 listed first in rounds to ensure ordering is by d.id not insert order
        {
            "division_id": 2,
            "track_name": "Imola",
            "scheduled_at": shared_sched,
            "phase1_done": 0,
        },
        {
            "division_id": 1,
            "track_name": "Bahrain",
            "scheduled_at": shared_sched,
            "phase1_done": 0,
        },
    ])
    result = await get_next_pending_phase(
        db_path, _StubScheduler(), now=NOW, pending_steps_read=pending_steps_read(),
    )
    assert result is not None
    assert result["division_id"] == 1
    assert result["track_name"] == "Bahrain"


async def test_no_active_season_returns_none(tmp_path) -> None:
    """Returns None when there is no season in ACTIVE status."""
    db_path = str(tmp_path / "bot.db")
    await run_migrations(db_path)
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO server_configs "
            "(server_id, manager_role_id, interaction_channel_id, log_channel_id) "
            "VALUES (1, 100, 200, 300)"
        )
        await db.execute(
            "INSERT INTO seasons (id, start_date, status) "
            "VALUES (1, '2026-01-01', 'SETUP')"  # SETUP, not ACTIVE
        )
        await db.commit()

    result = await get_next_pending_phase(
        db_path, _StubScheduler(), now=NOW, pending_steps_read=pending_steps_read(),
    )
    assert result is None


# ---------------------------------------------------------------------------
# build_review_summary
# ---------------------------------------------------------------------------

async def test_review_no_active_season(tmp_path) -> None:
    """Returns informative string when no active season exists."""
    db_path = str(tmp_path / "bot.db")
    await run_migrations(db_path)
    # No server_config or season seeded
    summary = await build_review_summary(
        db_path, now=NOW, review_marks_read=review_marks_read()
    )
    assert "No active season" in summary


@pytest.mark.xfail(strict=True, reason="#593: the review pads the track name to 15 characters")
async def test_review_shows_phase_status(tmp_path) -> None:
    """Summary includes P1/P2/P3 completion indicators for non-Mystery rounds, each round's line
    giving its track with no padding after it: Discord's font is not fixed-width, so padding
    never lines the rounds up (#593)."""
    db_path = str(tmp_path / "bot.db")
    await run_migrations(db_path)
    await _seed_with_weather(db_path, [
        {"phase1_done": 1, "phase2_done": 0, "phase3_done": 0, "track_name": "Monaco"},
    ])
    summary = await build_review_summary(
        db_path, now=NOW, review_marks_read=review_marks_read()
    )
    assert "  Round 1 · Monaco · " in summary
    assert "P1: ✅" in summary
    assert "P2: ⏳" in summary
    assert "P3: ⏳" in summary


async def test_review_mystery_round_shows_notice_not_phases(tmp_path) -> None:
    """Mystery rounds show 'Notice' status, not P1/P2/P3."""
    db_path = str(tmp_path / "bot.db")
    await run_migrations(db_path)
    await _seed_with_weather(db_path, [
        {
            "format": "MYSTERY",
            "track_name": "Silverstone",
            "phase1_done": 0,
            "phase2_done": 0,
            "phase3_done": 0,
        },
    ])
    summary = await build_review_summary(
        db_path, now=NOW, review_marks_read=review_marks_read()
    )
    assert "Silverstone" in summary
    assert "Notice: ⏳" in summary
    assert "P1:" not in summary
    assert "P2:" not in summary
    assert "P3:" not in summary


# ---------------------------------------------------------------------------
# Scheduler path — misfired-job / empty-store fallback
# ---------------------------------------------------------------------------
# A stub scheduler that returns a configurable set of pending jobs, used to
# exercise the `scheduler_service is not None` code path.  Returning an empty
# list simulates all APScheduler jobs having misfired or been evicted.
# ---------------------------------------------------------------------------

class _StubScheduler:
    def __init__(self, pending_jobs: list[dict] | None = None) -> None:
        self._jobs = pending_jobs or []

    def get_pending_advance_jobs(self, round_ids: set[int]) -> list[dict]:  # noqa: ARG002
        return [j for j in self._jobs if j["round_id"] in round_ids]

    def get_queued_events_for_rounds(
        self, round_ids: set[int]  # noqa: ARG002
    ) -> set[tuple[int, str]]:
        return set()


async def _seed_with_weather(db_path: str, rounds: list[dict]) -> None:
    """Seed like _seed but also enable the weather module."""
    await _seed(db_path, rounds)
    async with get_connection(db_path) as db:
        await db.execute(
            "UPDATE server_configs SET weather_module_enabled = 1 WHERE server_id = 1"
        )
        await db.commit()


async def _seed_with_attendance(db_path: str, rounds: list[dict]) -> None:
    """Seed like _seed_with_weather but also enable the attendance module."""
    await _seed_with_weather(db_path, rounds)
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO attendance_config "
            "(id, module_enabled) VALUES (1, 1)"
        )
        await db.commit()


async def test_misfired_fallback_returns_phase1(tmp_path) -> None:
    """Empty scheduler + weather enabled → phase 1 returned via DB flag fallback."""
    db_path = str(tmp_path / "bot.db")
    await run_migrations(db_path)
    await _seed_with_weather(db_path, [
        {"track_name": "Monza", "phase1_done": 0, "phase2_done": 0, "phase3_done": 0},
    ])
    result = await get_next_pending_phase(
        db_path, _StubScheduler(), now=NOW, pending_steps_read=pending_steps_read(),
    )
    assert result is not None
    assert result["phase_number"] == 1
    assert result["track_name"] == "Monza"


async def test_misfired_fallback_respects_phase_flags(tmp_path) -> None:
    """phase1_done=1, phase2_done=0 → fallback returns phase 2, not phase 1, of kind
    `weather_p2`."""
    db_path = str(tmp_path / "bot.db")
    await run_migrations(db_path)
    await _seed_with_weather(db_path, [
        {"track_name": "Spa", "phase1_done": 1, "phase2_done": 0, "phase3_done": 0},
    ])
    result = await get_next_pending_phase(
        db_path, _StubScheduler(), now=NOW, pending_steps_read=pending_steps_read(),
    )
    assert result is not None
    assert result["phase_number"] == 2
    assert result["kind"] == "weather_p2"


async def test_misfired_fallback_weather_disabled_skips_phases(tmp_path) -> None:
    """Weather module disabled → weather phases never returned even with empty scheduler."""
    db_path = str(tmp_path / "bot.db")
    await run_migrations(db_path)
    # _seed leaves weather_module_enabled=0 (default)
    await _seed(db_path, [
        {"track_name": "Monza", "phase1_done": 0, "phase2_done": 0, "phase3_done": 0},
    ])
    result = await get_next_pending_phase(
        db_path, _StubScheduler(), now=NOW, pending_steps_read=pending_steps_read(),
    )
    assert result is None


async def test_misfired_fallback_canonical_order(tmp_path) -> None:
    """Canonical order: P1 → RSVP-notice → P2 → RSVP-last → P3 → RSVP-deadline, each entry
    named by its job's kind: `weather_p1`, `rsvp_notice`, `weather_p2`, `rsvp_last_notice`,
    `weather_p3`, `rsvp_deadline`.

    Steps through one full round by calling get_next_pending_phase and manually
    advancing the relevant DB flag / RSVP row between each call.
    """
    db_path = str(tmp_path / "bot.db")
    await run_migrations(db_path)
    await _seed_with_attendance(db_path, [
        {"track_name": "Monaco", "phase1_done": 0, "phase2_done": 0, "phase3_done": 0},
    ])
    stub = _StubScheduler()

    # Step 1 — phase 1
    r = await get_next_pending_phase(
        db_path, stub, now=NOW, pending_steps_read=pending_steps_read(),
    )
    assert r is not None and (r["phase_number"], r["kind"]) == (1, "weather_p1")
    async with get_connection(db_path) as db:
        await db.execute("UPDATE rounds SET phase1_done = 1 WHERE id = 1")
        await db.commit()

    # Step 2 — RSVP notice (phase 5)
    r = await get_next_pending_phase(
        db_path, stub, now=NOW, pending_steps_read=pending_steps_read(),
    )
    assert r is not None and (r["phase_number"], r["kind"]) == (5, "rsvp_notice")
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO rsvp_embed_messages "
            "(round_id, division_id, message_id, channel_id, posted_at) "
            "VALUES (1, 1, 'msg1', 'ch1', '2026-01-01T00:00:00')"
        )
        await db.commit()

    # Step 3 — phase 2
    r = await get_next_pending_phase(
        db_path, stub, now=NOW, pending_steps_read=pending_steps_read(),
    )
    assert r is not None and (r["phase_number"], r["kind"]) == (2, "weather_p2")
    async with get_connection(db_path) as db:
        await db.execute("UPDATE rounds SET phase2_done = 1 WHERE id = 1")
        await db.commit()

    # Step 4 — RSVP last-notice (phase 6)
    r = await get_next_pending_phase(
        db_path, stub, now=NOW, pending_steps_read=pending_steps_read(),
    )
    assert r is not None and (r["phase_number"], r["kind"]) == (6, "rsvp_last_notice")
    async with get_connection(db_path) as db:
        await db.execute(
            "UPDATE rsvp_embed_messages SET last_notice_msg_id = 'msg2' "
            "WHERE round_id = 1 AND division_id = 1"
        )
        await db.commit()

    # Step 5 — phase 3
    r = await get_next_pending_phase(
        db_path, stub, now=NOW, pending_steps_read=pending_steps_read(),
    )
    assert r is not None and (r["phase_number"], r["kind"]) == (3, "weather_p3")
    async with get_connection(db_path) as db:
        await db.execute("UPDATE rounds SET phase3_done = 1 WHERE id = 1")
        await db.commit()

    # Step 6 — RSVP deadline (phase 7)
    r = await get_next_pending_phase(
        db_path, stub, now=NOW, pending_steps_read=pending_steps_read(),
    )
    assert r is not None and (r["phase_number"], r["kind"]) == (7, "rsvp_deadline")


async def test_earlier_misfired_round_beats_later_scheduler_job(tmp_path) -> None:
    """Earlier round with misfired phases must be advanced before a later
    round whose scheduler job is still pending, its entry named by the `weather_p1` kind. The
    earlier round is still to be raced: a raced round's weather steps are passed over (#439)."""
    earlier = (NOW + timedelta(days=2)).strftime(
        "%Y-%m-%dT%H:%M:%S+00:00"
    )
    later = (NOW + timedelta(days=5)).strftime(
        "%Y-%m-%dT%H:%M:%S+00:00"
    )
    db_path = str(tmp_path / "bot.db")
    await run_migrations(db_path)
    await _seed_with_weather(db_path, [
        {"track_name": "Bahrain",  "scheduled_at": earlier, "phase1_done": 0, "division_id": 1},
        {"track_name": "Monza",    "scheduled_at": later,   "phase1_done": 0, "division_id": 1},
    ])
    # Scheduler only knows about round 2 (round 1 jobs evicted after misfire)
    stub = _StubScheduler([{
        "job_id": "phase1_r2",
        "round_id": 2,
        "phase_number": 1,
        "kind": "weather_p1",
        "next_run_time": NOW + timedelta(days=5),
    }])
    result = await get_next_pending_phase(
        db_path, stub, now=NOW, pending_steps_read=pending_steps_read(),
    )
    assert result is not None
    assert result["track_name"] == "Bahrain"   # earlier round wins
    assert result["phase_number"] == 1
    assert result["kind"] == "weather_p1"


@pytest.mark.parametrize(
    "spa_phase_1_done,phase,kind",
    [
        pytest.param(False, 1, "weather_p1", id="Spa's Phase 1 next"),
        pytest.param(True, 5, "rsvp_notice", id="Spa's call next"),
    ],
)
async def test_an_earlier_round_s_step_whose_job_is_queued_waits_for_that_job(
    tmp_path, paused_round_jobs, spa_phase_1_done, phase, kind
) -> None:
    """Weather, the check-in and results are on. Division A's round 1 (Monaco) races a week
    ahead and Division B's round 2 (Spa) an hour after it, every job of both armed as approval
    arms them. Advance has run round 1's Phase 1 and its check-in call, and where
    *spa_phase_1_done* round 2's Phase 1 too, taking their jobs down. The next job by fire time
    is round 2's Phase 1, then its call, both five days before Spa (Phase 1 first, as the store
    breaks a tie by phase): advance offers it with its own job. Round 1's Phase 2 waits for its
    job, two days before Monaco, rather than being taken from database state ahead of it; only
    a step the job store cannot see is."""
    db_path = str(tmp_path / "two_divisions.db")
    await run_migrations(db_path)
    week = NOW + timedelta(days=7)
    await _seed_with_attendance(db_path, [
        {"track_name": "Monaco", "scheduled_at": week.isoformat(), "phase1_done": 1},
        {"track_name": "Spa", "division_id": 2,
         "scheduled_at": (week + timedelta(hours=1)).isoformat(),
         "phase1_done": int(spa_phase_1_done)},
    ])
    async with get_connection(db_path) as db:
        await db.execute("INSERT INTO results_module_config (id, module_enabled) VALUES (1, 1)")
        await db.execute(
            "INSERT INTO rsvp_embed_messages "
            "(round_id, division_id, message_id, channel_id, posted_at) "
            "VALUES (1, 1, 'call1', 'ch1', '2026-01-01T00:00:00')"
        )
        await db.commit()
    await _arm(db_path, paused_round_jobs, [1, 2])
    paused_round_jobs.cancel_round(1, only=frozenset({"weather_p1", "rsvp_notice"}))
    if spa_phase_1_done:
        paused_round_jobs.cancel_round(2, only=frozenset({"weather_p1"}))

    result = await get_next_pending_phase(
        db_path, paused_round_jobs, now=NOW, pending_steps_read=pending_steps_read(),
    )

    assert result is not None
    assert (result["round_id"], result["phase_number"]) == (2, phase)
    assert str(result["job_id"]).startswith(f"{kind}_")


# ---------------------------------------------------------------------------
# The two cleanups a day after the round (#425)
# ---------------------------------------------------------------------------
# A round's Phase 3 forecast and its check-in come down a day after it, and advance fires each
# as a step of its own (decided 2026-09-24): 8 for the forecast, 9 for the check-in.


async def _seed_all_done(db_path: str, rounds: list[dict], *, results: bool = False) -> None:
    """Seed with weather and attendance on, every round's forecasts published."""
    await _seed_with_attendance(
        db_path, [{"phase1_done": 1, "phase2_done": 1, "phase3_done": 1, **r} for r in rounds]
    )
    if results:
        async with get_connection(db_path) as db:
            await db.execute("INSERT INTO results_module_config (id, module_enabled) VALUES (1, 1)")
            await db.commit()


async def _stand(
    db_path: str,
    round_id: int,
    *,
    forecast: bool = False,
    call: bool = False,
    distributed: bool = True,
    status: str | None = None,
    forecast_phase: int = 3,
) -> None:
    """Record what is standing for *round_id*, and the state it is in: its forecast is of
    *forecast_phase*, Phase 3 unless given (0 a mystery round's notice)."""
    async with get_connection(db_path) as db:
        if forecast:
            await db.execute(
                "INSERT INTO forecast_messages "
                "(round_id, division_id, phase_number, message_id, posted_at) "
                "VALUES (?, 1, ?, ?, '2026-01-01T00:00:00')",
                (round_id, forecast_phase, 800 + round_id),
            )
        if call:
            await db.execute(
                "INSERT INTO rsvp_embed_messages "
                "(round_id, division_id, message_id, channel_id, posted_at, "
                " last_notice_msg_id, distribution_msg_id) "
                "VALUES (?, 1, ?, 'ch1', '2026-01-01T00:00:00', 'last', ?)",
                (round_id, f"call{round_id}", "dist" if distributed else None),
            )
        if status is not None:
            await db.execute("UPDATE rounds SET status = ? WHERE id = ?", (status, round_id))
        await db.commit()


#: The kind each phase's job is stored under, as the pending read hands it back with the job.
_KIND_OF_PHASE = {
    1: "weather_p1", 2: "weather_p2", 3: "weather_p3", 5: "rsvp_notice",
    6: "rsvp_last_notice", 7: "rsvp_deadline", 8: "cleanup", 9: "rsvp_cleanup",
}


def _job(round_id: int, phase: int, *, days: float) -> dict:
    return {
        "job_id": f"job_{phase}_r{round_id}",
        "round_id": round_id,
        "phase_number": phase,
        "kind": _KIND_OF_PHASE[phase],
        "next_run_time": NOW + timedelta(days=days),
    }


async def test_a_round_ends_with_its_forecast_then_its_check_in_coming_down(tmp_path) -> None:
    """With nothing else pending, what is left standing is what remains to take down — the
    forecast first, as the two fall together and it is the lower step. Each entry, found from
    database state, is named by its kind: `cleanup`, then `rsvp_cleanup`."""
    db_path = str(tmp_path / "cleanups_last.db")
    await run_migrations(db_path)
    await _seed_all_done(db_path, [{"track_name": "Monaco"}])
    await _stand(db_path, 1, forecast=True, call=True, status="FINAL")
    stub = _StubScheduler()

    first = await get_next_pending_phase(
        db_path, stub, now=NOW, pending_steps_read=pending_steps_read(),
    )
    assert first is not None and (first["phase_number"], first["kind"]) == (8, "cleanup")
    async with get_connection(db_path) as db:
        await db.execute("DELETE FROM forecast_messages")
        await db.commit()

    second = await get_next_pending_phase(
        db_path, stub, now=NOW, pending_steps_read=pending_steps_read(),
    )
    assert second is not None and (second["phase_number"], second["kind"]) == (9, "rsvp_cleanup")


async def test_a_cleared_round_is_not_offered_its_call_again(tmp_path) -> None:
    """Its call is gone and so is the row recording it — which is also what a round whose call
    is still to come looks like. The mark is what tells them apart, and without it advance
    would post the call of a round a day past (#425)."""
    db_path = str(tmp_path / "cleared.db")
    await run_migrations(db_path)
    await _seed_all_done(db_path, [{"track_name": "Monaco"}])
    async with get_connection(db_path) as db:
        await db.execute("UPDATE rounds SET checkin_cleared = 1 WHERE id = 1")
        await db.commit()

    assert await get_next_pending_phase(
        db_path, _StubScheduler(), now=NOW, pending_steps_read=pending_steps_read(),
    ) is None


async def test_a_round_start_already_asked_of_the_queue_is_not_offered_again(tmp_path) -> None:
    """Round 1's result submission is the step advance would offer, ahead of the round's cleanup
    job: result submission never comes from the job store, and falls a day before the cleanup.
    An advance has already asked the queue to open it, and the opening is not done: the next
    advance passes over the round start, since offering it again would ask for a second
    channel."""
    import json

    db_path = str(tmp_path / "round_start_in_hand.db")
    await run_migrations(db_path)
    await _seed_all_done(db_path, [{"track_name": "Monaco"}], results=True)
    await _stand(db_path, 1, call=True)
    scheduler = _StubScheduler([_job(1, 9, days=1)])
    offered = await get_next_pending_phase(
        db_path, scheduler, now=NOW, pending_steps_read=pending_steps_read(),
    )
    assert offered is not None and offered["phase_number"] == 4

    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO queued_changes (kind, dedup_key, payload, origin, state, what) "
            "VALUES ('results.submission.open', 'results.submission.open:1', ?, 'BOT', 'QUEUED', "
            "'opening the results submission')",
            (json.dumps({"round_id": 1}),),
        )
        await db.commit()

    again = await get_next_pending_phase(
        db_path, scheduler, now=NOW, pending_steps_read=pending_steps_read(),
    )

    assert again is None or again["phase_number"] != 4


async def test_a_finished_round_s_cleanup_job_is_not_stale(tmp_path) -> None:
    """A finished round offers no other step, which once meant any job of its was thrown away
    as stale. Its cleanups are still to run, the check-in clean-up's entry naming its kind,
    `rsvp_cleanup`."""
    db_path = str(tmp_path / "final_cleanup.db")
    await run_migrations(db_path)
    await _seed_all_done(db_path, [{"track_name": "Monaco"}], results=True)
    await _stand(db_path, 1, call=True, status="FINAL")

    result = await get_next_pending_phase(
        db_path, _StubScheduler([_job(1, 9, days=1)]), now=NOW,
        pending_steps_read=pending_steps_read(),
    )

    assert result is not None
    assert (result["phase_number"], result["job_id"]) == (9, "job_9_r1")
    assert result["kind"] == "rsvp_cleanup"


async def test_a_forecast_cleanup_with_no_forecast_standing_is_stale(tmp_path) -> None:
    """A round with no forecast recorded leaves nothing to take down, so its cleanup job is
    stale."""
    db_path = str(tmp_path / "nothing_to_clean.db")
    await run_migrations(db_path)
    await _seed_all_done(db_path, [{"track_name": "Monaco"}])
    await _stand(db_path, 1, status="FINAL")
    async with get_connection(db_path) as db:
        await db.execute("UPDATE rounds SET checkin_cleared = 1 WHERE id = 1")
        await db.commit()

    assert await get_next_pending_phase(
        db_path, _StubScheduler([_job(1, 8, days=1)]), now=NOW,
        pending_steps_read=pending_steps_read(),
    ) is None


async def test_an_earlier_round_s_cleanup_does_not_jump_a_later_round_s_step(tmp_path) -> None:
    """A double-header: Sunday's deadline falls before Saturday's cleanup. The check of the
    rounds before a job must not offer Saturday's cleanup ahead of it."""
    saturday = (NOW + timedelta(days=6)).strftime("%Y-%m-%dT%H:%M:%S+00:00")
    sunday = (NOW + timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%S+00:00")
    db_path = str(tmp_path / "double_header.db")
    await run_migrations(db_path)
    await _seed_all_done(
        db_path,
        [
            {"track_name": "Imola", "scheduled_at": saturday},
            {"track_name": "Monza", "scheduled_at": sunday},
        ],
    )
    await _stand(db_path, 1, call=True, status="FINAL")
    await _stand(db_path, 2, call=True, distributed=False)
    stub = _StubScheduler([_job(2, 7, days=6.9), _job(1, 9, days=7)])

    result = await get_next_pending_phase(
        db_path, stub, now=NOW, pending_steps_read=pending_steps_read(),
    )

    assert result is not None
    assert (result["round_id"], result["phase_number"]) == (2, 7)


async def test_the_database_fallback_offers_the_cleanups_last(tmp_path) -> None:
    """Round-by-round the fallback would reach a round's cleanup before the next round's first
    phase, though the cleanup falls days later; so every other step goes first."""
    db_path = str(tmp_path / "fallback_order.db")
    await run_migrations(db_path)
    await _seed_all_done(
        db_path, [{"track_name": "Imola"}, {"track_name": "Monza", "phase1_done": 0}]
    )
    await _stand(db_path, 1, call=True, status="FINAL")
    await _stand(db_path, 2, call=True)

    result = await get_next_pending_phase(
        db_path, _StubScheduler(), now=NOW, pending_steps_read=pending_steps_read(),
    )

    assert result is not None
    assert (result["round_id"], result["phase_number"]) == (2, 1)


@pytest.mark.parametrize("found", ["job in the store", "database fallback"])
async def test_a_forecast_cleanup_is_offered_for_an_earlier_phase_still_standing(
    tmp_path, found
) -> None:
    """Round 1 is finished, its check-in cleared, and its Phase 3 never posted, so its Phase 2
    forecast stands. A day after the race the clean-up deletes whichever of Phases 1 to 3 is
    still recorded (owner, 2026-10-12), so its cleanup (8) is offered, of kind `cleanup`: from its
    job in the store, or from the database once the store is empty."""
    db_path = str(tmp_path / "phase_2_standing.db")
    await run_migrations(db_path)
    await _seed_all_done(db_path, [{"track_name": "Monaco"}])
    await _stand(db_path, 1, forecast=True, forecast_phase=2, status="FINAL")
    async with get_connection(db_path) as db:
        await db.execute("UPDATE rounds SET checkin_cleared = 1 WHERE id = 1")
        await db.commit()
    stub = _StubScheduler([_job(1, 8, days=1)] if found == "job in the store" else [])

    result = await get_next_pending_phase(
        db_path, stub, now=NOW, pending_steps_read=pending_steps_read(),
    )

    assert result is not None
    assert (result["round_id"], result["phase_number"], result["kind"]) == (1, 8, "cleanup")


async def test_a_mystery_round_s_notice_is_offered_its_forecast_cleanup(tmp_path) -> None:
    """A finished mystery round, its check-in cleared, with its notice (phase 0) standing: the
    clean-up a day after the race deletes the notice as it deletes a forecast, so its cleanup (8)
    is offered, of kind `cleanup`: from its job in the store, or from the database once the store
    is empty."""
    db_path = str(tmp_path / "notice_standing.db")
    await run_migrations(db_path)
    await _seed_all_done(db_path, [{"track_name": None, "format": "MYSTERY"}])
    await _stand(db_path, 1, forecast=True, forecast_phase=0, status="FINAL")
    async with get_connection(db_path) as db:
        await db.execute("UPDATE rounds SET checkin_cleared = 1 WHERE id = 1")
        await db.commit()

    for stub in (_StubScheduler([_job(1, 8, days=1)]), _StubScheduler()):
        result = await get_next_pending_phase(
            db_path, stub, now=NOW, pending_steps_read=pending_steps_read(),
        )
        assert result is not None
        assert (result["round_id"], result["phase_number"], result["kind"]) == (1, 8, "cleanup")


# ---------------------------------------------------------------------------
# The review reports the cleanups (#425)
# ---------------------------------------------------------------------------
# Test mode shall report, for every round, which of its scheduled work has run and which
# remains — the cleanups a day after the round among it.


@pytest.mark.parametrize(
    "phase3_done,forecast_phase,shown",
    [(0, None, "Cleanup: ⏳"), (1, 3, "Cleanup: ⏳"), (1, 2, "Cleanup: ⏳"), (1, None, "Cleanup: ✅")],
    ids=["phase-3-to-come", "forecast-standing", "earlier-phase-standing", "taken-down"],
)
async def test_the_review_shows_the_forecast_cleanup(
    tmp_path, phase3_done, forecast_phase, shown
) -> None:
    """Where a forecast stands, of the phase given, the clean-up is still to come. Where Round
    1's Phase 3 was drawn but never posted, its Phase 2 forecast stands: the clean-up deletes
    whichever of Phases 1 to 3 is still recorded (owner, 2026-10-12), so the review shows it
    still to come."""
    db_path = str(tmp_path / "review_forecast_cleanup.db")
    await run_migrations(db_path)
    await _seed_with_weather(
        db_path, [{"phase1_done": 1, "phase2_done": 1, "phase3_done": phase3_done}]
    )
    if forecast_phase is None:
        await _stand(db_path, 1)
    else:
        await _stand(db_path, 1, forecast=True, forecast_phase=forecast_phase)

    assert shown in await build_review_summary(
        db_path, now=NOW, review_marks_read=review_marks_read()
    )


async def test_the_review_shows_a_standing_check_in_as_still_to_clear(tmp_path) -> None:
    db_path = str(tmp_path / "review_standing_call.db")
    await run_migrations(db_path)
    await _seed_with_attendance(db_path, [{"track_name": "Monaco"}])
    await _stand(db_path, 1, call=True)

    summary = await build_review_summary(
        db_path, now=NOW, review_marks_read=review_marks_read()
    )

    assert "RSVP: ✅  Last: ✅  Deadline: ✅  Cleared: ⏳" in summary


async def test_the_review_shows_a_cleared_check_in_as_done_throughout(tmp_path) -> None:
    """Its record went with its messages, which would otherwise read as a call still to come."""
    db_path = str(tmp_path / "review_cleared.db")
    await run_migrations(db_path)
    await _seed_with_attendance(db_path, [{"track_name": "Monaco"}])
    async with get_connection(db_path) as db:
        await db.execute("UPDATE rounds SET checkin_cleared = 1 WHERE id = 1")
        await db.commit()

    summary = await build_review_summary(
        db_path, now=NOW, review_marks_read=review_marks_read()
    )

    assert "RSVP: ✅  Last: ✅  Deadline: ✅  Cleared: ✅" in summary


# ---------------------------------------------------------------------------
# The review finds the scheduler's own jobs (#426)
# ---------------------------------------------------------------------------
# The review once looked for jobs under IDs of its own making — `phase1_r{id}`, `results_r{id}` —
# a shape no job has ever had, so every pending step read ⚠️ whether its job was queued or not.
# These tests arm their jobs with the production writers, never with hand-written IDs, so the
# review and the scheduler cannot drift apart unseen again.


@pytest.fixture
async def paused_round_jobs():
    """Core's round jobs over a `SchedulerService` on a real APScheduler, started paused so
    nothing it holds can fire.

    In memory rather than on SQLite: the store is not the subject, and a job store left holding a
    file fails only on Windows. Started, because a stopped scheduler keeps its jobs pending with
    no fire time at all. Handed a league database it never reads: arming a round and reading its
    jobs read none.
    """
    from tests.support.round_jobs import round_jobs_over

    service = SchedulerService.__new__(SchedulerService)
    service._scheduler = AsyncIOScheduler(jobstores={"default": MemoryJobStore()}, timezone="UTC")
    service._scheduler.start(paused=True)
    yield round_jobs_over(service, "unread.db")
    service._scheduler.shutdown(wait=False)


async def _arm(
    db_path: str,
    round_jobs: Any,
    round_ids: list[int],
    *,
    weather: bool = True,
    attendance: bool = True,
    last_notice_hours: int = 24,
) -> None:
    """Arm *round_ids* as approval arms them, through core's round jobs' `arm_leads`, against
    `NOW`, by which the rounds are placed: weather's packaged forecast leads and results'
    submission where *weather*, and attendance's check-in leads (5 days, *last_notice_hours*,
    2 hours) where *attendance*."""
    from tests.support.round_jobs import check_in_leads, forecast_leads, submission_lead

    season_service = SeasonService(db_path)
    for round_id in round_ids:
        rnd = await season_service.get_round(round_id)
        assert rnd is not None
        leads: tuple[Any, ...] = ()
        if weather:
            leads += (*forecast_leads(), submission_lead())
        if attendance:
            leads += check_in_leads(last_notice_hours=last_notice_hours)
        round_jobs.arm_leads(rnd, leads, 1, rnd.division_id, NOW)


async def _season_armed_as_approval_arms_it(tmp_path, round_jobs: Any) -> str:
    """Weather, the check-in and results on; a normal and a mystery round in Division A and a
    normal round in Division B, all a week ahead; every one of their jobs queued."""
    db_path = str(tmp_path / "review_jobs.db")
    await run_migrations(db_path)
    await _seed_with_attendance(
        db_path,
        [
            {"track_name": "Monaco"},
            {"format": "MYSTERY", "track_name": None},
            {"track_name": "Spa", "division_id": 2},
        ],
    )
    async with get_connection(db_path) as db:
        await db.execute("INSERT INTO results_module_config (id, module_enabled) VALUES (1, 1)")
        await db.commit()
    await _arm(db_path, round_jobs, [1, 2, 3])
    return db_path


def _round_row(summary: str, round_number: int) -> str:
    rows = [line for line in summary.splitlines() if line.startswith(f"  Round {round_number} ")]
    assert len(rows) == 1, summary
    return rows[0]


async def test_the_review_lists_a_division_s_rounds_in_the_order_they_race(tmp_path) -> None:
    """Division A holds round 1 (Monza), a fortnight ahead, and round 2 (Bahrain), added after it
    but three days ahead, both moments stored in UTC with their offset. The review lists round 2
    above round 1: a division's rounds in the order they race, not the order they were added."""
    db_path = str(tmp_path / "review_order.db")
    await run_migrations(db_path)
    await _seed(db_path, [
        {"track_name": "Monza", "scheduled_at": (NOW + timedelta(days=14)).isoformat()},
        {"track_name": "Bahrain", "scheduled_at": (NOW + timedelta(days=3)).isoformat()},
    ])

    summary = await build_review_summary(
        db_path, now=NOW, review_marks_read=review_marks_read()
    )

    assert summary.index(_round_row(summary, 2)) < summary.index(_round_row(summary, 1))


async def test_the_review_marks_every_queued_job_as_queued(tmp_path, paused_round_jobs) -> None:
    """Every step of a season armed as approval arms it has its job queued, and reads ⏳: a
    mystery round's notice and its clean-up among them."""
    db_path = await _season_armed_as_approval_arms_it(tmp_path, paused_round_jobs)

    summary = await build_review_summary(
        db_path, paused_round_jobs, now=NOW, review_marks_read=review_marks_read()
    )

    check_in = "Results: ⏳  |  RSVP: ⏳  Last: ⏳  Deadline: ⏳  Cleared: ⏳"
    assert _round_row(summary, 1).endswith(f"P1: ⏳  P2: ⏳  P3: ⏳  Cleanup: ⏳  |  {check_in}")
    assert _round_row(summary, 2).endswith(f"Notice: ⏳  Cleanup: ⏳  |  {check_in}")
    assert _round_row(summary, 3).endswith(f"P1: ⏳  P2: ⏳  P3: ⏳  Cleanup: ⏳  |  {check_in}")


@pytest.mark.parametrize(
    "round_id,event_type,cell",
    [
        (1, "weather_p1", "P1"),
        (1, "weather_p2", "P2"),
        (1, "weather_p3", "P3"),
        (1, "cleanup", "Cleanup"),
        (1, "results", "Results"),
        (1, "rsvp_notice", "RSVP"),
        (1, "rsvp_last_notice", "Last"),
        (1, "rsvp_deadline", "Deadline"),
        (1, "rsvp_cleanup", "Cleared"),
        (2, "weather_p1", "Notice"),
        (2, "cleanup", "Cleanup"),
    ],
    ids=[
        "p1", "p2", "p3", "forecast-cleanup", "results", "call", "last-notice", "deadline",
        "check-in-cleanup", "mystery-notice", "mystery-cleanup",
    ],
)
async def test_a_job_taken_from_the_store_reads_as_missing(
    tmp_path, paused_round_jobs, round_id, event_type, cell
) -> None:
    """Each cell reads its own job and no other. A mystery round's notice is armed as
    `weather_p1`, so taking that job away is what leaves its `Notice` without one; its clean-up
    is armed as `cleanup`, as any round's is."""
    db_path = await _season_armed_as_approval_arms_it(tmp_path, paused_round_jobs)
    paused_round_jobs.cancel_round(round_id, only=frozenset({event_type}))

    row = _round_row(
        await build_review_summary(
            db_path, paused_round_jobs, now=NOW, review_marks_read=review_marks_read()
        ),
        round_id,
    )

    assert f"{cell}: ⚠️" in row
    assert row.count("⚠️") == 1, row


async def test_the_review_shows_no_weather_step_while_weather_is_off(tmp_path) -> None:
    """Nothing of the weather module is armed while it is off, and advance runs none of it, so
    the review shows none of it — as it shows no result submission or check-in while theirs are
    off (decided 2026-09-24, #426). A mystery round's notice is a weather posting too."""
    db_path = str(tmp_path / "review_weather_off.db")
    await run_migrations(db_path)
    await _seed(db_path, [{"track_name": "Monaco"}, {"format": "MYSTERY", "track_name": None}])

    summary = await build_review_summary(
        db_path, now=NOW, review_marks_read=review_marks_read()
    )

    assert _round_row(summary, 1) and _round_row(summary, 2)
    for cell in ("P1:", "P2:", "P3:", "Cleanup:", "Notice:"):
        assert cell not in summary, summary


# ---------------------------------------------------------------------------
# A mystery round's weather jobs in advance (#426)
# ---------------------------------------------------------------------------
# A mystery round's notice is armed as `weather_p1`, with `weather_p2` and `weather_p3` beside it
# that do nothing when they fire. The job store knows nothing of formats, and advance once ran
# the three as weather Phases 1 to 3 — posting nothing and reporting success, or, where the round
# names its hidden track, forecasting it.


async def _mystery_round_armed(
    tmp_path, round_jobs: Any, *, notice_posted: bool
) -> str:
    """A mystery round a week ahead, weather and results on, its jobs armed as approval arms
    them; where *notice_posted*, its notice recorded as given and no Phase 1 drawn."""
    db_path = str(tmp_path / "mystery_jobs.db")
    await run_migrations(db_path)
    await _seed_with_weather(
        db_path,
        [{"format": "MYSTERY", "track_name": None, "mystery_notice_given": notice_posted}],
    )
    async with get_connection(db_path) as db:
        await db.execute("INSERT INTO results_module_config (id, module_enabled) VALUES (1, 1)")
        await db.commit()
    await _arm(db_path, round_jobs, [1], attendance=False)
    return db_path


async def test_a_mystery_round_s_queued_notice_is_advanced_as_the_notice(
    tmp_path, paused_round_jobs
) -> None:
    db_path = await _mystery_round_armed(tmp_path, paused_round_jobs, notice_posted=False)

    result = await get_next_pending_phase(
        db_path, paused_round_jobs, now=NOW, pending_steps_read=pending_steps_read(),
    )

    assert result is not None
    assert result["phase_number"] == 0
    assert str(result["job_id"]).startswith("weather_p1_")
    assert result["kind"] == "weather_p1"


async def test_a_mystery_round_s_notice_job_left_after_its_notice_is_stale(
    tmp_path, paused_round_jobs
) -> None:
    """A notice posted from database state can leave its job queued. Advancing that job would
    post the notice a second time, so the round's next step — its result submission — comes
    instead."""
    db_path = await _mystery_round_armed(tmp_path, paused_round_jobs, notice_posted=True)
    paused_round_jobs.cancel_round(1, only=frozenset({"weather_p2", "weather_p3"}))

    result = await get_next_pending_phase(
        db_path, paused_round_jobs, now=NOW, pending_steps_read=pending_steps_read(),
    )

    assert result is not None
    assert result["phase_number"] == 4


async def test_a_mystery_round_s_phase_2_and_3_jobs_are_passed_over(
    tmp_path, paused_round_jobs
) -> None:
    """They do nothing when they fire in a live season, so advance has nothing to fire for them:
    handed on as Phases 2 and 3, they reached the weather runners, which read no format."""
    db_path = await _mystery_round_armed(tmp_path, paused_round_jobs, notice_posted=True)
    paused_round_jobs.cancel_round(1, only=frozenset({"weather_p1"}))

    result = await get_next_pending_phase(
        db_path, paused_round_jobs, now=NOW, pending_steps_read=pending_steps_read(),
    )

    assert result is not None
    assert result["phase_number"] == 4


# ---------------------------------------------------------------------------
# A last notice switched off (#426)
# ---------------------------------------------------------------------------
# `/attendance config rsvp-last-notice 0` means no last notice is sent, and a live season arms no
# job for one. Advance once found one owing from database state regardless, and posted it.


async def _last_notice_switched_off(db_path: str) -> None:
    """The check-in on with its last notice set to 0, and round 1's call and distribution posted
    — so no last notice, the one a live season would never have sent."""
    fortnight = (NOW + timedelta(days=14)).strftime("%Y-%m-%dT%H:%M:%S+00:00")
    await run_migrations(db_path)
    await _seed(db_path, [{"track_name": "Monaco"}, {"track_name": "Spa", "scheduled_at": fortnight}])
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO attendance_config (id, module_enabled, rsvp_last_notice_hours) "
            "VALUES (1, 1, 0)"
        )
        await db.execute(
            "INSERT INTO rsvp_embed_messages "
            "(round_id, division_id, message_id, channel_id, posted_at, distribution_msg_id) "
            "VALUES (1, 1, 'call1', 'ch1', '2026-01-01T00:00:00', 'dist1')"
        )
        await db.commit()


async def test_a_switched_off_last_notice_is_never_offered(tmp_path, paused_round_jobs) -> None:
    db_path = str(tmp_path / "last_notice_off.db")
    await _last_notice_switched_off(db_path)
    await _arm(db_path, paused_round_jobs, [2], weather=False, last_notice_hours=0)

    result = await get_next_pending_phase(
        db_path, paused_round_jobs, now=NOW, pending_steps_read=pending_steps_read(),
    )

    assert result is not None
    assert (result["round_id"], result["phase_number"]) == (2, 5)


async def test_the_review_leaves_out_a_switched_off_last_notice(tmp_path) -> None:
    """A step the league has switched off is left out rather than marked, as a module's steps are
    while it is off (decided 2026-09-24, #426) — here, and where the check-in has come down."""
    db_path = str(tmp_path / "review_last_notice_off.db")
    await _last_notice_switched_off(db_path)
    async with get_connection(db_path) as db:
        await db.execute("UPDATE rounds SET checkin_cleared = 1 WHERE id = 2")
        await db.commit()

    summary = await build_review_summary(
        db_path, now=NOW, review_marks_read=review_marks_read()
    )

    assert "Last:" not in summary, summary
    assert _round_row(summary, 1).endswith("RSVP: ✅  Deadline: ✅  Cleared: ⏳")
    assert _round_row(summary, 2).endswith("RSVP: ✅  Deadline: ✅  Cleared: ✅")


# ---------------------------------------------------------------------------
# A mystery round's notice while weather is off (#426)
# ---------------------------------------------------------------------------


async def test_no_mystery_notice_is_offered_while_weather_is_off(tmp_path) -> None:
    """The notice is a weather posting, and a disabled module produces nothing: a live season
    arms no job for it. Advance once found it owing from database state regardless."""
    db_path = str(tmp_path / "mystery_weather_off.db")
    await run_migrations(db_path)
    await _seed(db_path, [{"format": "MYSTERY", "track_name": None}])

    assert await get_next_pending_phase(
        db_path, _StubScheduler(), now=NOW, pending_steps_read=pending_steps_read(),
    ) is None



# ---------------------------------------------------------------------------
# A weather step already in hand on the change queue (#439)
# ---------------------------------------------------------------------------


async def test_a_weather_step_in_hand_on_the_queue_is_not_offered_again(tmp_path) -> None:
    """Weather is on and round 1 (Monza) has none of its phases done; its scheduler job was
    cancelled by the advance that asked the change queue for its Phase 1, which waits there
    unrun. The next advance does not offer round 1's Phase 1 again. Before that change was
    asked, it was the step offered."""
    import json

    db_path = os.path.join(tmp_path, "test.db")
    await run_migrations(db_path)
    await _seed_with_weather(db_path, [{"track_name": "Monza"}])
    first = await get_next_pending_phase(
        db_path, _StubScheduler(), now=NOW, pending_steps_read=pending_steps_read(),
    )
    assert first is not None
    assert (first["round_id"], first["phase_number"]) == (1, 1)

    payload = {"round_id": 1, "phase": 1, "division_name": "Division A", "round_number": 1}
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO queued_changes (kind, dedup_key, payload, origin, state, what) "
            "VALUES ('weather.forecast', 'weather.forecast:1:1', ?, 'BOT', 'QUEUED', "
            "'drawing the Phase 1 forecast of round 1 in **Division A**')",
            (json.dumps(payload),),
        )
        await db.commit()

    result = await get_next_pending_phase(
        db_path, _StubScheduler(), now=NOW, pending_steps_read=pending_steps_read(),
    )
    assert result is None or (result["round_id"], result["phase_number"]) != (1, 1)


#: Each check-in step advance offers, by its phase: the change that asks for it, and the rows the
#: round holds when it is next (a call standing with or without its last notice, the deadline
#: marked or not, the round over).
_CHECK_IN_STEPS_IN_HAND = [
    pytest.param(5, "attendance.check_in.call", None, id="call"),
    pytest.param(6, "attendance.check_in.last_notice", (None, None), id="last notice"),
    pytest.param(7, "attendance.check_in.deadline", ("last", None), id="deadline"),
    pytest.param(9, "attendance.check_in.clean_up", ("last", "dist"), id="clean-up"),
]


@pytest.mark.parametrize("phase,kind,call", _CHECK_IN_STEPS_IN_HAND)
async def test_a_check_in_step_in_hand_on_the_queue_is_not_offered_again(
    tmp_path, phase, kind, call
) -> None:
    """Round 1's check-in call (5), last notice (6), deadline (7) or clean-up (9) is the step
    advance offers. An earlier advance has asked the change queue for it, cancelling its
    scheduler job, and it waits there unrun: the next advance does not offer the same step
    again, which would ask a second time."""
    import json

    db_path = str(tmp_path / "check_in_in_hand.db")
    await run_migrations(db_path)
    await _seed_all_done(db_path, [{"track_name": "Monaco"}])
    async with get_connection(db_path) as db:
        if call is not None:
            await db.execute(
                "INSERT INTO rsvp_embed_messages "
                "(round_id, division_id, message_id, channel_id, posted_at, "
                " last_notice_msg_id, distribution_msg_id) "
                "VALUES (1, 1, 'call1', 'ch1', '2026-01-01T00:00:00', ?, ?)",
                call,
            )
        if phase == 9:
            await db.execute("UPDATE rounds SET status = 'FINAL' WHERE id = 1")
        await db.commit()
    first = await get_next_pending_phase(
        db_path, _StubScheduler(), now=NOW, pending_steps_read=pending_steps_read(),
    )
    assert first is not None and (first["round_id"], first["phase_number"]) == (1, phase)

    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO queued_changes (kind, dedup_key, payload, origin, state, what) "
            "VALUES (?, ?, ?, 'BOT', 'QUEUED', 'a check-in step')",
            (kind, f"{kind}:1", json.dumps({"round_id": 1})),
        )
        await db.commit()

    again = await get_next_pending_phase(
        db_path, _StubScheduler(), now=NOW, pending_steps_read=pending_steps_read(),
    )
    assert again is None or (again["round_id"], again["phase_number"]) != (1, phase)


@pytest.mark.parametrize(
    "done,in_hand,phase,kind",
    [
        pytest.param(
            (1, 2), ("attendance.check_in.call",), 6, "rsvp_last_notice", id="last notice next"
        ),
        pytest.param(
            (1, 2, 3), ("attendance.check_in.call", "attendance.check_in.last_notice"), 7,
            "rsvp_deadline", id="deadline next",
        ),
    ],
)
async def test_a_check_in_step_still_on_the_queue_counts_as_done_when_choosing_the_next(
    tmp_path, paused_round_jobs, done, in_hand, phase, kind
) -> None:
    """Weather, the check-in and results are on, and round 1 (Monaco), a week ahead, is armed as
    approval arms it. Advance has been asked in quick succession: the weather phases in *done*
    have run, and the check-in steps in *in_hand* were asked of the change queue and wait there
    unrun, every one of their scheduler jobs cancelled by the advance that asked for it. The next
    advance offers the check-in's next step with its own job, in the order the jobs would have
    fired: the last notice before Phase 3, and the deadline before result submission. Counted
    as not done, the call in hand once left its last notice and deadline looking stale, and
    Phase 3 and then result submission came first."""
    import json

    db_path = str(tmp_path / "check_in_behind_the_queue.db")
    await run_migrations(db_path)
    await _seed_with_attendance(
        db_path, [{"track_name": "Monaco", **{f"phase{n}_done": 1 for n in done}}]
    )
    async with get_connection(db_path) as db:
        await db.execute("INSERT INTO results_module_config (id, module_enabled) VALUES (1, 1)")
        for change in in_hand:
            await db.execute(
                "INSERT INTO queued_changes (kind, dedup_key, payload, origin, state, what) "
                "VALUES (?, ?, ?, 'BOT', 'QUEUED', 'a check-in step')",
                (change, f"{change}:1", json.dumps({"round_id": 1})),
            )
        await db.commit()
    await _arm(db_path, paused_round_jobs, [1])
    asked = {f"weather_p{n}" for n in done} | {
        {"attendance.check_in.call": "rsvp_notice",
         "attendance.check_in.last_notice": "rsvp_last_notice"}[change]
        for change in in_hand
    }
    paused_round_jobs.cancel_round(1, only=frozenset(asked))

    result = await get_next_pending_phase(
        db_path, paused_round_jobs, now=NOW, pending_steps_read=pending_steps_read(),
    )

    assert result is not None
    assert (result["round_id"], result["phase_number"]) == (1, phase)
    assert str(result["job_id"]).startswith(f"{kind}_")


# ---------------------------------------------------------------------------
# A weather step of a round whose race has been run (#439)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("scheduler", ["job left in the store", "job store empty"])
async def test_a_raced_round_s_weather_steps_are_passed_over(tmp_path, scheduler) -> None:
    """Weather is on. Round 1 (Bahrain) was raced an hour ago with none of its phases done (the
    module was switched on after it), and round 2 (Monza) is a week ahead. The change queue
    drops a forecast for a race already run (A25), so advance offers round 2's Phase 1, and not
    round 1's: whether round 1's Phase 1 job is still in the store or the store is empty."""
    raced = (NOW - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%S+00:00")
    db_path = str(tmp_path / "raced.db")
    await run_migrations(db_path)
    await _seed_with_weather(db_path, [
        {"track_name": "Bahrain", "scheduled_at": raced},
        {"track_name": "Monza"},
    ])
    stub = {
        "job left in the store": _StubScheduler([_job(1, 1, days=-2)]),
        "job store empty": _StubScheduler(),
    }[scheduler]

    result = await get_next_pending_phase(
        db_path, stub, now=NOW, pending_steps_read=pending_steps_read(),
    )

    assert result is not None
    assert (result["round_id"], result["phase_number"]) == (2, 1)


async def test_a_raced_round_s_result_submission_is_still_offered(tmp_path) -> None:
    """Weather and results are on. Round 1 (Bahrain) was raced an hour ago with none of its
    phases done and no results submitted: advance passes over its weather steps alone, and
    offers its result submission, of kind `results`."""
    raced = (NOW - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%S+00:00")
    db_path = str(tmp_path / "raced_results.db")
    await run_migrations(db_path)
    await _seed_with_weather(db_path, [
        {"track_name": "Bahrain", "scheduled_at": raced},
        {"track_name": "Monza"},
    ])
    async with get_connection(db_path) as db:
        await db.execute("INSERT INTO results_module_config (id, module_enabled) VALUES (1, 1)")
        await db.commit()

    result = await get_next_pending_phase(
        db_path, _StubScheduler(), now=NOW, pending_steps_read=pending_steps_read(),
    )

    assert result is not None
    assert (result["round_id"], result["phase_number"], result["kind"]) == (1, 4, "results")


async def test_the_review_marks_a_raced_round_s_weather_steps_as_passed_over(tmp_path) -> None:
    """Weather is on, and it is noon on 12 October 2026; no job is queued. Round 1 (Bahrain) was
    raced an hour ago with none of its phases done; round 2 (Monza), raced an hour ago too, had
    Phases 1 and 2 done, Phase 3 never, and its Phase 2 forecast stands; round 3 is a mystery
    round raced an hour ago whose notice never went out; round 4 (Spa) is a week ahead. Advance
    passes over the weather steps of a raced round (the change queue drops them, A25), so the
    review marks each undone one ⏭️, not ⚠️ ("use /test-mode advance"): round 1's clean-up has
    nothing standing to delete and is done, round 2's still has its Phase 2 forecast to delete.
    Round 4's steps are still to be advanced, ⚠️ with no job, and the legend explains ⏭️."""
    now = datetime(2026, 10, 12, 12, 0, tzinfo=timezone.utc)
    raced = "2026-10-12T11:00:00+00:00"
    db_path = str(tmp_path / "review_raced.db")
    await run_migrations(db_path)
    await _seed_with_weather(db_path, [
        {"track_name": "Bahrain", "scheduled_at": raced},
        {"track_name": "Monza", "scheduled_at": raced, "phase1_done": 1, "phase2_done": 1},
        {"track_name": "Mystery", "scheduled_at": raced, "format": "MYSTERY"},
        {"track_name": "Spa", "scheduled_at": "2026-10-19T12:00:00+00:00"},
    ])
    await _stand(db_path, 2, forecast=True, forecast_phase=2)

    summary = await build_review_summary(
        db_path, _StubScheduler(), now=now, review_marks_read=review_marks_read()
    )

    assert "P1: ⏭️  P2: ⏭️  P3: ⏭️  Cleanup: ✅" in _round_row(summary, 1)
    assert "P1: ✅  P2: ✅  P3: ⏭️  Cleanup: ⚠️" in _round_row(summary, 2)
    assert "Notice: ⏭️" in _round_row(summary, 3)
    assert "P1: ⚠️  P2: ⚠️  P3: ⚠️  Cleanup: ⚠️" in _round_row(summary, 4)
    assert "⏭️ passed over (its race has been run)" in summary


@pytest.mark.parametrize("scheduler", ["job left in the store", "job store empty"])
async def test_a_raced_mystery_round_s_notice_is_passed_over(tmp_path, scheduler) -> None:
    """Weather is on, and it is noon on 12 October 2026. Round 1 is a mystery round raced an hour
    ago whose notice never went out, and round 2 (Monza) is a week ahead. The change queue drops
    a notice for a race already run (A25), so advance offers round 2's Phase 1, and not round
    1's notice: whether round 1's `weather_p1` job is still in the store or the store is
    empty."""
    now = datetime(2026, 10, 12, 12, 0, tzinfo=timezone.utc)
    db_path = str(tmp_path / "raced_mystery.db")
    await run_migrations(db_path)
    await _seed_with_weather(db_path, [
        {"track_name": "Mystery", "format": "MYSTERY", "scheduled_at": "2026-10-12T11:00:00+00:00"},
        {"track_name": "Monza", "scheduled_at": "2026-10-19T12:00:00+00:00"},
    ])
    stub = {
        "job left in the store": _StubScheduler([_job(1, 1, days=-2)]),
        "job store empty": _StubScheduler(),
    }[scheduler]

    result = await get_next_pending_phase(
        db_path, stub, now=now, pending_steps_read=pending_steps_read(),
    )

    assert result is not None
    assert (result["round_id"], result["phase_number"]) == (2, 1)


# ---------------------------------------------------------------------------
# The weather steps advance passes over, which its reply names (#439)
# ---------------------------------------------------------------------------


async def test_the_steps_passed_over_are_a_raced_round_s_undone_weather_steps(tmp_path) -> None:
    """Weather is on, and it is noon on 12 October 2026. Round 1 (Bahrain) was raced an hour ago
    with none of its phases done; round 2 is a mystery round raced an hour ago whose notice never
    went out; round 3 (Monza), raced too, had all three phases done; round 4 (Spa) is a week
    ahead. Advance passes over the weather steps of a raced round (owner, 2026-10-12, "Advance
    names what it skipped"), so the steps it names as passed over are round 1's Phases 1, 2 and
    3 and round 2's notice, in that order, and nothing of rounds 3 or 4."""
    from leaguebot.core.services.test_mode.test_mode_service import get_passed_over_steps

    now = datetime(2026, 10, 12, 12, 0, tzinfo=timezone.utc)
    raced = "2026-10-12T11:00:00+00:00"
    db_path = str(tmp_path / "passed_over.db")
    await run_migrations(db_path)
    await _seed_with_weather(db_path, [
        {"track_name": "Bahrain", "scheduled_at": raced},
        {"track_name": "Mystery", "scheduled_at": raced, "format": "MYSTERY"},
        {"track_name": "Monza", "scheduled_at": raced,
         "phase1_done": 1, "phase2_done": 1, "phase3_done": 1},
        {"track_name": "Spa", "scheduled_at": "2026-10-19T12:00:00+00:00"},
    ])

    steps = await get_passed_over_steps(db_path, now=now, pending_steps_read=pending_steps_read())

    assert [(step["round_number"], step["phase_number"]) for step in steps] == [
        (1, 1), (1, 2), (1, 3), (2, 0),
    ]
    assert {step["division_name"] for step in steps} == {"Division A"}


async def test_the_steps_passed_over_follow_the_order_the_rounds_raced(tmp_path) -> None:
    """Weather is on, and it is noon on 12 October 2026. Round 1 (Bahrain) was raced an hour ago
    and round 2 (Monza), added after it, two hours ago, neither with a phase done and both
    moments stored in UTC with their offset. The steps named as passed over are round 2's Phases
    1, 2 and 3, then round 1's: in the order the rounds raced, not the order they were added."""
    from leaguebot.core.services.test_mode.test_mode_service import get_passed_over_steps

    now = datetime(2026, 10, 12, 12, 0, tzinfo=timezone.utc)
    db_path = str(tmp_path / "passed_over_order.db")
    await run_migrations(db_path)
    await _seed_with_weather(db_path, [
        {"track_name": "Bahrain", "scheduled_at": "2026-10-12T11:00:00+00:00"},
        {"track_name": "Monza", "scheduled_at": "2026-10-12T10:00:00+00:00"},
    ])

    steps = await get_passed_over_steps(db_path, now=now, pending_steps_read=pending_steps_read())

    assert [(step["round_number"], step["phase_number"]) for step in steps] == [
        (2, 1), (2, 2), (2, 3), (1, 1), (1, 2), (1, 3),
    ]


async def test_no_step_is_passed_over_while_the_weather_module_is_off(tmp_path) -> None:
    """Weather is off, so nothing of it was armed and advance offers none of it: a raced round's
    undone phases are not named as passed over."""
    from leaguebot.core.services.test_mode.test_mode_service import get_passed_over_steps

    now = datetime(2026, 10, 12, 12, 0, tzinfo=timezone.utc)
    db_path = str(tmp_path / "passed_over_off.db")
    await run_migrations(db_path)
    await _seed(db_path, [{"track_name": "Bahrain", "scheduled_at": "2026-10-12T11:00:00+00:00"}])

    assert await get_passed_over_steps(
        db_path, now=now, pending_steps_read=pending_steps_read(),
    ) == []


async def _queue_forecast(db_path: str, round_id: int, phase: int) -> None:
    """A `weather.forecast` change for *phase* of *round_id* asked of the queue and not yet run."""
    import json

    payload = {"round_id": round_id, "phase": phase, "division_name": "Division A",
               "round_number": round_id}
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO queued_changes (kind, dedup_key, payload, origin, state, what) "
            "VALUES ('weather.forecast', ?, ?, 'BOT', 'QUEUED', 'drawing a forecast')",
            (f"weather.forecast:{round_id}:{phase}", json.dumps(payload)),
        )
        await db.commit()


@pytest.mark.parametrize("case, left", [
    pytest.param("FINAL", [], id="round final"),
    pytest.param("AWAITING_APPEAL_VERDICTS", [], id="round awaiting appeal verdicts"),
    pytest.param("phase 1 in hand", [2, 3], id="phase 1 in hand on the queue"),
    pytest.param("division cancelled", [], id="division cancelled"),
    pytest.param("round cancelled", [], id="round cancelled"),
])
async def test_a_raced_step_advance_would_not_offer_anyway_is_not_named_as_passed_over(
    tmp_path, case, left,
) -> None:
    """Weather is on, and it is noon on 12 October 2026. Round 1 (Bahrain) was raced an hour ago
    with none of its phases done, so Phases 1, 2 and 3 would be named as passed over. But advance
    offers nothing of a round that has ended (final, or its appeals being judged), of a cancelled
    round or division, nor a step already in hand on the change queue: so none of those is named
    either, and with Phase 1 in hand only Phases 2 and 3 are."""
    from leaguebot.core.services.test_mode.test_mode_service import get_passed_over_steps

    now = datetime(2026, 10, 12, 12, 0, tzinfo=timezone.utc)
    db_path = str(tmp_path / "passed_over_limits.db")
    await run_migrations(db_path)
    await _seed_with_weather(db_path, [
        {"track_name": "Bahrain", "scheduled_at": "2026-10-12T11:00:00+00:00"},
    ])
    if case == "phase 1 in hand":
        await _queue_forecast(db_path, 1, 1)
    else:
        sql = {
            "FINAL": "UPDATE rounds SET status = 'FINAL' WHERE id = 1",
            "AWAITING_APPEAL_VERDICTS":
                "UPDATE rounds SET status = 'AWAITING_APPEAL_VERDICTS' WHERE id = 1",
            "division cancelled": "UPDATE divisions SET status = 'CANCELLED' WHERE id = 1",
            "round cancelled": "UPDATE rounds SET status = 'CANCELLED' WHERE id = 1",
        }[case]
        async with get_connection(db_path) as db:
            await db.execute(sql)
            await db.commit()

    steps = await get_passed_over_steps(db_path, now=now, pending_steps_read=pending_steps_read())

    assert [step["phase_number"] for step in steps] == left



# ---------------------------------------------------------------------------
# The steps each module hands back, ordered by core
# ---------------------------------------------------------------------------
# Core reads the active season's rounds and asks each module, through the `pending_steps_read`
# hook, which of its steps are still pending and which advance passes over; it orders what they
# hand back and picks the first. Each subscriber here stands in for a module and hands back the
# steps it is given, as (round, phase, kind).

def _steps_hook(*modules, handed_to: list | None = None):
    """A `pending_steps_read` hook with one subscriber per *modules* entry, each a (pending,
    passed over) pair of (round, phase, kind) lists it hands back; each records the rounds and the
    moment it was handed in *handed_to*, where given."""
    from leaguebot.core.services.test_mode.test_mode_service import ModuleSteps, PendingStep
    from leaguebot.framework.utils.hooks import AwaitedHook

    hook = AwaitedHook()
    for pending, passed_over in modules:
        async def subscriber(db_path, rounds, *, now, _pending=pending, _over=passed_over):
            if handed_to is not None:
                handed_to.append((list(rounds), now))
            return ModuleSteps(
                pending=[PendingStep(*step) for step in _pending],
                passed_over=[PendingStep(*step) for step in _over],
            )
        hook.subscribe(subscriber)
    return hook


async def _three_rounds(db_path: str) -> None:
    """Round 1 (Division A) and round 3 (Division B) race in three days, round 2 (Division A) in
    seven: core reads them in the order 1, 3, 2."""
    in_days = lambda days: (NOW + timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S+00:00")
    await run_migrations(db_path)
    await _seed(db_path, [
        {"division_id": 1, "scheduled_at": in_days(3), "track_name": "Bahrain"},
        {"division_id": 1, "scheduled_at": in_days(7), "track_name": "Jeddah"},
        {"division_id": 2, "scheduled_at": in_days(3), "track_name": "Imola"},
    ])


@pytest.mark.parametrize("weather, attendance, results, expected", [
    pytest.param([(2, 1, "weather_p1")], [(1, 7, "rsvp_deadline")], [],
                 (1, 7, "rsvp_deadline", "Division A", "Bahrain"), id="an earlier round first"),
    pytest.param([(3, 1, "weather_p1"), (1, 3, "weather_p3")], [], [],
                 (1, 3, "weather_p3", "Division A", "Bahrain"), id="the division breaks a tie"),
    pytest.param([(1, 0, "weather_p1")], [(1, 5, "rsvp_notice")], [],
                 (1, 0, "weather_p1", "Division A", "Bahrain"), id="the notice before the call"),
    pytest.param([(1, 2, "weather_p2")], [(1, 5, "rsvp_notice")], [],
                 (1, 5, "rsvp_notice", "Division A", "Bahrain"), id="the call before phase 2"),
    pytest.param([(1, 3, "weather_p3")], [(1, 6, "rsvp_last_notice")], [],
                 (1, 6, "rsvp_last_notice", "Division A", "Bahrain"),
                 id="the last notice before phase 3"),
    pytest.param([(1, 3, "weather_p3")], [(1, 7, "rsvp_deadline")], [],
                 (1, 3, "weather_p3", "Division A", "Bahrain"), id="phase 3 before the deadline"),
    pytest.param([], [(1, 7, "rsvp_deadline")], [(1, 4, "results")],
                 (1, 7, "rsvp_deadline", "Division A", "Bahrain"),
                 id="the deadline before result submission"),
    pytest.param([(1, 8, "cleanup"), (2, 1, "weather_p1")], [], [],
                 (2, 1, "weather_p1", "Division A", "Jeddah"),
                 id="clean-ups after every other step"),
    pytest.param([(2, 8, "cleanup")], [(1, 9, "rsvp_cleanup")], [],
                 (1, 9, "rsvp_cleanup", "Division A", "Bahrain"),
                 id="the clean-ups in the order the rounds race"),
    pytest.param([], [], [], None, id="nothing pending"),
])
async def test_core_offers_the_first_of_the_steps_the_modules_hand_back(
    tmp_path, weather, attendance, results, expected,
) -> None:
    """The season has round 1 (Bahrain, Division A) and round 3 (Imola, Division B) racing in
    three days and round 2 (Jeddah, Division A) in seven, and the scheduler holds no job. Each
    module hands back the steps it has pending, and advance offers the first of them all: the
    earliest round first, a division breaking a tie, then within a round the notice or Phase 1,
    the check-in call, Phase 2, the last notice, Phase 3, the deadline and result submission;
    the clean-ups come after every other step of every round, in the order the rounds race."""
    from leaguebot.core.services.test_mode.test_mode_service import get_next_pending_phase

    db_path = str(tmp_path / "ordered.db")
    await _three_rounds(db_path)
    hook = _steps_hook((weather, []), (attendance, []), (results, []))

    entry = await get_next_pending_phase(
        db_path, _StubScheduler(), now=NOW, pending_steps_read=hook
    )

    if expected is None:
        assert entry is None
        return
    assert (
        entry["round_id"], entry["phase_number"], entry["kind"], entry["division_name"],
        entry["track_name"],
    ) == expected
    assert entry["job_id"] is None


@pytest.mark.parametrize("round_format, handed, jobs, expected", [
    pytest.param("MYSTERY", [[(1, 0, "weather_p1")]], [_job(1, 1, days=2)], (1, 0, "job_1_r1"),
                 id="a job taken as the step its module hands back for its kind"),
    pytest.param("NORMAL", [[]], [_job(1, 1, days=2)], None,
                 id="a job its module hands back no step for is stale"),
    pytest.param("NORMAL", [[(1, 4, "results")], [(2, 1, "weather_p1")]], [_job(2, 1, days=6)],
                 (1, 4, None), id="an earlier round's step before a later round's job"),
    pytest.param("NORMAL", [[(1, 2, "weather_p2")]], [_job(1, 1, days=2)], (1, 2, None),
                 id="a job whose step has run passed over for its round's next step"),
    pytest.param("NORMAL", [[(1, 1, "weather_p1"), (1, 2, "weather_p2")]],
                 [_job(2, 1, days=1), _job(1, 2, days=2)], (1, 1, None),
                 id="an earlier round's step before a later round's stale job"),
])
async def test_a_queued_job_is_offered_as_its_module_s_step(
    tmp_path, round_format, handed, jobs, expected,
) -> None:
    """Round 1 (Bahrain, Division A) races in three days and round 2 (Jeddah) in seven. The
    scheduler holds a `weather_p1` job, and each stand-in module hands back its pending steps.
    A job is offered as the step its module hands back for its round and kind, with the job's id:
    round 1 a mystery round, the one stand-in hands back its notice (Phase 0) under `weather_p1`.
    A job whose module hands back no step of its kind for its round is stale, and passed over.
    A step of an earlier round comes before a later round's job, with no job id of its own: one
    stand-in hands back round 1's result submission, the other round 2's Phase 1, whose job the
    scheduler holds. A job whose step has already run, though the scheduler still holds it, is
    passed over for its round's next real step: round 1's Phase 1 job held, weather hands back
    only its Phase 2, and Phase 2 is offered with no job id. A later round's stale job, first to
    fire, does not jump an earlier round's step: round 2's Phase 1 job held though weather owes
    round 2 nothing, round 1's Phase 1 misfired and its Phase 2 job held, and round 1's Phase 1 is
    offered."""
    from leaguebot.core.services.test_mode.test_mode_service import get_next_pending_phase

    db_path = str(tmp_path / "jobs.db")
    await _three_rounds(db_path)
    async with get_connection(db_path) as db:
        await db.execute("UPDATE rounds SET format = ? WHERE id = 1", (round_format,))
        await db.commit()
    hook = _steps_hook(*((pending, []) for pending in handed))

    entry = await get_next_pending_phase(
        db_path, _StubScheduler(jobs), now=NOW, pending_steps_read=hook
    )

    if expected is None:
        assert entry is None
        return
    assert (entry["round_id"], entry["phase_number"], entry["job_id"]) == expected


@pytest.mark.parametrize("status, not_held", [
    pytest.param("FINAL", 0, id="final"),
    pytest.param("AWAITING_APPEAL_VERDICTS", 0, id="its appeals being judged"),
    pytest.param("CANCELLED", 1, id="every session entered as not held"),
])
async def test_a_round_that_has_ended_is_offered_its_clean_ups_alone(
    tmp_path, status, not_held,
) -> None:
    """Round 1 (Bahrain) has ended, its appeals are being judged, or it ended cancelled because
    every session was entered as not held. Weather hands back its Phase 1 and its forecast
    clean-up, and results its submission: advance offers the clean-up alone, as a round that has
    ended offers nothing else."""
    from leaguebot.core.services.test_mode.test_mode_service import get_next_pending_phase

    db_path = str(tmp_path / "ended.db")
    await _three_rounds(db_path)
    async with get_connection(db_path) as db:
        await db.execute(
            "UPDATE rounds SET status = ?, not_held = ? WHERE id = 1", (status, not_held)
        )
        await db.execute("DELETE FROM rounds WHERE id IN (2, 3)")
        await db.commit()
    hook = _steps_hook(
        ([(1, 1, "weather_p1"), (1, 8, "cleanup")], []), ([(1, 4, "results")], []),
    )

    entry = await get_next_pending_phase(
        db_path, _StubScheduler(), now=NOW, pending_steps_read=hook
    )

    assert entry is not None
    assert (entry["round_id"], entry["phase_number"]) == (1, 8)


@pytest.mark.parametrize("status, not_held", [
    pytest.param("FINAL", 0, id="final"),
    pytest.param("CANCELLED", 1, id="every session entered as not held"),
])
async def test_the_steps_passed_over_are_the_modules_in_the_order_the_rounds_race(
    tmp_path, status, not_held,
) -> None:
    """Weather names Phase 1 of round 2 (Jeddah), Phases 3 and 2 of round 1 (Bahrain) and
    Phase 1 of round 3 (Imola) as passed over, in that order, and round 2 has ended: final, or
    cancelled because every session was entered as not held. Advance names round 1's Phases 2
    and 3, then round 3's Phase 1: by the order the rounds race, the division, then the phase,
    and nothing of a round that has ended."""
    from leaguebot.core.services.test_mode.test_mode_service import get_passed_over_steps

    db_path = str(tmp_path / "passed_over_gathered.db")
    await _three_rounds(db_path)
    async with get_connection(db_path) as db:
        await db.execute(
            "UPDATE rounds SET status = ?, not_held = ? WHERE id = 2", (status, not_held)
        )
        await db.commit()
    hook = _steps_hook(
        ([], [(2, 1, "weather_p1"), (1, 3, "weather_p3"), (1, 2, "weather_p2"),
              (3, 1, "weather_p1")]),
        ([], []),
    )

    steps = await get_passed_over_steps(db_path, now=NOW, pending_steps_read=hook)

    assert [(s["round_id"], s["phase_number"], s["kind"], s["track_name"]) for s in steps] == [
        (1, 2, "weather_p2", "Bahrain"), (1, 3, "weather_p3", "Bahrain"),
        (3, 1, "weather_p1", "Imola"),
    ]


async def test_each_module_is_handed_the_active_season_s_rounds_as_core_reads_them(
    tmp_path,
) -> None:
    """Round 1 (Bahrain) is to be raced, round 2 (Jeddah) ended cancelled because every session
    was entered as not held, and round 3 (Imola) was called off. Each of two modules is handed
    all three, in the order they race, as core reads them, and the moment advance judges
    at: round 2 for its clean-ups, round 3 for the notices its kept timers still owe. Rounds 1
    and 3 race at the same moment, so the division puts round 1 first: rounds 1, 3, 2."""
    from leaguebot.core.services.test_mode.test_mode_service import get_next_pending_phase

    db_path = str(tmp_path / "handed.db")
    await _three_rounds(db_path)
    async with get_connection(db_path) as db:
        await db.execute("UPDATE rounds SET status = 'CANCELLED', not_held = 1 WHERE id = 2")
        await db.execute("UPDATE rounds SET status = 'CANCELLED' WHERE id = 3")
        await db.commit()
    handed: list = []
    hook = _steps_hook(([], []), ([], []), handed_to=handed)

    await get_next_pending_phase(db_path, _StubScheduler(), now=NOW, pending_steps_read=hook)

    assert len(handed) == 2
    for rounds, now in handed:
        assert now == NOW
        assert [r.round_id for r in rounds] == [1, 3, 2]
        first = rounds[0]
        assert (
            first.round_number, first.division_id, first.division_name, first.format,
            first.track_name, first.status,
        ) == (1, 1, "Division A", "NORMAL", "Bahrain", "NOT_RUN")
        assert first.scheduled_at == read_scheduled_at(
            (NOW + timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%S+00:00")
        )
        assert [r.status for r in rounds[1:]] == ["CANCELLED", "CANCELLED"]


async def test_the_builder_signs_weather_attendance_and_results_up_for_their_steps(
    tmp_path, monkeypatch,
) -> None:
    """Weather hands back round 1's Phase 1, attendance its check-in call and results its result
    submission. The hook as the builder makes it asks all three, each handed the database, the
    rounds and the moment advance judges at, and gathers the step each hands back."""
    from leaguebot.core.services.test_mode.test_mode_service import ModuleSteps, PendingStep
    from tests.support.pending_steps_hook import pending_steps_read

    asked: dict[str, tuple] = {}
    for module, step in (
        ("weather", (1, 1, "weather_p1")),
        ("attendance", (1, 5, "rsvp_notice")),
        ("results", (1, 4, "results")),
    ):
        services = f"leaguebot.{module}.services" + {
            "attendance": ".hooks", "results": ".module",
        }.get(module, "")
        async def answer(db_path, rounds, *, now, _module=module, _step=step):
            asked[_module] = (db_path, rounds, now)
            return ModuleSteps(pending=[PendingStep(*_step)], passed_over=[])
        monkeypatch.setattr(f"{services}.test_mode_steps.pending_steps", answer)
    db_path = str(tmp_path / "signed_up.db")
    rounds: list = []

    answers = await pending_steps_read().call(db_path, rounds, now=NOW)

    assert sorted(asked) == ["attendance", "results", "weather"]
    for handed in asked.values():
        assert handed == (db_path, rounds, NOW)
    assert sorted(
        (step.round_id, step.phase_number, step.kind) for each in answers for step in each.pending
    ) == [(1, 1, "weather_p1"), (1, 4, "results"), (1, 5, "rsvp_notice")]


async def test_the_builder_signs_weather_results_and_attendance_up_for_their_review_marks(
    tmp_path, monkeypatch,
) -> None:
    """Weather, results and attendance each hand back their marks of round 1. The hook as the
    builder makes it asks all three in the order the review lays their marks out (weather,
    results, then attendance), each handed the database, the rounds, the moment the review judges
    at and the jobs the scheduler holds, and gathers the marks each hands back."""
    from tests.support.review_marks_hook import review_marks_read

    asked: list[tuple] = []
    for module, marks in (
        ("weather", [("P1", "✅")]),
        ("results", [("Results", "⏳")]),
        ("attendance", [("RSVP", "⚠️")]),
    ):
        services = f"leaguebot.{module}.services" + {
            "attendance": ".hooks", "results": ".module",
        }.get(module, "")
        async def answer(db_path, rounds, *, now, queued, _module=module, _marks=marks):
            asked.append((_module, db_path, rounds, now, queued))
            return {1: _marks}
        monkeypatch.setattr(f"{services}.test_mode_steps.review_marks", answer)
    db_path = str(tmp_path / "signed_up.db")
    rounds: list = []
    queued = {(1, "weather_p1")}

    answers = await review_marks_read().call(db_path, rounds, now=NOW, queued=queued)

    assert asked == [
        (module, db_path, rounds, NOW, queued) for module in ("weather", "results", "attendance")
    ]
    assert answers == [{1: [("P1", "✅")]}, {1: [("Results", "⏳")]}, {1: [("RSVP", "⚠️")]}]


# ---------------------------------------------------------------------------
# The marks each module hands the review, laid out by core
# ---------------------------------------------------------------------------
# Core reads the active season's rounds and lays out its divisions and rounds; each module hands
# back, through the `review_marks_read` hook, its own marks of each round. Each subscriber here
# stands in for a module and hands back the marks it is given, by round, as (label, mark) pairs.

def _marks_hook(*modules, handed_to: list | None = None):
    """A `review_marks_read` hook with one subscriber per *modules* entry, each the marks it hands
    back by round id, as (label, mark) pairs; each records the ids of the rounds, the moment and
    the scheduler's jobs it was handed in *handed_to*, where given."""
    from leaguebot.framework.utils.hooks import AwaitedHook

    hook = AwaitedHook()
    for marks in modules:
        async def subscriber(db_path, rounds, *, now, queued, _marks=marks):
            if handed_to is not None:
                handed_to.append(([r.round_id for r in rounds], now, queued))
            return _marks
        hook.subscribe(subscriber)
    return hook


@pytest.mark.parametrize("scheduler", ["a scheduler", "no scheduler"])
async def test_core_lays_out_the_marks_each_module_hands_the_review(tmp_path, scheduler) -> None:
    """The season, starting 1 January 2026, has round 1 (Bahrain, Division A) and round 3 (Imola,
    Division B) racing in three days and round 2 (Jeddah, Division A) in seven. One stand-in
    module marks round 1's P1 done and its P2 queued, and round 3's P1 missing its job; another
    marks round 1's results queued and round 2's finalized. The review heads the season, lists
    each division's rounds under it in the order they race, and writes each round's marks after
    its number, track and date: each module's in turn, apart by a bar, a module that hands nothing
    for a round showing nothing of it. Each module is handed the rounds, the moment the review
    judges at and the jobs the scheduler holds, where there is a scheduler; and with a scheduler
    the review ends with the legend of the marks."""
    db_path = str(tmp_path / "laid_out.db")
    await _three_rounds(db_path)
    handed: list = []
    hook = _marks_hook(
        {1: [("P1", "✅"), ("P2", "⏳")], 3: [("P1", "⚠️")]},
        {1: [("Results", "⏳")], 2: [("Results", "✅ finalized")]},
        handed_to=handed,
    )
    stub = _StubScheduler() if scheduler == "a scheduler" else None

    summary = await build_review_summary(db_path, stub, now=NOW, review_marks_read=hook)

    def day(days: int) -> str:
        return (NOW + timedelta(days=days)).date().isoformat()

    lines = [
        "**Season 1 — Ongoing**",
        "",
        "**Division A**",
        f"  Round 1 · {'Bahrain':<15} · {day(3)}  P1: ✅  P2: ⏳  |  Results: ⏳",
        f"  Round 2 · {'Jeddah':<15} · {day(7)}  Results: ✅ finalized",
        "",
        "**Division B**",
        f"  Round 3 · {'Imola':<15} · {day(3)}  P1: ⚠️",
    ]
    if stub is not None:
        lines += [
            "",
            "*Legend: ✅ done  ⏳ pending (job scheduled)  ⚠️ pending (no job — use /test-mode "
            "advance)  ⏭️ passed over (its race has been run)*",
        ]
    assert summary == "\n".join(lines)
    queued = set() if stub is not None else None
    assert handed == [([1, 2, 3], NOW, queued), ([1, 2, 3], NOW, queued)]


async def test_the_review_leaves_out_cancelled_rounds_and_reads_a_round_without_a_track_as_tba(
    tmp_path,
) -> None:
    """Division A has round 1, with no track yet, racing in three days; round 2, called off; and
    round 3, cancelled because every session was entered as not held. Division B was cancelled,
    with round 4 (Imola) in it. A stand-in module marks every round's P1 done. The review lists
    round 1 alone, its track read as TBA, and no division B; and the module is handed round 1
    alone."""
    in_days = lambda days: (NOW + timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S+00:00")
    db_path = str(tmp_path / "left_out.db")
    await run_migrations(db_path)
    await _seed(db_path, [
        {"division_id": 1, "scheduled_at": in_days(3), "track_name": None},
        {"division_id": 1, "scheduled_at": in_days(5), "track_name": "Jeddah"},
        {"division_id": 1, "scheduled_at": in_days(-1), "track_name": "Miami"},
        {"division_id": 2, "scheduled_at": in_days(3), "track_name": "Imola"},
    ])
    async with get_connection(db_path) as db:
        await db.execute("UPDATE rounds SET status = 'CANCELLED' WHERE id = 2")
        await db.execute("UPDATE rounds SET status = 'CANCELLED', not_held = 1 WHERE id = 3")
        await db.execute("UPDATE divisions SET status = 'CANCELLED' WHERE id = 2")
        await db.commit()
    handed: list = []
    hook = _marks_hook({rid: [("P1", "✅")] for rid in (1, 2, 3, 4)}, handed_to=handed)

    summary = await build_review_summary(db_path, None, now=NOW, review_marks_read=hook)

    assert summary == "\n".join([
        "**Season 1 — Ongoing**",
        "",
        "**Division A**",
        f"  Round 1 · {'TBA':<15} · {(NOW + timedelta(days=3)).date().isoformat()}  P1: ✅",
    ])
    assert handed == [([1], NOW, None)]


@pytest.mark.parametrize("stage, header", [
    pytest.param("ONGOING", "**Season 2 — Ongoing**", id="ongoing"),
    pytest.param("ONGOING_SIGNUPS", "**Season 2 — Ongoing, signups open**", id="signups open"),
    pytest.param("ONGOING_PLACEMENTS", "**Season 2 — Ongoing, placements**", id="placements"),
    pytest.param(
        "PENDING_COMPLETION", "**Season 2 — Pending completion**", id="pending completion"
    ),
])
async def test_the_review_heads_the_season_by_its_number_and_its_stage_in_words(
    tmp_path, stage, header,
) -> None:
    """The active season, stored under id 1, is the league's season 2, and stands at one of the
    stages of an active season, with one round in Division A. The review heads it by its number
    and its stage in the words a league knows it by, and never by its stored status."""
    db_path = str(tmp_path / "heading.db")
    await run_migrations(db_path)
    await _seed(db_path, [{}])
    async with get_connection(db_path) as db:
        await db.execute("UPDATE seasons SET season_number = 2, stage = ? WHERE id = 1", (stage,))
        await db.commit()

    summary = await build_review_summary(
        db_path, None, now=NOW, review_marks_read=_marks_hook()
    )

    assert summary.splitlines()[0] == header
    assert "ACTIVE" not in summary


@pytest.mark.parametrize("cancelled", [
    pytest.param(False, id="no rounds at all"),
    pytest.param(True, id="every round cancelled"),
])
async def test_the_review_of_an_active_season_without_rounds(tmp_path, cancelled) -> None:
    """The active season, starting 1 January 2026, has no rounds at all; or only round 1, called
    off, and round 2, cancelled because every session was entered as not held. A stand-in module
    would mark any round's P1 done. The review, with a scheduler, reads the season's heading and
    that no rounds have been configured yet, and nothing else, not even the legend; and no module
    is handed a round."""
    db_path = str(tmp_path / "no_rounds.db")
    await run_migrations(db_path)
    await _seed(db_path, [{}, {}] if cancelled else [])
    if cancelled:
        async with get_connection(db_path) as db:
            await db.execute("UPDATE rounds SET status = 'CANCELLED' WHERE id = 1")
            await db.execute("UPDATE rounds SET status = 'CANCELLED', not_held = 1 WHERE id = 2")
            await db.commit()
    handed: list = []
    hook = _marks_hook({1: [("P1", "✅")], 2: [("P1", "✅")]}, handed_to=handed)

    summary = await build_review_summary(
        db_path, _StubScheduler(), now=NOW, review_marks_read=hook
    )

    assert summary == "**Season 1 — Ongoing**\n\nNo rounds have been configured yet."
    assert all(round_ids == [] for round_ids, _, _ in handed)
