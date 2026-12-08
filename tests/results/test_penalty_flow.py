"""Integration tests for the post-submission penalty review flow (T033).

Tests set up an in-memory SQLite DB with season/division/round/results and
verify that the penalty application and finalization path produces the correct
DB state.  Discord interactions are fully mocked.
"""
from __future__ import annotations

import datetime

import pytest

from leaguebot.framework.db.database import get_connection, run_migrations
from leaguebot.results.models.points_config import SessionType
from leaguebot.results.services.review.penalty_service import StagedPenalty, apply_penalties_on
from leaguebot.results.services.review.review_prompts import (
    channel_in_penalty_review_on,
    is_channel_in_penalty_review,
)
from tests.support.teams import seed_team_instances


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


async def _bootstrap(db_path: str):
    """Insert minimal rows: server → season → division → round → points config.

    Returns (season_id, division_id, round_id).
    """
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO server_configs "
            "(server_id, interaction_role_id, interaction_channel_id, log_channel_id) "
            "VALUES (1, 10, 20, 30)"
        )
        cursor = await db.execute(
            "INSERT INTO seasons (start_date, status, season_number) "
            "VALUES ('2026-01-01', 'ACTIVE', 1)"
        )
        season_id = cursor.lastrowid
        cursor = await db.execute(
            "INSERT INTO divisions (season_id, name, mention_role_id, forecast_channel_id) "
            "VALUES (?, 'Main', 777, 888)",
            (season_id,),
        )
        division_id = cursor.lastrowid
        await seed_team_instances(db, division_id, 100, 200, 300)
        cursor = await db.execute(
            "INSERT INTO rounds (division_id, round_number, format, scheduled_at) "
            "VALUES (?, 1, 'NORMAL', '2026-01-01T18:00:00+00:00')",
            (division_id,),
        )
        round_id = cursor.lastrowid
        # Points: P1=25, P2=18
        for pos, pts in [(1, 25), (2, 18)]:
            await db.execute(
                "INSERT INTO season_points_entries "
                "(season_id, config_name, session_type, position, points) "
                "VALUES (?, 'STD', 'FEATURE_RACE', ?, ?)",
                (season_id, pos, pts),
            )
        await db.commit()
    return season_id, division_id, round_id


async def _insert_feature_race(db_path: str, round_id: int, division_id: int) -> int:
    """Insert a 2-driver FEATURE_RACE session. Returns sr_id."""
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "INSERT INTO session_results (round_id, division_id, session_type, status) "
            "VALUES (?, ?, 'FEATURE_RACE', 'ACTIVE')",
            (round_id, division_id),
        )
        sr_id = cursor.lastrowid
        # P1: driver 1 — 20:00.000 = 1200000ms, fastest lap 1:30.000
        await db.execute(
            "INSERT INTO race_session_results "
            "(session_result_id, driver_user_id, team_instance_id, finishing_position, "
            "outcome, base_time_ms, laps_behind, ingame_time_penalties_ms, "
            "postrace_time_penalties_ms, appeal_time_penalties_ms, "
            "fastest_lap, fastest_lap_bonus, points_awarded) "
            "VALUES (?, 1, 100, 1, 'CLASSIFIED', 1200000, NULL, 0, 0, 0, '1:30.000', 1, 25)",
            (sr_id,),
        )
        # P2: driver 2 — 20:10.000 = 1210000ms, no fastest lap
        await db.execute(
            "INSERT INTO race_session_results "
            "(session_result_id, driver_user_id, team_instance_id, finishing_position, "
            "outcome, base_time_ms, laps_behind, ingame_time_penalties_ms, "
            "postrace_time_penalties_ms, appeal_time_penalties_ms, "
            "fastest_lap, fastest_lap_bonus, points_awarded) "
            "VALUES (?, 2, 200, 2, 'CLASSIFIED', 1210000, NULL, 0, 0, 0, '1:31.000', 0, 18)",
            (sr_id,),
        )
        await db.commit()
    return sr_id


#: The time a penalty is stamped with where its staged penalty carries none of its own.
_NOW = datetime.datetime(2026, 3, 1, 20, 0, tzinfo=datetime.timezone.utc)


# ---------------------------------------------------------------------------
# T033-1: Full flow, no penalties → DB state check
# ---------------------------------------------------------------------------


async def test_full_flow_no_penalties(tmp_path):
    """With empty staged list apply_penalties_on is a no-op; positions unchanged."""
    db_path = str(tmp_path / "test.db")
    await run_migrations(db_path)
    _, division_id, round_id = await _bootstrap(db_path)
    sr_id = await _insert_feature_race(db_path, round_id, division_id)

    # Apply with empty staged list
    async with get_connection(db_path) as db:
        await apply_penalties_on(db, round_id, division_id, [], 999, now=_NOW)
        await db.commit()

    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT driver_user_id, finishing_position FROM race_session_results "
            "WHERE session_result_id = ? ORDER BY finishing_position",
            (sr_id,),
        )
        rows = await cursor.fetchall()

    assert rows[0]["driver_user_id"] == 1
    assert rows[0]["finishing_position"] == 1
    assert rows[1]["driver_user_id"] == 2
    assert rows[1]["finishing_position"] == 2


# ---------------------------------------------------------------------------
# T033-2: Positive time penalty → P1 drops
# ---------------------------------------------------------------------------


async def test_full_flow_with_positive_time_penalty(tmp_path):
    """Stage +30s on P1 driver; P1 drops behind P2 after apply_penalties_on."""
    db_path = str(tmp_path / "test.db")
    await run_migrations(db_path)
    _, division_id, round_id = await _bootstrap(db_path)
    sr_id = await _insert_feature_race(db_path, round_id, division_id)

    staged = [
        StagedPenalty(
            driver_user_id=1,
            session_type=SessionType.FEATURE_RACE,
            penalty_type="TIME",
            penalty_seconds=30,  # 20:00.000 + 30s = 20:30.000 > 20:10.000
        )
    ]
    async with get_connection(db_path) as db:
        await apply_penalties_on(db, round_id, division_id, staged, 999, now=_NOW)
        await db.commit()

    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT driver_user_id, finishing_position FROM race_session_results "
            "WHERE session_result_id = ? ORDER BY finishing_position",
            (sr_id,),
        )
        rows = await cursor.fetchall()

    assert rows[0]["driver_user_id"] == 2, "Driver 2 should be P1 after driver 1 gets +30s"
    assert rows[1]["driver_user_id"] == 1, "Driver 1 should drop to P2"


# ---------------------------------------------------------------------------
# T033-3: Negative time penalty → driver moves up
# ---------------------------------------------------------------------------


async def test_full_flow_with_negative_time_penalty(tmp_path):
    """Stage -20s on P2 driver; P2 overtakes P1."""
    db_path = str(tmp_path / "test.db")
    await run_migrations(db_path)
    _, division_id, round_id = await _bootstrap(db_path)
    sr_id = await _insert_feature_race(db_path, round_id, division_id)

    staged = [
        StagedPenalty(
            driver_user_id=2,
            session_type=SessionType.FEATURE_RACE,
            penalty_type="TIME",
            penalty_seconds=-20,  # 20:10.000 - 20s = 19:50.000 < 20:00.000
        )
    ]
    async with get_connection(db_path) as db:
        await apply_penalties_on(db, round_id, division_id, staged, 999, now=_NOW)
        await db.commit()

    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT driver_user_id, finishing_position FROM race_session_results "
            "WHERE session_result_id = ? ORDER BY finishing_position",
            (sr_id,),
        )
        rows = await cursor.fetchall()

    assert rows[0]["driver_user_id"] == 2, "Driver 2 should move to P1 after -20s"
    assert rows[1]["driver_user_id"] == 1, "Driver 1 should drop to P2"


# ---------------------------------------------------------------------------
# T033-4: DSQ → driver moves to last with 0 points; T033-5: the fastest-lap bonus is forfeited
# ---------------------------------------------------------------------------


async def test_full_flow_with_dsq(tmp_path):
    """DSQ on P1 driver, the fastest-lap holder; driver moved to last position with 0 points.
    AC7: no other driver gains the bonus, which is forfeited, not redistributed."""
    db_path = str(tmp_path / "test.db")
    await run_migrations(db_path)
    _, division_id, round_id = await _bootstrap(db_path)
    sr_id = await _insert_feature_race(db_path, round_id, division_id)

    staged = [
        StagedPenalty(
            driver_user_id=1,
            session_type=SessionType.FEATURE_RACE,
            penalty_type="DSQ",
            penalty_seconds=None,
        )
    ]
    async with get_connection(db_path) as db:
        await apply_penalties_on(db, round_id, division_id, staged, 999, now=_NOW)
        await db.commit()

    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT driver_user_id, finishing_position, outcome, points_awarded, fastest_lap_bonus "
            "FROM race_session_results "
            "WHERE session_result_id = ? ORDER BY finishing_position",
            (sr_id,),
        )
        rows = await cursor.fetchall()

    # P1 should now be the non-DSQ driver
    assert rows[0]["driver_user_id"] == 2
    # DSQ driver is last
    dsq_row = next(r for r in rows if r["driver_user_id"] == 1)
    assert dsq_row["outcome"] == "DSQ"
    assert dsq_row["finishing_position"] == 2
    for row in rows:
        if row["driver_user_id"] != 1:
            assert (row["fastest_lap_bonus"] or 0) == 0, (
                f"Driver {row['driver_user_id']} should not have fastest_lap_bonus after DSQ holder"
            )


# ---------------------------------------------------------------------------
# T033-6: is_channel_in_penalty_review flag lifecycle
# ---------------------------------------------------------------------------


async def test_penalty_review_flag_lifecycle(tmp_path):
    """in_penalty_review=1 makes is_channel_in_penalty_review return True;
    closing the channel (finalized) causes it to return False."""
    db_path = str(tmp_path / "test.db")
    await run_migrations(db_path)
    _, _, round_id = await _bootstrap(db_path)

    channel_id = 9001

    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO round_submission_channels "
            "(round_id, channel_id, created_at, closed, in_penalty_review) "
            "VALUES (?, ?, '2026-01-01T18:00:00', 0, 1)",
            (round_id, channel_id),
        )
        await db.commit()

    # While open and in penalty review → True
    assert await is_channel_in_penalty_review(db_path, channel_id) is True

    # Simulate close (finalize_round marks closed=1)
    async with get_connection(db_path) as db:
        await db.execute(
            "UPDATE round_submission_channels SET closed = 1 WHERE channel_id = ?",
            (channel_id,),
        )
        await db.commit()

    # After close → False
    assert await is_channel_in_penalty_review(db_path, channel_id) is False


async def test_a_channel_in_review_is_found_whichever_of_its_rows_comes_first(tmp_path):
    """A channel reused for a second round holds one row per round: the earlier row's round is
    final, the later one's is not, and the channel is still in review (the guard and the lock
    change read it alike, through `channel_in_penalty_review_on`)."""
    db_path = str(tmp_path / "test.db")
    await run_migrations(db_path)
    _, division_id, first_round = await _bootstrap(db_path)
    channel_id = 9002

    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "INSERT INTO rounds (division_id, round_number, format, scheduled_at) "
            "VALUES (?, 2, 'NORMAL', '2026-01-08T18:00:00+00:00')",
            (division_id,),
        )
        second_round = cursor.lastrowid
        await db.execute("UPDATE rounds SET status = 'FINAL' WHERE id = ?", (first_round,))
        for round_id in (first_round, second_round):
            await db.execute(
                "INSERT INTO round_submission_channels "
                "(round_id, channel_id, created_at, closed, in_penalty_review) "
                "VALUES (?, ?, '2026-01-01T18:00:00', 0, 1)",
                (round_id, channel_id),
            )
        await db.commit()

        assert await channel_in_penalty_review_on(db, channel_id) is True

        await db.execute("UPDATE rounds SET status = 'FINAL' WHERE id = ?", (second_round,))
        await db.commit()

        assert await channel_in_penalty_review_on(db, channel_id) is False


# ---------------------------------------------------------------------------
# T033-7: Test-mode advance blocked before finalize
# ---------------------------------------------------------------------------


async def test_test_mode_advance_blocked_until_results_are_final(tmp_path):
    """`/test-mode advance` is blocked until result_status reaches FINAL.

    This test used to set `rounds.finalized = 1` by hand and assert the old
    `is_round_finalized` picked it up. Nothing in production ever wrote that column, so the test
    passed while the guard it covered was answering False for every round in existence — and the
    same dead column made `/season complete` unreachable (issue #154). It now walks the whole
    chain, and only the last step counts as done: a round awaiting appeal verdicts has had its
    penalties settled but its results can still change.
    """
    db_path = str(tmp_path / "test.db")
    await run_migrations(db_path)
    _, _, round_id = await _bootstrap(db_path)

    from leaguebot.core.services.test_mode.test_mode_service import round_result_status

    assert await round_result_status(db_path, round_id) == "NOT_RUN"

    for status in (
        "AWAITING_RESULTS",
        "AWAITING_REPORT_VERDICTS",
        "AWAITING_APPEAL_VERDICTS",
        "FINAL",
    ):
        async with get_connection(db_path) as db:
            await db.execute(
                "UPDATE rounds SET status = ? WHERE id = ?", (status, round_id)
            )
            await db.commit()
        assert await round_result_status(db_path, round_id) == status

    assert await round_result_status(db_path, 999999) is None


# ---------------------------------------------------------------------------
# T033-8: Gap-string penalty — P2 has "+SS.mmm" total_time (real-world format)
# ---------------------------------------------------------------------------


async def _insert_race_with_gap_strings(db_path: str, round_id: int, division_id: int) -> int:
    """Insert a 3-driver race where P2 and P3 use gap strings for total_time."""
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "INSERT INTO session_results (round_id, division_id, session_type, status) "
            "VALUES (?, ?, 'FEATURE_RACE', 'ACTIVE')",
            (round_id, division_id),
        )
        sr_id = cursor.lastrowid
        # P1: driver 1 — 47:55.744 = 2875744ms
        await db.execute(
            "INSERT INTO race_session_results "
            "(session_result_id, driver_user_id, team_instance_id, finishing_position, "
            "outcome, base_time_ms, laps_behind, ingame_time_penalties_ms, "
            "postrace_time_penalties_ms, appeal_time_penalties_ms, "
            "fastest_lap, fastest_lap_bonus, points_awarded) "
            "VALUES (?, 1, 100, 1, 'CLASSIFIED', 2875744, NULL, 0, 0, 0, '1:30.000', 1, 25)",
            (sr_id,),
        )
        # P2: driver 2 — 47:55.744 + 2.955s = 2878699ms
        await db.execute(
            "INSERT INTO race_session_results "
            "(session_result_id, driver_user_id, team_instance_id, finishing_position, "
            "outcome, base_time_ms, laps_behind, ingame_time_penalties_ms, "
            "postrace_time_penalties_ms, appeal_time_penalties_ms, "
            "fastest_lap, fastest_lap_bonus, points_awarded) "
            "VALUES (?, 2, 200, 2, 'CLASSIFIED', 2878699, NULL, 0, 0, 0, '1:31.000', 0, 18)",
            (sr_id,),
        )
        # P3: driver 3 — 47:55.744 + 42.044s = 2917788ms
        await db.execute(
            "INSERT INTO race_session_results "
            "(session_result_id, driver_user_id, team_instance_id, finishing_position, "
            "outcome, base_time_ms, laps_behind, ingame_time_penalties_ms, "
            "postrace_time_penalties_ms, appeal_time_penalties_ms, "
            "fastest_lap, fastest_lap_bonus, points_awarded) "
            "VALUES (?, 3, 300, 3, 'CLASSIFIED', 2917788, NULL, 0, 0, 0, '1:32.000', 0, 15)",
            (sr_id,),
        )
        await db.commit()
    return sr_id


async def test_gap_string_penalty_p1_drops(tmp_path):
    """P1 gets +10s; P1 should drop behind P2 who has a smaller total time."""
    db_path = str(tmp_path / "test.db")
    await run_migrations(db_path)
    _, division_id, round_id = await _bootstrap(db_path)
    sr_id = await _insert_race_with_gap_strings(db_path, round_id, division_id)

    staged = [
        StagedPenalty(
            driver_user_id=1,
            session_type=SessionType.FEATURE_RACE,
            penalty_type="TIME",
            penalty_seconds=10,  # 2875744 + 10000 = 2885744ms > 2878699ms (P2's total) → P1 drops
        )
    ]
    async with get_connection(db_path) as db:
        await apply_penalties_on(db, round_id, division_id, staged, 999, now=_NOW)
        await db.commit()

    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT driver_user_id, finishing_position "
            "FROM race_session_results "
            "WHERE session_result_id = ? ORDER BY finishing_position",
            (sr_id,),
        )
        rows = await cursor.fetchall()

    assert rows[0]["driver_user_id"] == 2, "Driver 2 (was P2) should become new P1"
    assert rows[1]["driver_user_id"] == 1, "Driver 1 (penalized) should drop to P2"
    assert rows[2]["driver_user_id"] == 3, "Driver 3 should remain P3"


async def test_gap_string_penalty_p3_gets_penalty(tmp_path):
    """P3 gets +120s penalty; P3 should remain P3 since no-one is behind to overtake."""
    db_path = str(tmp_path / "test.db")
    await run_migrations(db_path)
    _, division_id, round_id = await _bootstrap(db_path)
    sr_id = await _insert_race_with_gap_strings(db_path, round_id, division_id)

    staged = [
        StagedPenalty(
            driver_user_id=3,
            session_type=SessionType.FEATURE_RACE,
            penalty_type="TIME",
            penalty_seconds=120,
        )
    ]
    async with get_connection(db_path) as db:
        await apply_penalties_on(db, round_id, division_id, staged, 999, now=_NOW)
        await db.commit()

    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT driver_user_id, finishing_position "
            "FROM race_session_results "
            "WHERE session_result_id = ? ORDER BY finishing_position",
            (sr_id,),
        )
        rows = await cursor.fetchall()

    # Positions unchanged: P1 still 1, P2 still 2, P3 still 3
    assert rows[0]["driver_user_id"] == 1
    assert rows[1]["driver_user_id"] == 2
    assert rows[2]["driver_user_id"] == 3


# ---------------------------------------------------------------------------
# T033-N: DSQ re-sorts race_session_results (new table)
# ---------------------------------------------------------------------------


async def _insert_race_and_new_tables(db_path: str, round_id: int, division_id: int) -> int:
    """Insert a six-driver FEATURE_RACE into both legacy and new tables. Returns sr_id.

    P1 and P2 are classified on the lead lap, P3 a lap down, P4 a DNF, P5 a DNS and P6 a pasted DSQ.
    """
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "INSERT INTO session_results (round_id, division_id, session_type, status) "
            "VALUES (?, ?, 'FEATURE_RACE', 'ACTIVE')",
            (round_id, division_id),
        )
        sr_id = cursor.lastrowid
        # New table: base_time_ms = total_ms (ingame=0)
        # 20:00.000 = 1_200_000 ms; 20:10.000 = 1_210_000 ms
        rows = [
            (1, 100, 1, "CLASSIFIED", 1200000, None, 25),
            (2, 200, 2, "CLASSIFIED", 1210000, None, 18),
            (3, 300, 3, "CLASSIFIED", 1260000, 1, 15),
            (4, 100, 4, "DNF", None, None, 0),
            (5, 200, 5, "DNS", None, None, 0),
            (6, 300, 6, "DSQ", None, None, 0),
        ]
        for driver, team, position, outcome, base_ms, behind, points in rows:
            await db.execute(
                "INSERT INTO race_session_results "
                "(session_result_id, driver_user_id, team_instance_id, finishing_position, "
                "outcome, base_time_ms, laps_behind, ingame_time_penalties_ms, "
                "postrace_time_penalties_ms, appeal_time_penalties_ms, "
                "fastest_lap, fastest_lap_bonus, points_awarded) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, 0, 0, 0, '1:30.000', 0, ?)",
                (sr_id, driver, team, position, outcome, base_ms, behind, points),
            )
        await db.commit()
    return sr_id


@pytest.mark.asyncio
async def test_dsq_reorders_race_session_results(tmp_path):
    """DSQ on P1 driver; the disqualified are ranked last, after the lapped, DNF and DNS drivers.

    P2 is promoted to P1 and stays CLASSIFIED; the lapped driver, the DNF and the DNS each move up a
    place; the driver disqualified at review is placed with the pasted DSQ, last of all.
    """
    db_path = str(tmp_path / "test.db")
    await run_migrations(db_path)
    _, division_id, round_id = await _bootstrap(db_path)
    sr_id = await _insert_race_and_new_tables(db_path, round_id, division_id)

    staged = [
        StagedPenalty(
            driver_user_id=1,
            session_type=SessionType.FEATURE_RACE,
            penalty_type="DSQ",
            penalty_seconds=None,
        )
    ]
    async with get_connection(db_path) as db:
        await apply_penalties_on(db, round_id, division_id, staged, 999, now=_NOW)
        await db.commit()

    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT driver_user_id, finishing_position, outcome "
            "FROM race_session_results "
            "WHERE session_result_id = ? ORDER BY finishing_position",
            (sr_id,),
        )
        rows = await cursor.fetchall()

    assert [(r["driver_user_id"], r["finishing_position"], r["outcome"]) for r in rows] == [
        (2, 1, "CLASSIFIED"),
        (3, 2, "CLASSIFIED"),
        (4, 3, "DNF"),
        (5, 4, "DNS"),
        (1, 5, "DSQ"),
        (6, 6, "DSQ"),
    ]


# ---------------------------------------------------------------------------
# T033-N+1: DSQ re-sorts qualifying_session_results (new table)
# ---------------------------------------------------------------------------


async def _insert_qualifying_and_new_tables(db_path: str, round_id: int, division_id: int) -> int:
    """Insert a five-driver FEATURE_QUALIFYING into both legacy and new tables. Returns sr_id.

    P1 and P2 are classified with a lap, P3 a DNF, P4 a DNS and P5 a pasted DSQ.
    """
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "INSERT INTO session_results (round_id, division_id, session_type, status) "
            "VALUES (?, ?, 'FEATURE_QUALIFYING', 'ACTIVE')",
            (round_id, division_id),
        )
        sr_id = cursor.lastrowid
        # New qualifying table: a driver without a lap carries the outcome literal as the best lap
        rows = [
            (1, 100, 1, "CLASSIFIED", "Soft", "1:20.000"),
            (2, 200, 2, "CLASSIFIED", "Medium", "1:22.000"),
            (3, 300, 3, "DNF", None, "DNF"),
            (4, 100, 4, "DNS", None, "DNS"),
            (5, 200, 5, "DSQ", None, "DSQ"),
        ]
        for driver, team, position, outcome, tyre, best_lap in rows:
            await db.execute(
                "INSERT INTO qualifying_session_results "
                "(session_result_id, driver_user_id, team_instance_id, finishing_position, "
                "outcome, tyre, best_lap, points_awarded) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, 0)",
                (sr_id, driver, team, position, outcome, tyre, best_lap),
            )
        await db.commit()
    return sr_id


@pytest.mark.asyncio
async def test_dsq_reorders_qualifying_session_results(tmp_path):
    """DSQ on the polesitter; the disqualified are ranked last, after the DNF and DNS entries.

    P2 is promoted to pole and stays CLASSIFIED; the DNF and the DNS each move up a place; the
    polesitter is placed with the pasted DSQ, last of all.
    """
    db_path = str(tmp_path / "test.db")
    await run_migrations(db_path)
    _, division_id, round_id = await _bootstrap(db_path)
    sr_id = await _insert_qualifying_and_new_tables(db_path, round_id, division_id)

    staged = [
        StagedPenalty(
            driver_user_id=1,
            session_type=SessionType.FEATURE_QUALIFYING,
            penalty_type="DSQ",
            penalty_seconds=None,
        )
    ]
    async with get_connection(db_path) as db:
        await apply_penalties_on(db, round_id, division_id, staged, 999, now=_NOW)
        await db.commit()

    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT driver_user_id, finishing_position, outcome "
            "FROM qualifying_session_results "
            "WHERE session_result_id = ? ORDER BY finishing_position",
            (sr_id,),
        )
        rows = await cursor.fetchall()

    assert [(r["driver_user_id"], r["finishing_position"], r["outcome"]) for r in rows] == [
        (2, 1, "CLASSIFIED"),
        (3, 2, "DNF"),
        (4, 3, "DNS"),
        (1, 4, "DSQ"),
        (5, 5, "DSQ"),
    ]


# ---------------------------------------------------------------------------
# The picture an approval's log entry takes of the penalised drivers (#704)
# ---------------------------------------------------------------------------


async def test_the_approval_log_names_each_session_and_gives_time_penalties_in_seconds(tmp_path):
    """Round 1 is a sprint round whose sessions are recorded out of running order: the Feature
    Race, then the Feature Qualifying, then the Sprint Race, then the Sprint Qualifying. Driver
    9 won both feature sessions, the race with the fastest lap's point, and carries a 5-second
    post-race penalty and a 5-second appeal correction taken off in the Feature Race; driver 16
    was second in both. In both sprint sessions driver 16 was first and driver 9 second, with no
    time penalty. With both drivers' penalties staged, driver 16's first, the picture lists each
    driver once, by driver, with the championship total once, and beneath it each session by
    its name, in running order (sprint qualifying, sprint race, feature qualifying, feature
    race): its position and its points, the bonus point included, and for a race its time
    penalties in seconds. The two ids are ones a set yields in descending order, and the
    staging names them descending too, so only a picture sorted by driver passes.
    """
    from leaguebot.results.services.review.review_prompts import _snapshot_staged_drivers_on

    db_path = str(tmp_path / "test.db")
    await run_migrations(db_path)
    _, division_id, round_id = await _bootstrap(db_path)
    feature_race_id = await _insert_feature_race(db_path, round_id, division_id)
    await _insert_qualifying_and_new_tables(db_path, round_id, division_id)
    async with get_connection(db_path) as db:
        for table in ("race_session_results", "qualifying_session_results"):
            await db.execute(
                f"UPDATE {table} SET driver_user_id = "
                "CASE driver_user_id WHEN 1 THEN 9 ELSE 16 END WHERE driver_user_id IN (1, 2)"
            )
        await db.execute("UPDATE rounds SET format = 'SPRINT' WHERE id = ?", (round_id,))
        cursor = await db.execute(
            "INSERT INTO session_results (round_id, division_id, session_type, status) "
            "VALUES (?, ?, 'SPRINT_RACE', 'ACTIVE')",
            (round_id, division_id),
        )
        sprint_race_id = cursor.lastrowid
        for driver, team, position, base_time_ms, points in [
            (16, 200, 1, 900000, 8),
            (9, 100, 2, 905000, 7),
        ]:
            await db.execute(
                "INSERT INTO race_session_results "
                "(session_result_id, driver_user_id, team_instance_id, finishing_position, "
                "outcome, base_time_ms, laps_behind, ingame_time_penalties_ms, "
                "postrace_time_penalties_ms, appeal_time_penalties_ms, "
                "fastest_lap, fastest_lap_bonus, points_awarded) "
                "VALUES (?, ?, ?, ?, 'CLASSIFIED', ?, NULL, 0, 0, 0, '1:30.500', 0, ?)",
                (sprint_race_id, driver, team, position, base_time_ms, points),
            )
        cursor = await db.execute(
            "INSERT INTO session_results (round_id, division_id, session_type, status) "
            "VALUES (?, ?, 'SPRINT_QUALIFYING', 'ACTIVE')",
            (round_id, division_id),
        )
        sprint_qualifying_id = cursor.lastrowid
        for driver, team, position, best_lap in [(16, 200, 1, "1:21.000"), (9, 100, 2, "1:21.500")]:
            await db.execute(
                "INSERT INTO qualifying_session_results "
                "(session_result_id, driver_user_id, team_instance_id, finishing_position, "
                "outcome, tyre, best_lap, points_awarded) "
                "VALUES (?, ?, ?, ?, 'CLASSIFIED', 'Soft', ?, 0)",
                (sprint_qualifying_id, driver, team, position, best_lap),
            )
        await db.execute(
            "UPDATE race_session_results SET postrace_time_penalties_ms = 5000, "
            "appeal_time_penalties_ms = -5000 "
            "WHERE driver_user_id = 9 AND session_result_id = ?",
            (feature_race_id,),
        )
        await db.commit()
    staged = [
        StagedPenalty(driver_user_id=driver, session_type=SessionType.FEATURE_RACE,
                      penalty_type="TIME", penalty_seconds=5)
        for driver in (16, 9)
    ]

    async with get_connection(db_path) as db:
        picture = await _snapshot_staged_drivers_on(db, round_id, division_id, staged)

    assert picture == [
        {
            "driver_user_id": 9,
            "total_points": 33,
            "sessions": [
                {"session_type": "SPRINT_QUALIFYING", "finishing_position": 2,
                 "session_points": 0},
                {"session_type": "SPRINT_RACE", "finishing_position": 2, "session_points": 7,
                 "post_race_time_penalty_seconds": 0, "appeal_time_penalty_seconds": 0},
                {"session_type": "FEATURE_QUALIFYING", "finishing_position": 1,
                 "session_points": 0},
                {"session_type": "FEATURE_RACE", "finishing_position": 1, "session_points": 26,
                 "post_race_time_penalty_seconds": 5, "appeal_time_penalty_seconds": -5},
            ],
        },
        {
            "driver_user_id": 16,
            "total_points": 26,
            "sessions": [
                {"session_type": "SPRINT_QUALIFYING", "finishing_position": 1,
                 "session_points": 0},
                {"session_type": "SPRINT_RACE", "finishing_position": 1, "session_points": 8,
                 "post_race_time_penalty_seconds": 0, "appeal_time_penalty_seconds": 0},
                {"session_type": "FEATURE_QUALIFYING", "finishing_position": 2,
                 "session_points": 0},
                {"session_type": "FEATURE_RACE", "finishing_position": 2, "session_points": 18,
                 "post_race_time_penalty_seconds": 0, "appeal_time_penalty_seconds": 0},
            ],
        },
    ]
