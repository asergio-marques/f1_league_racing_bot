"""Unit tests for standings_service (T031)."""
from __future__ import annotations

import pytest

from leaguebot.framework.db.database import get_connection, run_migrations
from leaguebot.results.models.points_config import PointsConfigEntry, PointsConfigFastestLap, SessionType
from leaguebot.results.models.session_result import DriverSessionResult, OutcomeModifier
from leaguebot.results.services.standings.standings_service import (
    cascade_recompute_from_round_on,
    compute_and_persist_round_on,
    compute_driver_standings,
    compute_points_for_session,
    compute_team_standings,
    opening_driver_standings,
    opening_team_standings,
)
from tests.support.teams import seed_team_instances


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_row(
    driver_user_id: int,
    position: int,
    outcome: OutcomeModifier = OutcomeModifier.CLASSIFIED,
    fastest_lap: str | None = None,
) -> DriverSessionResult:
    return DriverSessionResult(
        id=0,
        session_result_id=1,
        driver_user_id=driver_user_id,
        finishing_position=position,
        team_instance_id=999,
        tyre=None,
        best_lap=None,
        gap=None,
        total_time=None,
        fastest_lap=fastest_lap,
        time_penalties=None,
        outcome=outcome,
        points_awarded=0,
        fastest_lap_bonus=0,
        post_steward_total_time=None,
        post_race_time_penalties=None,
        is_superseded=False,
    )


def _make_race_entries(pts: list[int]) -> list[PointsConfigEntry]:
    return [
        PointsConfigEntry(
            id=i,
            config_id=1,
            session_type=SessionType.FEATURE_RACE,
            position=i,
            points=p,
        )
        for i, p in enumerate(pts, start=1)
    ]


# ---------------------------------------------------------------------------
# compute_points_for_session
# ---------------------------------------------------------------------------


def test_classified_gets_position_points():
    rows = [_make_row(1, position=1)]
    entries = _make_race_entries([25, 18, 15])
    result = compute_points_for_session(rows, entries, fl_config=None, session_type=SessionType.FEATURE_RACE)
    assert result[0].points_awarded == 25


def test_dnf_gets_zero_position_points():
    rows = [_make_row(1, position=3, outcome=OutcomeModifier.DNF)]
    entries = _make_race_entries([25, 18, 15])
    result = compute_points_for_session(rows, entries, fl_config=None, session_type=SessionType.FEATURE_RACE)
    assert result[0].points_awarded == 0


@pytest.mark.parametrize(
    ("outcome", "position"),
    [(OutcomeModifier.DNS, 2), (OutcomeModifier.DSQ, 1)],
    ids=["dns", "dsq"],
)
def test_a_driver_who_did_not_race_gets_nothing(outcome, position):
    rows = [_make_row(1, position=position, outcome=outcome)]
    entries = _make_race_entries([25, 18, 15])
    result = compute_points_for_session(rows, entries, fl_config=None, session_type=SessionType.FEATURE_RACE)
    assert result[0].points_awarded == 0
    assert result[0].fastest_lap_bonus == 0


def test_fl_bonus_awarded_to_holder():
    rows = [
        _make_row(1, position=1, fastest_lap="1:23.456"),
        _make_row(2, position=2, fastest_lap="1:24.000"),
    ]
    entries = _make_race_entries([25, 18])
    fl_cfg = PointsConfigFastestLap(
        id=1, config_id=1,
        session_type=SessionType.FEATURE_RACE,
        fl_points=1, fl_position_limit=10,
    )
    result = compute_points_for_session(rows, entries, fl_config=fl_cfg, session_type=SessionType.FEATURE_RACE)
    # Driver 1 has the fastest lap (1:23.456 < 1:24.000)
    assert result[0].fastest_lap_bonus == 1
    assert result[1].fastest_lap_bonus == 0


def test_fl_position_limit_cutoff():
    """Driver outside position limit does not receive FL bonus."""
    rows = [
        _make_row(1, position=1, fastest_lap="1:24.000"),
        _make_row(2, position=6, fastest_lap="1:23.456"),  # fastest but outside limit
    ]
    entries = _make_race_entries([25, 18, 15, 12, 10, 8])
    fl_cfg = PointsConfigFastestLap(
        id=1, config_id=1,
        session_type=SessionType.FEATURE_RACE,
        fl_points=1, fl_position_limit=5,  # top-5 only
    )
    result = compute_points_for_session(rows, entries, fl_config=fl_cfg, session_type=SessionType.FEATURE_RACE)
    # Driver 2 is fastest but is at position 6 — outside top-5 limit
    assert result[0].fastest_lap_bonus == 0
    assert result[1].fastest_lap_bonus == 0


def test_dnf_eligible_for_fl():
    """A DNF driver who set the fastest lap should receive the FL bonus."""
    rows = [
        _make_row(1, position=1, fastest_lap="1:24.000"),
        _make_row(2, position=2, outcome=OutcomeModifier.DNF, fastest_lap="1:23.456"),
    ]
    entries = _make_race_entries([25, 18])
    fl_cfg = PointsConfigFastestLap(
        id=1, config_id=1,
        session_type=SessionType.FEATURE_RACE,
        fl_points=1, fl_position_limit=None,
    )
    result = compute_points_for_session(rows, entries, fl_config=fl_cfg, session_type=SessionType.FEATURE_RACE)
    assert result[0].fastest_lap_bonus == 0
    assert result[1].fastest_lap_bonus == 1


# ---------------------------------------------------------------------------
# compute_driver_standings — countback tiebreak
# ---------------------------------------------------------------------------


@pytest.fixture
async def db_path(tmp_path):
    path = str(tmp_path / "standings_test.db")
    await run_migrations(path)
    return path


@pytest.mark.asyncio
async def test_compute_driver_standings_countback(db_path):
    """Two drivers tied on points; one has a Feature Race P1, the other has P2 only.
    Driver with P1 must rank higher."""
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
            "INSERT INTO divisions (season_id, name, mention_role_id, forecast_channel_id) VALUES (?, 'Main', 777, 888)",
            (season_id,),
        )
        div_id = cursor.lastrowid
        await seed_team_instances(db, div_id, 998, 999)
        cursor = await db.execute(
            "INSERT INTO rounds (division_id, round_number, format, scheduled_at) "
            "VALUES (?, 1, 'NORMAL', '2026-01-01T18:00:00+00:00')",
            (div_id,),
        )
        round_id = cursor.lastrowid
        cursor = await db.execute(
            "INSERT INTO session_results (round_id, division_id, session_type, status) VALUES (?, ?, 'FEATURE_RACE', 'ACTIVE')",
            (round_id, div_id),
        )
        sr_id = cursor.lastrowid
        # Driver A: P1 (25 pts), Driver B: P2 (18 pts)
        # Add a second round where B scores 7 pts and A scores 0 → both on 25 pts total
        await db.execute(
            "INSERT INTO race_session_results "
            "(session_result_id, driver_user_id, finishing_position, team_instance_id, outcome, points_awarded, fastest_lap_bonus, ingame_time_penalties_ms, postrace_time_penalties_ms, appeal_time_penalties_ms) "
            "VALUES (?, 111, 1, 999, 'CLASSIFIED', 25, 0, 0, 0, 0)",
            (sr_id,),
        )
        await db.execute(
            "INSERT INTO race_session_results "
            "(session_result_id, driver_user_id, finishing_position, team_instance_id, outcome, points_awarded, fastest_lap_bonus, ingame_time_penalties_ms, postrace_time_penalties_ms, appeal_time_penalties_ms) "
            "VALUES (?, 222, 2, 998, 'CLASSIFIED', 18, 0, 0, 0, 0)",
            (sr_id,),
        )
        # Round 2 — driver B gets 7, driver A gets 0 → both on 25
        cursor = await db.execute(
            "INSERT INTO rounds (division_id, round_number, format, scheduled_at) "
            "VALUES (?, 2, 'NORMAL', '2026-02-01T18:00:00+00:00')",
            (div_id,),
        )
        round2_id = cursor.lastrowid
        cursor = await db.execute(
            "INSERT INTO session_results (round_id, division_id, session_type, status) VALUES (?, ?, 'FEATURE_RACE', 'ACTIVE')",
            (round2_id, div_id),
        )
        sr2_id = cursor.lastrowid
        await db.execute(
            "INSERT INTO race_session_results "
            "(session_result_id, driver_user_id, finishing_position, team_instance_id, outcome, points_awarded, fastest_lap_bonus, ingame_time_penalties_ms, postrace_time_penalties_ms, appeal_time_penalties_ms) "
            "VALUES (?, 111, 10, 999, 'CLASSIFIED', 0, 0, 0, 0, 0)",
            (sr2_id,),
        )
        await db.execute(
            "INSERT INTO race_session_results "
            "(session_result_id, driver_user_id, finishing_position, team_instance_id, outcome, points_awarded, fastest_lap_bonus, ingame_time_penalties_ms, postrace_time_penalties_ms, appeal_time_penalties_ms) "
            "VALUES (?, 222, 3, 998, 'CLASSIFIED', 7, 0, 0, 0, 0)",
            (sr2_id,),
        )
        await db.commit()

    snapshots = await compute_driver_standings(db_path, division_id=div_id, up_to_round_id=round2_id)
    # Both have 25 points total; driver A has a P1, driver B has best P2/P3
    uid_to_pos = {s.driver_user_id: s.standing_position for s in snapshots}
    assert uid_to_pos[111] < uid_to_pos[222], (
        "Driver A (P1 winner) should rank above Driver B despite equal total points"
    )


# ---------------------------------------------------------------------------
# Tiebreak tests — global_max_pos fix (C1 regression suite, T004–T008)
# ---------------------------------------------------------------------------

# Shared async helpers for DB setup.

async def _bootstrap(db, server_id: int = 1) -> tuple[int, int]:
    """Insert server_config + season + division. Return (div_id, season_id)."""
    await db.execute(
        "INSERT INTO server_configs "
        "(server_id, interaction_role_id, interaction_channel_id, log_channel_id) "
        "VALUES (?, 10, 20, 30)",
        (server_id,),
    )
    cur = await db.execute(
        "INSERT INTO seasons (start_date, status, season_number) "
        "VALUES ('2026-01-01', 'ACTIVE', 1)"
    )
    season_id = cur.lastrowid
    cur = await db.execute(
        "INSERT INTO divisions (season_id, name, mention_role_id, forecast_channel_id) "
        "VALUES (?, 'Alpha', 777, 888)",
        (season_id,),
    )
    return cur.lastrowid, season_id


async def _round(db, div_id: int, n: int) -> int:
    cur = await db.execute(
        "INSERT INTO rounds (division_id, round_number, format, scheduled_at) "
        "VALUES (?, ?, 'NORMAL', '2026-01-01T18:00:00+00:00')",
        (div_id, n),
    )
    return cur.lastrowid


async def _session(db, round_id: int, div_id: int, session_type: str = "FEATURE_RACE") -> int:
    cur = await db.execute(
        "INSERT INTO session_results (round_id, division_id, session_type, status) "
        "VALUES (?, ?, ?, 'ACTIVE')",
        (round_id, div_id, session_type),
    )
    return cur.lastrowid


async def _team_for(db, sr_id: int, team: int) -> None:
    """Seed *team* in the division of session *sr_id*, for a result to stand under."""
    cur = await db.execute("SELECT division_id FROM session_results WHERE id = ?", (sr_id,))
    await seed_team_instances(db, (await cur.fetchone())[0], team)


async def _result(db, sr_id: int, uid: int, pos: int, pts: int, team: int = 999) -> None:
    await _team_for(db, sr_id, team)
    await db.execute(
        "INSERT INTO race_session_results "
        "(session_result_id, driver_user_id, finishing_position, team_instance_id, "
        "outcome, points_awarded, fastest_lap_bonus, ingame_time_penalties_ms, "
        "postrace_time_penalties_ms, appeal_time_penalties_ms) "
        "VALUES (?, ?, ?, ?, 'CLASSIFIED', ?, 0, 0, 0, 0)",
        (sr_id, uid, pos, team, pts),
    )


@pytest.mark.asyncio
async def test_tiebreak_p2_count(db_path):
    """T004: A has 2 Feature Race P2 finishes, B has 1 (equal total pts). A ranks above B."""
    async with get_connection(db_path) as db:
        div_id, _ = await _bootstrap(db)
        r1 = await _round(db, div_id, 1)
        sr1 = await _session(db, r1, div_id)
        await _result(db, sr1, 111, pos=2, pts=14)
        await _result(db, sr1, 222, pos=2, pts=14)
        r2 = await _round(db, div_id, 2)
        sr2 = await _session(db, r2, div_id)
        await _result(db, sr2, 111, pos=2, pts=11)  # A: second P2
        await _result(db, sr2, 222, pos=3, pts=11)  # B: only P3 in round 2
        await db.commit()
    snaps = await compute_driver_standings(db_path, div_id, r2)
    uid_to_pos = {s.driver_user_id: s.standing_position for s in snaps}
    assert uid_to_pos[111] < uid_to_pos[222], (
        "Driver A (2× P2) should rank above Driver B (1× P2) on equal total points"
    )


@pytest.mark.asyncio
async def test_tiebreak_p3_vs_no_p3(db_path):
    """T005: A has 1 Feature Race P3 finish; B has equal pts from Sprint Race only
    (no Feature Race finishes → empty finish_counts). A ranks above B.

    This test exposes the pre-fix C1 defect where B's empty count vector
    compared as less-than A's non-empty vector, incorrectly placing B first.
    """
    async with get_connection(db_path) as db:
        div_id, _ = await _bootstrap(db)
        r1 = await _round(db, div_id, 1)
        sr_fr = await _session(db, r1, div_id, "FEATURE_RACE")
        await _result(db, sr_fr, 111, pos=3, pts=15)  # A: Feature Race P3
        # B has no Feature Race results in round 1
        r2 = await _round(db, div_id, 2)
        sr_sp = await _session(db, r2, div_id, "SPRINT_RACE")
        await _result(db, sr_sp, 222, pos=3, pts=15)  # B: Sprint Race P3 (not in finish_counts)
        await db.commit()
    snaps = await compute_driver_standings(db_path, div_id, r2)
    uid_to_pos = {s.driver_user_id: s.standing_position for s in snaps}
    assert uid_to_pos[111] < uid_to_pos[222], (
        "Driver A (Feature Race P3) should rank above Driver B (no Feature Race finishes)"
    )


@pytest.mark.asyncio
async def test_tiebreak_first_achieved_round(db_path):
    """T006: Both drivers have identical finish counts; A first achieved P2 in Round 1,
    B first achieved P2 in Round 2. A ranks above B."""
    async with get_connection(db_path) as db:
        div_id, _ = await _bootstrap(db)
        r1 = await _round(db, div_id, 1)
        sr1 = await _session(db, r1, div_id)
        await _result(db, sr1, 111, pos=2, pts=18)  # A: P2 in round 1
        await _result(db, sr1, 222, pos=3, pts=15)  # B: P3 in round 1
        r2 = await _round(db, div_id, 2)
        sr2 = await _session(db, r2, div_id)
        await _result(db, sr2, 111, pos=3, pts=15)  # A: P3 in round 2
        await _result(db, sr2, 222, pos=2, pts=18)  # B: P2 in round 2
        await db.commit()
    # Both: 33 pts, 1× P2, 1× P3. A's first P2 is in round 1; B's is in round 2.
    snaps = await compute_driver_standings(db_path, div_id, r2)
    uid_to_pos = {s.driver_user_id: s.standing_position for s in snaps}
    assert uid_to_pos[111] < uid_to_pos[222], (
        "Driver A (P2 first in Round 1) should rank above Driver B (P2 first in Round 2)"
    )


@pytest.mark.asyncio
async def test_tiebreak_teams_same_hierarchy(db_path):
    """T007: Two teams equal on total points; Team A's driver has a Feature Race P1,
    Team B's driver has only P2. Team A ranks above Team B."""
    async with get_connection(db_path) as db:
        div_id, _ = await _bootstrap(db)
        r1 = await _round(db, div_id, 1)
        sr1 = await _session(db, r1, div_id)
        # Same points, different positions — the team differentiates them
        await _result(db, sr1, 111, pos=1, pts=25, team=101)  # Team A driver: P1
        await _result(db, sr1, 222, pos=2, pts=25, team=102)  # Team B driver: P2 (same pts)
        await db.commit()
    snaps = await compute_team_standings(db_path, div_id, r1)
    tid_to_pos = {s.team_instance_id: s.standing_position for s in snaps}
    assert tid_to_pos[101] < tid_to_pos[102], (
        "Team A (Feature Race P1) should rank above Team B (only P2) on equal total points"
    )


@pytest.mark.asyncio
async def test_tiebreak_cross_position_set(db_path):
    """T008: A has 1 P2 finish only (old max_pos=2); B has 1 P3 finish only
    (old max_pos=3). Equal total points. A ranks above B.

    Regression guard: verifies globally-padded vectors produce correct ordering
    when drivers' achieved position sets are disjoint.
    """
    async with get_connection(db_path) as db:
        div_id, _ = await _bootstrap(db)
        r1 = await _round(db, div_id, 1)
        sr1 = await _session(db, r1, div_id)
        await _result(db, sr1, 111, pos=2, pts=20)  # A: P2 only
        await _result(db, sr1, 222, pos=3, pts=20)  # B: P3 only; equal pts
        await db.commit()
    snaps = await compute_driver_standings(db_path, div_id, r1)
    uid_to_pos = {s.driver_user_id: s.standing_position for s in snaps}
    assert uid_to_pos[111] < uid_to_pos[222], (
        "Driver A (P2 finish) should rank above Driver B (P3 finish) on equal points"
    )


# ---------------------------------------------------------------------------
# Zero-point inclusion tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_compute_driver_standings_includes_zero_pt_non_reserve(db_path):
    """Non-reserve drivers with no results appear in standings with 0 points."""
    async with get_connection(db_path) as db:
        div_id, _ = await _bootstrap(db, server_id=10)
        # Round with one result for driver 111
        r1 = await _round(db, div_id, 1)
        sr1 = await _session(db, r1, div_id)
        await _result(db, sr1, 111, pos=1, pts=25)
        # Driver 222 has a seat in a non-reserve team instance but no results
        cur = await db.execute(
            "INSERT INTO driver_profiles (discord_user_id, current_state) VALUES (222, 'ACTIVE')"
        )
        dp_id = cur.lastrowid
        cur = await db.execute(
            "INSERT INTO team_instances (division_id, name, full_name, max_seats, is_reserve) VALUES (?, 'Alpha', 'Alpha', 2, 0)",
            (div_id,),
        )
        ti_id = cur.lastrowid
        await db.execute(
            "INSERT INTO team_seats (team_instance_id, seat_number, driver_profile_id) VALUES (?, 1, ?)",
            (ti_id, dp_id),
        )
        await db.commit()
    snaps = await compute_driver_standings(db_path, div_id, r1)
    uids = {s.driver_user_id for s in snaps}
    assert 222 in uids, "Non-reserve driver with no results must appear in standings"
    zero_snap = next(s for s in snaps if s.driver_user_id == 222)
    assert zero_snap.total_points == 0


@pytest.mark.asyncio
async def test_compute_driver_standings_excludes_zero_pt_reserve(db_path):
    """Reserve drivers with no results do NOT appear in standings."""
    async with get_connection(db_path) as db:
        div_id, _ = await _bootstrap(db, server_id=11)
        r1 = await _round(db, div_id, 1)
        sr1 = await _session(db, r1, div_id)
        await _result(db, sr1, 111, pos=1, pts=25)
        # Driver 333 is in a reserve team instance with no results
        cur = await db.execute(
            "INSERT INTO driver_profiles (discord_user_id, current_state) VALUES (333, 'ACTIVE')"
        )
        dp_id = cur.lastrowid
        cur = await db.execute(
            "INSERT INTO team_instances (division_id, name, full_name, max_seats, is_reserve) VALUES (?, 'Reserve', 'Reserve', 2, 1)",
            (div_id,),
        )
        ti_id = cur.lastrowid
        await db.execute(
            "INSERT INTO team_seats (team_instance_id, seat_number, driver_profile_id) VALUES (?, 1, ?)",
            (ti_id, dp_id),
        )
        await db.commit()
    snaps = await compute_driver_standings(db_path, div_id, r1)
    uids = {s.driver_user_id for s in snaps}
    assert 333 not in uids, "Reserve driver with no results must NOT appear in standings"


@pytest.mark.asyncio
async def test_compute_team_standings_includes_zero_pt_team(db_path):
    """Non-reserve teams with no results appear in team standings with 0 points."""
    async with get_connection(db_path) as db:
        div_id, _ = await _bootstrap(db, server_id=12)
        r1 = await _round(db, div_id, 1)
        sr1 = await _session(db, r1, div_id)
        # Both teams of the division; 555 scores points, 666 has no results
        for team_id, name in ((555, "TeamA"), (666, "TeamB")):
            await db.execute(
                "INSERT INTO team_instances (id, division_id, name, full_name, max_seats, is_reserve) "
                "VALUES (?, ?, ?, ?, 2, 0)",
                (team_id, div_id, name, name),
            )
        await _result(db, sr1, 111, pos=1, pts=25, team=555)
        await db.commit()
    snaps = await compute_team_standings(db_path, div_id, r1)
    team_ids = {s.team_instance_id for s in snaps}
    assert 666 in team_ids, "Zero-point team must appear in team standings"
    zero_snap = next(s for s in snaps if s.team_instance_id == 666)
    assert zero_snap.total_points == 0


@pytest.mark.asyncio
async def test_compute_team_standings_includes_qualifying_points(db_path):
    """Qualifying session points must be counted in team standings."""
    async with get_connection(db_path) as db:
        div_id, _ = await _bootstrap(db, server_id=13)
        r1 = await _round(db, div_id, 1)
        # Qualifying session
        sr_q = await _session(db, r1, div_id, "FEATURE_QUALIFYING")
        await _result_qual(db, sr_q, 111, pos=1, pts=3, team=555)   # Team A: 3 qualifying pts
        await _result_qual(db, sr_q, 222, pos=2, pts=2, team=666)   # Team B: 2 qualifying pts
        # Race session
        sr_r = await _session(db, r1, div_id, "FEATURE_RACE")
        await _result(db, sr_r, 111, pos=1, pts=25, team=555)  # Team A: 25 race pts
        await _result(db, sr_r, 222, pos=2, pts=18, team=666)  # Team B: 18 race pts
        await db.commit()

    snaps = await compute_team_standings(db_path, div_id, r1)
    tid_to_pts = {s.team_instance_id: s.total_points for s in snaps}
    assert tid_to_pts[555] == 28, f"Team A expected 28 pts (25+3), got {tid_to_pts[555]}"
    assert tid_to_pts[666] == 20, f"Team B expected 20 pts (18+2), got {tid_to_pts[666]}"


@pytest.mark.asyncio
async def test_the_rounds_up_to_one_are_counted_by_number_not_by_the_order_they_were_added(
    db_path,
):
    """Round 2 added first and Round 1 after it, so Round 1 carries the later id. The
    standings after Round 2 count both rounds' points, drivers' and teams' alike."""
    async with get_connection(db_path) as db:
        div_id, _ = await _bootstrap(db, server_id=14)
        round_two = await _round(db, div_id, 2)
        round_one = await _round(db, div_id, 1)
        assert round_one > round_two
        await _result(db, await _session(db, round_one, div_id), 111, pos=1, pts=25, team=555)
        await _result(db, await _session(db, round_two, div_id), 111, pos=1, pts=18, team=555)
        await db.commit()

    drivers = await compute_driver_standings(db_path, div_id, round_two)
    teams = await compute_team_standings(db_path, div_id, round_two)
    assert {s.driver_user_id: s.total_points for s in drivers}[111] == 43
    assert {s.team_instance_id: s.total_points for s in teams}[555] == 43
    after_round_one = await compute_driver_standings(db_path, div_id, round_one)
    assert {s.driver_user_id: s.total_points for s in after_round_one}[111] == 25, (
        "Round 2 is after Round 1 whatever its id"
    )


# ---------------------------------------------------------------------------
# Reserve DNF / participation tiebreaker tests
# ---------------------------------------------------------------------------


async def _result_qual(db, sr_id: int, uid: int, pos: int, pts: int, team: int = 999) -> None:
    """Insert a qualifying result."""
    await _team_for(db, sr_id, team)
    await db.execute(
        "INSERT INTO qualifying_session_results "
        "(session_result_id, driver_user_id, finishing_position, team_instance_id, "
        "outcome, points_awarded) "
        "VALUES (?, ?, ?, ?, 'CLASSIFIED', ?)",
        (sr_id, uid, pos, team, pts),
    )


async def _result_dnf(db, sr_id: int, uid: int, pos: int, team: int = 999) -> None:
    """Insert a DNF result (0 points)."""
    await _team_for(db, sr_id, team)
    await db.execute(
        "INSERT INTO race_session_results "
        "(session_result_id, driver_user_id, finishing_position, team_instance_id, "
        "outcome, points_awarded, fastest_lap_bonus, ingame_time_penalties_ms, "
        "postrace_time_penalties_ms, appeal_time_penalties_ms) "
        "VALUES (?, ?, ?, ?, 'DNF', 0, 0, 0, 0, 0)",
        (sr_id, uid, pos, team),
    )


@pytest.mark.asyncio
async def test_reserve_dnf_appears_in_standings_with_race_participant_flag(db_path):
    """A reserve driver who DNF'd in a race appears in compute_driver_standings
    with race_participant=True, even though they have 0 points."""
    async with get_connection(db_path) as db:
        div_id, _ = await _bootstrap(db, server_id=20)
        r1 = await _round(db, div_id, 1)
        sr1 = await _session(db, r1, div_id)
        await _result(db, sr1, 111, pos=1, pts=25)       # regular driver
        await _result_dnf(db, sr1, 999, pos=6)            # reserve driver DNF
        await db.commit()

    snaps = await compute_driver_standings(db_path, div_id, r1)
    uid_map = {s.driver_user_id: s for s in snaps}
    assert 999 in uid_map, "Reserve DNF driver must appear in standings"
    assert uid_map[999].total_points == 0
    assert uid_map[999].race_participant is True


@pytest.mark.asyncio
async def test_dnf_driver_ranks_above_non_participant(db_path):
    """At equal 0 points: a driver with a DNF result ranks above a driver with no results."""
    async with get_connection(db_path) as db:
        div_id, _ = await _bootstrap(db, server_id=21)
        r1 = await _round(db, div_id, 1)
        sr1 = await _session(db, r1, div_id)
        await _result_dnf(db, sr1, 111, pos=6)             # DNF — 0 pts, but participated

        # Driver 222 has a non-reserve seat (so they appear even with 0 pts) but no results
        cur = await db.execute(
            "INSERT INTO driver_profiles (discord_user_id, current_state) VALUES (222, 'ACTIVE')"
        )
        dp_id = cur.lastrowid
        cur = await db.execute(
            "INSERT INTO team_instances (division_id, name, full_name, max_seats, is_reserve) VALUES (?, 'Alpha', 'Alpha', 2, 0)",
            (div_id,),
        )
        ti_id = cur.lastrowid
        await db.execute(
            "INSERT INTO team_seats (team_instance_id, seat_number, driver_profile_id) VALUES (?, 1, ?)",
            (ti_id, dp_id),
        )
        await db.commit()

    snaps = await compute_driver_standings(db_path, div_id, r1)
    uid_to_pos = {s.driver_user_id: s.standing_position for s in snaps}
    assert uid_to_pos[111] < uid_to_pos[222], (
        "DNF driver (race_participant) should rank above never-raced driver at equal 0 pts"
    )


@pytest.mark.asyncio
async def test_classified_driver_ranks_above_dnf_at_same_position(db_path):
    """At equal 0 points: a CLASSIFIED finish (even at 0-pt position) ranks above a DNF
    at the same finishing position."""
    async with get_connection(db_path) as db:
        div_id, _ = await _bootstrap(db, server_id=22)
        r1 = await _round(db, div_id, 1)
        sr1 = await _session(db, r1, div_id)
        # Both at P6 — driver A classified, driver B DNF.  Points config gives 0 for P6.
        await _result(db, sr1, 111, pos=6, pts=0)          # classified P6, 0 pts
        await _result_dnf(db, sr1, 222, pos=6)              # DNF P6, 0 pts
        await db.commit()

    snaps = await compute_driver_standings(db_path, div_id, r1)
    uid_to_pos = {s.driver_user_id: s.standing_position for s in snaps}
    assert uid_to_pos[111] < uid_to_pos[222], (
        "CLASSIFIED P6 (in finish_counts) should rank above DNF P6 (not in finish_counts)"
    )


# ---------------------------------------------------------------------------
# Movement — the three derived columns (T015)
#
# Constitution XIV.7 as amended at v4.5.0 admits these as a derived presentation, on the
# condition that the derivation lives here rather than in the image module. These tests
# pin the arithmetic and, above all, the two cases where the record is absent entirely.
# ---------------------------------------------------------------------------

from leaguebot.results.services.standings.standings_service import (  # noqa: E402
    MOVEMENT_GAINED,
    MOVEMENT_LOST,
    MOVEMENT_UNCHANGED,
    derive_gaps,
    derive_movement,
    previous_standing_positions,
    reference_round_id,
)


async def _division_with_rounds(db, count: int, *, cancelled: tuple[int, ...] = ()):
    """A server, season and division holding *count* rounds. Returns (division_id, [ids])."""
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
        "VALUES (?, 'Div 1', 777, 888)",
        (season_id,),
    )
    division_id = cursor.lastrowid

    round_ids: list[int] = []
    for number in range(1, count + 1):
        status = "CANCELLED" if number in cancelled else "NOT_RUN"
        cursor = await db.execute(
            "INSERT INTO rounds "
            "(division_id, round_number, format, scheduled_at, status) "
            "VALUES (?, ?, 'NORMAL', ?, ?)",
            (division_id, number, f"2026-0{number}-01T18:00:00+00:00", status),
        )
        round_ids.append(cursor.lastrowid)
    return division_id, round_ids


async def _snapshot(db, division_id, round_id, positions: dict[int, int]):
    """Persist driver snapshots: driver_user_id -> standing_position."""
    for driver_user_id, position in positions.items():
        await db.execute(
            "INSERT INTO driver_standings_snapshots "
            "(round_id, division_id, driver_user_id, standing_position, total_points) "
            "VALUES (?, ?, ?, ?, 0)",
            (round_id, division_id, driver_user_id, position),
        )


# ── the pure arithmetic ───────────────────────────────────────────────────


def test_the_leader_carries_a_gap_of_nought():
    gaps = derive_gaps([(1, 1, 50), (2, 2, 30)])
    assert gaps[1] == 0
    assert gaps[2] == 20


def test_the_gap_is_measured_against_the_highest_points():
    gaps = derive_gaps([(1, 1, 50), (2, 2, 50)])
    assert gaps == {1: 0, 2: 0}


def test_the_gap_survives_a_division_with_no_reference_round():
    """It is arithmetic over the classification drawn alone (contracts/derived-columns.md).

    Nesting it inside the movement record once blanked the gap column for every entry the
    reference round did not hold — which the rasterised PNG showed and no unit test did.
    """
    current = [(1, 1, 50), (2, 2, 32)]
    assert derive_movement(current, None) == {1: None, 2: None}
    assert derive_gaps(current) == {1: 0, 2: 18}


def test_the_gap_survives_an_entry_the_reference_round_does_not_hold():
    current = [(1, 1, 50), (2, 2, 32)]
    moves = derive_movement(current, {1: 1})
    gaps = derive_gaps(current)
    assert moves[2] is None
    assert gaps[2] == 18


def test_the_three_directions():
    previous = {1: 3, 2: 2, 3: 1}
    moves = derive_movement([(1, 1, 30), (2, 2, 20), (3, 3, 10)], previous)
    assert moves[1].direction == MOVEMENT_GAINED
    assert moves[1].change == 2
    assert moves[2].direction == MOVEMENT_UNCHANGED
    assert moves[2].change == 0
    assert moves[3].direction == MOVEMENT_LOST
    assert moves[3].change == 2


def test_the_change_is_unsigned_and_the_direction_carries_the_sense():
    moves = derive_movement([(1, 5, 10)], {1: 2})
    assert moves[1].change == 3
    assert moves[1].direction == MOVEMENT_LOST
    assert moves[1].previous_position == 2


def test_no_reference_round_yields_no_record_for_any_entry():
    """The first round of a division: absent entirely, never partly filled."""
    moves = derive_movement([(1, 1, 30), (2, 2, 20)], None)
    assert moves == {1: None, 2: None}


def test_an_entry_the_reference_round_does_not_hold_yields_no_record():
    """A driver who joined mid-season, or a reserve drawn in for the first time."""
    moves = derive_movement([(1, 1, 30), (2, 2, 20)], {1: 1})
    assert moves[1] is not None
    assert moves[2] is None


def test_an_empty_classification_derives_nothing():
    assert derive_movement([], {1: 1}) == {}


# ── the reference round ───────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_the_reference_round_is_the_one_before(db_path):
    async with get_connection(db_path) as db:
        division_id, rounds = await _division_with_rounds(db, 3)
        await _snapshot(db, division_id, rounds[0], {1: 1})
        await _snapshot(db, division_id, rounds[1], {1: 1})
        await db.commit()
    assert await reference_round_id(db_path, division_id, rounds[2]) == rounds[1]


@pytest.mark.asyncio
async def test_the_first_round_of_a_division_has_no_reference(db_path):
    async with get_connection(db_path) as db:
        division_id, rounds = await _division_with_rounds(db, 2)
        await db.commit()
    assert await reference_round_id(db_path, division_id, rounds[0]) is None


@pytest.mark.asyncio
async def test_a_cancelled_round_is_stepped_over(db_path):
    """One cancelled round must not empty the column for every entry (R4)."""
    async with get_connection(db_path) as db:
        division_id, rounds = await _division_with_rounds(db, 3, cancelled=(2,))
        await _snapshot(db, division_id, rounds[0], {1: 4})
        await db.commit()
    assert await reference_round_id(db_path, division_id, rounds[2]) == rounds[0]


@pytest.mark.asyncio
async def test_a_round_yet_to_be_run_is_stepped_over(db_path):
    """It holds no standings, so it is skipped for the same reason a cancelled one is."""
    async with get_connection(db_path) as db:
        division_id, rounds = await _division_with_rounds(db, 4)
        await _snapshot(db, division_id, rounds[0], {1: 2})
        # rounds[1] and rounds[2] were never run — no snapshot rows at all
        await db.commit()
    assert await reference_round_id(db_path, division_id, rounds[3]) == rounds[0]


@pytest.mark.asyncio
async def test_previous_positions_are_read_from_the_reference_round(db_path):
    async with get_connection(db_path) as db:
        division_id, rounds = await _division_with_rounds(db, 3, cancelled=(2,))
        await _snapshot(db, division_id, rounds[0], {7: 1, 8: 2})
        await db.commit()
    previous = await previous_standing_positions(db_path, division_id, rounds[2])
    assert previous == {7: 1, 8: 2}


@pytest.mark.asyncio
async def test_no_reference_round_returns_none_not_an_empty_mapping(db_path):
    """None and {} mean different things: no reference at all, versus nobody in it."""
    async with get_connection(db_path) as db:
        division_id, rounds = await _division_with_rounds(db, 2)
        await db.commit()
    assert await previous_standing_positions(db_path, division_id, rounds[0]) is None


async def test_team_positions_in_round_on_reads_each_team_s_position_after_the_round(db_path):
    """A division of two rounds and three teams, Alpha, Bravo and Charlie. After round 1 Bravo
    stands 1st and Alpha 2nd; Charlie stands twice, 4th and 3rd (under a second division's rows).
    Read on one connection, round 1 gives each team its position, Charlie's the better of its two;
    round 2, which holds no team standings, reads empty."""
    from leaguebot.results.services.standings.standings_service import team_positions_in_round_on

    async with get_connection(db_path) as db:
        division_id, rounds = await _division_with_rounds(db, 2)
        other = (await db.execute(
            "INSERT INTO divisions (season_id, name, mention_role_id, forecast_channel_id) "
            "SELECT season_id, 'Div 2', 777, 888 FROM divisions WHERE id = ?",
            (division_id,),
        )).lastrowid
        teams = {}
        for name in ("Alpha", "Bravo", "Charlie"):
            teams[name] = (await db.execute(
                "INSERT INTO team_instances (division_id, name, full_name) VALUES (?, ?, ?)",
                (division_id, name, name),
            )).lastrowid
        for division, team, position in (
            (division_id, "Bravo", 1), (division_id, "Alpha", 2),
            (division_id, "Charlie", 4), (other, "Charlie", 3),
        ):
            await db.execute(
                "INSERT INTO team_standings_snapshots "
                "(round_id, division_id, team_instance_id, standing_position) VALUES (?, ?, ?, ?)",
                (rounds[0], division, teams[team], position),
            )
        await db.commit()

        assert await team_positions_in_round_on(db, rounds[0]) == {
            teams["Bravo"]: 1, teams["Alpha"]: 2, teams["Charlie"]: 3,
        }
        assert await team_positions_in_round_on(db, rounds[1]) == {}


# ---------------------------------------------------------------------------
# The opening classification — the grid before a round has been run
# ---------------------------------------------------------------------------
#
# The order is the whole subject here. Nobody has scored, so the countback above decides
# nothing and an explicit rule is owed: team name, then driver, both case-insensitively.


async def _seat(db, div_id: int, team: str, drivers: list[tuple[int, str]],
                *, is_reserve: int = 0, role_id: int | None = None,
                team_id: int | None = None) -> int:
    """Create a team instance holding *drivers* as (discord_user_id, display name).

    *team_id* fixes the team's id, for a test that names the team in a result or asserts on it.
    """
    cur = await db.execute(
        "INSERT INTO team_instances (id, division_id, name, full_name, max_seats, is_reserve) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (team_id, div_id, team, team, max(len(drivers), 1), is_reserve),
    )
    ti_id = cur.lastrowid
    if role_id is not None:
        await db.execute(
            "INSERT INTO team_role_configs (team_name, role_id, updated_at) VALUES (?, ?, '2031-03-04T05:06:07+00:00')",
            (team, role_id),
        )
    for seat_number, (user_id, _name) in enumerate(drivers, start=1):
        # One driver per account across the league, so a driver seated in a second
        # division is the same profile, not a second one.
        await db.execute(
            "INSERT OR IGNORE INTO driver_profiles (discord_user_id, current_state) "
            "VALUES (?, 'ACTIVE')",
            (user_id,),
        )
        profile_id = (await (await db.execute(
            "SELECT id FROM driver_profiles WHERE discord_user_id = ?", (str(user_id),)
        )).fetchone())[0]
        await db.execute(
            "INSERT INTO team_seats (team_instance_id, seat_number, driver_profile_id) "
            "VALUES (?, ?, ?)",
            (ti_id, seat_number, profile_id),
        )
    return ti_id


@pytest.mark.asyncio
async def test_the_opening_grid_is_ordered_by_team_then_driver(db_path):
    """Alphabetical by team, then by driver within the team, both case-insensitively.

    The ids are seeded in an order that contradicts the answer on every axis, so a run that
    happened to preserve insertion order would fail.
    """
    async with get_connection(db_path) as db:
        div_id, _ = await _bootstrap(db, server_id=70)
        await _seat(db, div_id, "zebra", [(1, "bravo"), (2, "Alpha")])
        await _seat(db, div_id, "Aardvark", [(3, "delta"), (4, "Charlie")])
        await db.commit()

    names = {1: "bravo", 2: "Alpha", 3: "delta", 4: "Charlie"}
    snaps = await opening_driver_standings(db_path, div_id, names)

    assert [s.driver_user_id for s in snaps] == [4, 3, 2, 1]
    assert [s.standing_position for s in snaps] == [1, 2, 3, 4]


@pytest.mark.asyncio
async def test_the_opening_grid_puts_everybody_on_zero(db_path):
    async with get_connection(db_path) as db:
        div_id, _ = await _bootstrap(db, server_id=71)
        await _seat(db, div_id, "Alpha", [(1, "One"), (2, "Two")])
        await db.commit()

    snaps = await opening_driver_standings(db_path, div_id, {1: "One", 2: "Two"})

    assert [s.total_points for s in snaps] == [0, 0]
    assert all(s.finish_counts == {} for s in snaps)
    assert all(s.race_participant is False for s in snaps)


@pytest.mark.asyncio
async def test_the_opening_grid_excludes_reserves(db_path):
    """The same drivers `compute_driver_standings` selects, and no others."""
    async with get_connection(db_path) as db:
        div_id, _ = await _bootstrap(db, server_id=72)
        await _seat(db, div_id, "Alpha", [(1, "One")])
        await _seat(db, div_id, "Reserve", [(9, "Nine")], is_reserve=1)
        await db.commit()

    snaps = await opening_driver_standings(db_path, div_id, {1: "One", 9: "Nine"})

    assert [s.driver_user_id for s in snaps] == [1]


@pytest.mark.asyncio
async def test_an_unresolved_driver_orders_by_their_id(db_path):
    """A name the caller could not resolve falls back to the id, as everywhere else."""
    async with get_connection(db_path) as db:
        div_id, _ = await _bootstrap(db, server_id=73)
        await _seat(db, div_id, "Alpha", [(500, "zulu"), (400, None)])
        await db.commit()

    snaps = await opening_driver_standings(db_path, div_id, {500: "zulu"})

    # "400" sorts before "zulu".
    assert [s.driver_user_id for s in snaps] == [400, 500]


@pytest.mark.asyncio
async def test_the_opening_constructors_are_ordered_by_name(db_path):
    async with get_connection(db_path) as db:
        div_id, _ = await _bootstrap(db, server_id=74)
        await _seat(db, div_id, "zebra", [(1, "One")], team_id=901)
        await _seat(db, div_id, "Aardvark", [(2, "Two")], team_id=902)
        await db.commit()

    snaps = await opening_team_standings(db_path, div_id)

    assert [s.team_instance_id for s in snaps] == [902, 901]
    assert [s.standing_position for s in snaps] == [1, 2]
    assert [s.total_points for s in snaps] == [0, 0]


@pytest.mark.asyncio
async def test_the_opening_constructors_hold_every_team_but_the_reserve(db_path):
    """Keyed by the division's team, as a constructors classification always is — so a team
    holds its place whatever role it has, or whether it has one at all (#375)."""
    async with get_connection(db_path) as db:
        div_id, _ = await _bootstrap(db, server_id=75)
        await _seat(db, div_id, "Alpha", [(1, "One")], role_id=901, team_id=901)
        await _seat(db, div_id, "Reserve", [(9, "Nine")], is_reserve=1, role_id=903,
                    team_id=903)
        await _seat(db, div_id, "Unmapped", [(2, "Two")], team_id=902)
        await db.commit()

    snaps = await opening_team_standings(db_path, div_id)

    assert [s.team_instance_id for s in snaps] == [901, 902]


@pytest.mark.asyncio
async def test_neither_opening_function_persists_anything(db_path):
    """There is no round for a snapshot row to key to (see the module comment)."""
    async with get_connection(db_path) as db:
        div_id, _ = await _bootstrap(db, server_id=76)
        await _seat(db, div_id, "Alpha", [(1, "One")], team_id=901)
        await db.commit()

    await opening_driver_standings(db_path, div_id, {1: "One"})
    await opening_team_standings(db_path, div_id)

    async with get_connection(db_path) as db:
        drivers = await (await db.execute(
            "SELECT COUNT(*) FROM driver_standings_snapshots")).fetchone()
        teams = await (await db.execute(
            "SELECT COUNT(*) FROM team_standings_snapshots")).fetchone()
    assert drivers[0] == 0
    assert teams[0] == 0


# ---------------------------------------------------------------------------
# The final tiebreak (#143)
#
# Every test below ties its two entries on *every* criterion the championship scores, which
# is what leaves the order to set iteration over snowflakes without the final tiebreak. The
# ids are seeded to contradict the answer, so a run that happened to preserve insertion
# order would fail.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_tied_drivers_are_ordered_by_team_then_name(db_path):
    """Nobody has scored: alphabetically by team, then by driver within the team."""
    async with get_connection(db_path) as db:
        div_id, _ = await _bootstrap(db, server_id=80)
        await _seat(db, div_id, "zebra", [(1, "bravo"), (2, "Alpha")])
        await _seat(db, div_id, "Aardvark", [(3, "delta"), (4, "Charlie")])
        r1 = await _round(db, div_id, 1)
        await db.commit()

    names = {1: "bravo", 2: "Alpha", 3: "delta", 4: "Charlie"}
    snaps = await compute_driver_standings(db_path, div_id, r1, names)

    assert [s.driver_user_id for s in snaps] == [4, 3, 2, 1]
    assert [s.standing_position for s in snaps] == [1, 2, 3, 4]


@pytest.mark.asyncio
async def test_an_unrelated_driver_does_not_reorder_two_tied_drivers(db_path):
    """The symptom the league sees: a driver joining must not swap two published positions.

    The same pair is computed twice, once in a division holding only them and once with
    three unrelated drivers beside them. Without the final tiebreak the second set rehashes
    and the pair can come out the other way round.
    """
    pair = [(700000000000000009, "bravo"), (700000000000000001, "alpha")]
    others = [
        (700000000000000002, "mike"),
        (700000000000000003, "november"),
        (700000000000000004, "oscar"),
    ]

    async with get_connection(db_path) as db:
        small_id, season_id = await _bootstrap(db, server_id=81)
        await _seat(db, small_id, "Alpha", pair)
        small_round = await _round(db, small_id, 1)
        await db.commit()

    # A second division of the same season: one league holds one live season.
    async with get_connection(db_path) as db:
        cur = await db.execute(
            "INSERT INTO divisions (season_id, name, mention_role_id, forecast_channel_id) "
            "VALUES (?, 'Bravo', 778, 889)",
            (season_id,),
        )
        big_id = cur.lastrowid
        await _seat(db, big_id, "Alpha", pair + others)
        big_round = await _round(db, big_id, 1)
        await db.commit()

    names = dict(pair + others)
    small = await compute_driver_standings(db_path, small_id, small_round, names)
    big = await compute_driver_standings(db_path, big_id, big_round, names)

    uids = {uid for uid, _ in pair}
    small_order = [s.driver_user_id for s in small if s.driver_user_id in uids]
    big_order = [s.driver_user_id for s in big if s.driver_user_id in uids]

    assert small_order == big_order, (
        "two tied drivers were reordered by the presence of unrelated drivers"
    )
    assert small_order == [700000000000000001, 700000000000000009], (
        "the pair should be ordered alphabetically: alpha before bravo"
    )


@pytest.mark.asyncio
async def test_tied_drivers_on_the_reserve_team_come_after_the_named_teams(db_path):
    """A reserve is last whatever their team's name, so 'Aardvark' does not beat 'zebra'."""
    async with get_connection(db_path) as db:
        div_id, _ = await _bootstrap(db, server_id=83)
        await _seat(db, div_id, "zebra", [(2, "alpha")])
        await _seat(db, div_id, "Aardvark reserves", [(1, "alpha")], is_reserve=1)
        r1 = await _round(db, div_id, 1)
        sr1 = await _session(db, r1, div_id)
        # Both retired: nought points, no classified finish, both participants.
        await _result_dnf(db, sr1, 2, pos=19)
        await _result_dnf(db, sr1, 1, pos=20)
        await db.commit()

    snaps = await compute_driver_standings(db_path, div_id, r1, {1: "alpha", 2: "alpha"})

    assert [s.driver_user_id for s in snaps] == [2, 1]


@pytest.mark.asyncio
async def test_a_tied_driver_with_no_seat_comes_after_the_reserves(db_path):
    """Their points stand, but a driver who left a division is of no team at all."""
    async with get_connection(db_path) as db:
        div_id, _ = await _bootstrap(db, server_id=84)
        await _seat(db, div_id, "zebra", [(3, "alpha")])
        await _seat(db, div_id, "Reserves", [(2, "alpha")], is_reserve=1)
        r1 = await _round(db, div_id, 1)
        sr1 = await _session(db, r1, div_id)
        await _result_dnf(db, sr1, 3, pos=18)
        await _result_dnf(db, sr1, 2, pos=19)
        # Driver 1 raced and holds no seat in the division any more.
        await _result_dnf(db, sr1, 1, pos=20)
        await db.commit()

    names = {1: "alpha", 2: "alpha", 3: "alpha"}
    snaps = await compute_driver_standings(db_path, div_id, r1, names)

    assert [s.driver_user_id for s in snaps] == [3, 2, 1]


@pytest.mark.asyncio
async def test_tied_drivers_sharing_a_display_name_order_by_ascending_id(db_path):
    """Display names are not unique on Discord, so the id is what makes the order total."""
    async with get_connection(db_path) as db:
        div_id, _ = await _bootstrap(db, server_id=85)
        await _seat(db, div_id, "Alpha", [(900, "Mika"), (800, "Mika")])
        r1 = await _round(db, div_id, 1)
        await db.commit()

    snaps = await compute_driver_standings(db_path, div_id, r1, {900: "Mika", 800: "Mika"})

    assert [s.driver_user_id for s in snaps] == [800, 900]


@pytest.mark.asyncio
async def test_an_unresolved_tied_driver_orders_by_their_id(db_path):
    """No name resolved is the same fallback the opening grid takes."""
    async with get_connection(db_path) as db:
        div_id, _ = await _bootstrap(db, server_id=86)
        await _seat(db, div_id, "Alpha", [(2, "two"), (1, "one")])
        r1 = await _round(db, div_id, 1)
        await db.commit()

    snaps = await compute_driver_standings(db_path, div_id, r1)

    assert [s.driver_user_id for s in snaps] == [1, 2]


@pytest.mark.asyncio
async def test_the_driver_order_reads_the_resolved_name_not_the_id(db_path):
    """The name decides, so the order inverts when the names do — the id cannot be what won."""
    async with get_connection(db_path) as db:
        div_id, _ = await _bootstrap(db, server_id=87)
        await _seat(db, div_id, "Alpha", [(1, "zulu"), (2, "alpha")])
        r1 = await _round(db, div_id, 1)
        await db.commit()

    forwards = await compute_driver_standings(db_path, div_id, r1, {1: "zulu", 2: "alpha"})
    backwards = await compute_driver_standings(db_path, div_id, r1, {1: "alpha", 2: "zulu"})

    assert [s.driver_user_id for s in forwards] == [2, 1]
    assert [s.driver_user_id for s in backwards] == [1, 2]


@pytest.mark.asyncio
async def test_the_final_tiebreak_never_outranks_the_countback(db_path):
    """It is the *final* tiebreak: a driver ahead on points stays ahead of an earlier name."""
    async with get_connection(db_path) as db:
        div_id, _ = await _bootstrap(db, server_id=88)
        await _seat(db, div_id, "zebra", [(1, "zulu")])
        await _seat(db, div_id, "Aardvark", [(2, "alpha")])
        r1 = await _round(db, div_id, 1)
        sr1 = await _session(db, r1, div_id)
        await _result(db, sr1, 1, pos=1, pts=25)
        await _result(db, sr1, 2, pos=2, pts=18)
        await db.commit()

    snaps = await compute_driver_standings(db_path, div_id, r1, {1: "zulu", 2: "alpha"})

    assert [s.driver_user_id for s in snaps] == [1, 2]


@pytest.mark.asyncio
async def test_tied_teams_are_ordered_by_name(db_path):
    """No round has been run, so the constructors are separated by name alone."""
    async with get_connection(db_path) as db:
        div_id, _ = await _bootstrap(db, server_id=89)
        await _seat(db, div_id, "zebra", [(1, "one")], team_id=501)
        await _seat(db, div_id, "Aardvark", [(2, "two")], team_id=502)
        r1 = await _round(db, div_id, 1)
        await db.commit()

    snaps = await compute_team_standings(db_path, div_id, r1)

    assert [s.team_instance_id for s in snaps] == [502, 501]


@pytest.mark.asyncio
async def test_a_tied_reserve_team_comes_after_the_named_teams(db_path):
    """Last whatever it is called, and whatever its id."""
    async with get_connection(db_path) as db:
        div_id, _ = await _bootstrap(db, server_id=90)
        await _seat(db, div_id, "zebra", [(1, "one")], team_id=602)
        await _seat(db, div_id, "Aardvark reserves", [(2, "two")],
                    is_reserve=1, team_id=601)
        r1 = await _round(db, div_id, 1)
        sr1 = await _session(db, r1, div_id)
        # The reserve team is only in the standings because its driver raced.
        await _result_dnf(db, sr1, 2, pos=20, team=601)
        await db.commit()

    snaps = await compute_team_standings(db_path, div_id, r1)

    assert [s.team_instance_id for s in snaps] == [602, 601]


@pytest.mark.asyncio
async def test_tied_teams_sharing_a_name_order_by_the_team_added_first(db_path):
    """The name is compared case-insensitively, so it can tie; the team's id makes it total.

    Seeded against the answer's alphabetical order, so a sort that fell through to the name's
    case would fail.
    """
    async with get_connection(db_path) as db:
        div_id, _ = await _bootstrap(db, server_id=91)
        first = await _seat(db, div_id, "alpha", [(1, "one")])
        second = await _seat(db, div_id, "Alpha", [(2, "two")])
        r1 = await _round(db, div_id, 1)
        await db.commit()

    snaps = await compute_team_standings(db_path, div_id, r1)

    assert [s.team_instance_id for s in snaps] == [first, second]


@pytest.mark.asyncio
async def test_a_tied_team_of_another_division_ranks_last(db_path):
    """A result names a team of its own division, which a submission guarantees; one that
    somehow named another division's team has no place in this one to order on."""
    async with get_connection(db_path) as db:
        div_id, season_id = await _bootstrap(db, server_id=93)
        cur = await db.execute(
            "INSERT INTO divisions (season_id, name, mention_role_id, forecast_channel_id) "
            "VALUES (?, 'Beta', 778, 889)",
            (season_id,),
        )
        await _seat(db, cur.lastrowid, "Aardvark", [(3, "three")], team_id=751)
        await _seat(db, div_id, "zebra", [(1, "one")], team_id=752)
        r1 = await _round(db, div_id, 1)
        sr1 = await _session(db, r1, div_id)
        await _result_dnf(db, sr1, 1, pos=19, team=752)
        await _result_dnf(db, sr1, 3, pos=20, team=751)
        await db.commit()

    snaps = await compute_team_standings(db_path, div_id, r1)

    assert [s.team_instance_id for s in snaps] == [752, 751]


@pytest.mark.asyncio
async def test_the_team_final_tiebreak_never_outranks_the_countback(db_path):
    """A team ahead on points stays ahead of one with an earlier name."""
    async with get_connection(db_path) as db:
        div_id, _ = await _bootstrap(db, server_id=92)
        await _seat(db, div_id, "zebra", [(1, "one")], team_id=801)
        await _seat(db, div_id, "Aardvark", [(2, "two")], team_id=802)
        r1 = await _round(db, div_id, 1)
        sr1 = await _session(db, r1, div_id)
        await _result(db, sr1, 1, pos=1, pts=25, team=801)
        await _result(db, sr1, 2, pos=2, pts=18, team=802)
        await db.commit()

    snaps = await compute_team_standings(db_path, div_id, r1)

    assert [s.team_instance_id for s in snaps] == [801, 802]


# ---------------------------------------------------------------------------
# The snapshot stores the order the league was shown (#143)
# ---------------------------------------------------------------------------


async def _stored_order(db_path, division_id, round_id) -> list[int]:
    """The persisted classification of *round_id*, by standing position."""
    async with get_connection(db_path) as db:
        rows = await (
            await db.execute(
                "SELECT driver_user_id FROM driver_standings_snapshots "
                "WHERE division_id = ? AND round_id = ? ORDER BY standing_position",
                (division_id, round_id),
            )
        ).fetchall()
    return [int(r["driver_user_id"]) for r in rows]


async def _persist_round(db_path, round_id, division_id, names=None) -> None:
    """The round's standings computed and saved in one save, as a results save makes them."""
    async with get_connection(db_path) as db:
        await compute_and_persist_round_on(db, round_id, division_id, names)
        await db.commit()


@pytest.mark.asyncio
async def test_the_persisted_snapshot_is_ordered_on_the_names_given(db_path):
    """A full tie is stored in the order it is posted in, not by user id."""
    async with get_connection(db_path) as db:
        div_id, _ = await _bootstrap(db, server_id=94)
        await _seat(db, div_id, "Alpha", [(1, "zulu"), (2, "alpha")])
        r1 = await _round(db, div_id, 1)
        await db.commit()

    await _persist_round(db_path, r1, div_id, {1: "zulu", 2: "alpha"})

    assert await _stored_order(db_path, div_id, r1) == [2, 1]


@pytest.mark.asyncio
async def test_the_persisted_snapshot_falls_back_to_the_id_with_no_names(db_path):
    """Nothing to resolve a name from leaves the tie to the ascending user id."""
    async with get_connection(db_path) as db:
        div_id, _ = await _bootstrap(db, server_id=95)
        await _seat(db, div_id, "Alpha", [(1, "zulu"), (2, "alpha")])
        r1 = await _round(db, div_id, 1)
        await db.commit()

    await _persist_round(db_path, r1, div_id)

    assert await _stored_order(db_path, div_id, r1) == [1, 2]


@pytest.mark.asyncio
async def test_a_cascade_orders_every_round_it_rewrites_on_the_same_names(db_path):
    """One resolution covers the cascade, so no round of it reverts to the id."""
    async with get_connection(db_path) as db:
        div_id, _ = await _bootstrap(db, server_id=96)
        await _seat(db, div_id, "Alpha", [(1, "zulu"), (2, "alpha")])
        r1 = await _round(db, div_id, 1)
        r2 = await _round(db, div_id, 2)
        await db.commit()

    async with get_connection(db_path) as db:
        await cascade_recompute_from_round_on(db, div_id, r1, {1: "zulu", 2: "alpha"})
        await db.commit()

    assert await _stored_order(db_path, div_id, r1) == [2, 1]
    assert await _stored_order(db_path, div_id, r2) == [2, 1]


# ── A driver who changed account mid-season (issue #243) ─────────────────────────

PAST, NOW = 5101, 5102


async def _driver_moved(db) -> None:
    """A driver on PAST who has since made NOW their current account."""
    cursor = await db.execute(
        "INSERT INTO driver_profiles (discord_user_id, current_state) "
        "VALUES (?, 'ASSIGNED')",
        (str(PAST),),
    )
    await db.execute(
        "UPDATE driver_profiles SET discord_user_id = ? WHERE id = ?",
        (str(NOW), cursor.lastrowid),
    )


@pytest.mark.asyncio
async def test_results_under_two_accounts_are_counted_as_one_driver(db_path):
    """Round 1 raced on PAST, round 2 on NOW: one line, under NOW, with every point."""
    async with get_connection(db_path) as db:
        div_id, _ = await _bootstrap(db)
        await _driver_moved(db)
        r1 = await _round(db, div_id, 1)
        sr1 = await _session(db, r1, div_id)
        await _result(db, sr1, PAST, pos=1, pts=25)
        await _result(db, sr1, 333, pos=2, pts=18)
        r2 = await _round(db, div_id, 2)
        sr2 = await _session(db, r2, div_id)
        await _result(db, sr2, NOW, pos=2, pts=18)
        await _result(db, sr2, 333, pos=1, pts=25)
        await db.commit()

    snaps = await compute_driver_standings(db_path, div_id, r2)

    by_uid = {s.driver_user_id: s for s in snaps}
    assert set(by_uid) == {NOW, 333}
    assert by_uid[NOW].total_points == 43
    assert by_uid[NOW].finish_counts == {1: 1, 2: 1}
    # 43 each; the countback is level, and NOW's P1 came first.
    assert by_uid[NOW].standing_position == 1


@pytest.mark.asyncio
async def test_the_previous_position_is_read_through_a_past_account(db_path):
    """E10: the reference round stands under PAST; the arrow is drawn for NOW."""
    async with get_connection(db_path) as db:
        division_id, rounds = await _division_with_rounds(db, 2)
        await _driver_moved(db)
        await _snapshot(db, division_id, rounds[0], {PAST: 1, 8: 2})
        await db.commit()

    previous = await previous_standing_positions(db_path, division_id, rounds[1])

    assert previous == {NOW: 1, 8: 2}


@pytest.mark.asyncio
async def test_a_recompute_leaves_no_row_under_the_past_account(db_path):
    """E9: round 1 was computed under PAST; recomputed after the switch it stands under NOW
    alone."""
    async with get_connection(db_path) as db:
        div_id, _ = await _bootstrap(db)
        r1 = await _round(db, div_id, 1)
        await _result(db, await _session(db, r1, div_id), PAST, pos=1, pts=25)
        await db.commit()
    await _persist_round(db_path, r1, div_id)
    async with get_connection(db_path) as db:
        await _driver_moved(db)
        await db.commit()

    await _persist_round(db_path, r1, div_id)

    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT driver_user_id, total_points FROM driver_standings_snapshots "
            "WHERE round_id = ?",
            (r1,),
        )
        rows = [tuple(r) for r in await cursor.fetchall()]
    assert rows == [(NOW, 25)]


@pytest.mark.asyncio
async def test_a_recomputation_that_reorders_a_round_leaves_its_standings_posting_found(
    db_path,
):
    """A round's standings posting is a row keyed by the round, not a column on whichever
    driver led it (architecture.md, "Posting to Discord"). Round 1 is led by PAST, with 222
    second, and both championships are posted across several messages. PAST then moves to
    NOW and 222 is given the win, so the recomputation reorders the round's rows and drops the
    one under PAST. The posting is still found, every message of it; a repost replaces it in
    place; and the round holds one posting, nothing left behind."""
    from leaguebot.results.services.publishing.results_post_service import (
        STANDINGS_CONSTRUCTORS,
        STANDINGS_DRIVERS,
        get_standings_message_id,
        get_standings_message_ids,
        set_standings_message_id_on,
    )

    async with get_connection(db_path) as db:
        div_id, _ = await _bootstrap(db)
        r1 = await _round(db, div_id, 1)
        sr1 = await _session(db, r1, div_id)
        await _result(db, sr1, PAST, pos=1, pts=25)
        await _result(db, sr1, 222, pos=2, pts=18)
        await db.commit()
    await _persist_round(db_path, r1, div_id)
    async with get_connection(db_path) as db:
        await set_standings_message_id_on(
            db, div_id, r1, 4444, STANDINGS_DRIVERS, message_ids="[4444, 4445, 4446]"
        )
        await set_standings_message_id_on(
            db, div_id, r1, 5555, STANDINGS_CONSTRUCTORS, message_ids="[5555, 5556]"
        )
        await _driver_moved(db)
        await db.execute(
            "UPDATE race_session_results SET finishing_position = 3 - finishing_position, "
            "points_awarded = 43 - points_awarded WHERE session_result_id = ?",
            (sr1,),
        )
        await db.commit()

    await _persist_round(db_path, r1, div_id)

    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT driver_user_id FROM driver_standings_snapshots WHERE round_id = ? "
            "ORDER BY standing_position",
            (r1,),
        )
        assert [r[0] for r in await cursor.fetchall()] == [222, NOW]
    assert await get_standings_message_id(db_path, div_id, r1) == 4444
    assert await get_standings_message_ids(db_path, div_id, r1) == [4444, 4445, 4446]
    assert await get_standings_message_id(db_path, div_id, r1, STANDINGS_CONSTRUCTORS) == 5555
    assert await get_standings_message_ids(
        db_path, div_id, r1, STANDINGS_CONSTRUCTORS
    ) == [5555, 5556]

    async with get_connection(db_path) as db:
        await set_standings_message_id_on(
            db, div_id, r1, 7777, STANDINGS_DRIVERS, message_ids="[7777]"
        )
        await db.commit()

    assert await get_standings_message_ids(db_path, div_id, r1) == [7777]
    assert await get_standings_message_id(db_path, div_id, r1, STANDINGS_CONSTRUCTORS) == 5555
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT COUNT(*) FROM round_standings_posts WHERE round_id = ?", (r1,)
        )
        assert (await cursor.fetchone())[0] == 1


@pytest.mark.asyncio
async def test_a_recompute_leaves_a_row_it_no_longer_names_for_another_reason(db_path):
    """Only a row superseded by an account change is dropped. A driver the recomputation
    leaves out for any other reason — here one whose only result was removed — keeps the row
    they had, exactly as before issue #243."""
    async with get_connection(db_path) as db:
        div_id, _ = await _bootstrap(db)
        r1 = await _round(db, div_id, 1)
        sr1 = await _session(db, r1, div_id)
        await _result(db, sr1, 111, pos=1, pts=25)
        await _result(db, sr1, 222, pos=2, pts=18)
        await db.commit()
    await _persist_round(db_path, r1, div_id)
    async with get_connection(db_path) as db:
        await db.execute("DELETE FROM race_session_results WHERE driver_user_id = 222")
        await db.commit()

    await _persist_round(db_path, r1, div_id)

    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT driver_user_id FROM driver_standings_snapshots WHERE round_id = ? "
            "ORDER BY driver_user_id",
            (r1,),
        )
        assert [r[0] for r in await cursor.fetchall()] == [111, 222]


# ---------------------------------------------------------------------------
# The standings order, apart from the database (#144)
# ---------------------------------------------------------------------------
#
# `order_drivers` and `order_teams` hold the rule the two `compute_*` functions order by; the
# tests above pin it through the database, these without one — which is how the standings
# preview calls it, over results it fabricated.

FEATURE = SessionType.FEATURE_RACE.value
SPRINT = SessionType.SPRINT_RACE.value


def _order(results, points, **overrides):
    from leaguebot.results.services.standings.standings_service import order_drivers, tally_feature_finishes

    finish_counts, first_finish_rounds = tally_feature_finishes(results)
    return order_drivers(
        list(points),
        points=points,
        finish_counts=finish_counts,
        first_finish_rounds=first_finish_rounds,
        participants=overrides.get("participants", set(points)),
        seats=overrides.get("seats", {}),
        names=overrides.get("names", {}),
    )


def test_on_equal_points_a_win_beats_none():
    """The Bergström and Castellano case: a win outranks a best of third, level on points."""
    results = [
        (1, FEATURE, "CLASSIFIED", 3, 1),
        (2, FEATURE, "CLASSIFIED", 1, 2),
    ]
    assert _order(results, {1: 95, 2: 95}) == [2, 1]


def test_points_come_before_the_countback():
    results = [(1, FEATURE, "CLASSIFIED", 1, 1), (2, FEATURE, "CLASSIFIED", 9, 1)]
    assert _order(results, {1: 10, 2: 11}) == [2, 1]


def test_equal_counts_go_to_whoever_reached_the_position_first():
    results = [(1, FEATURE, "CLASSIFIED", 2, 3), (2, FEATURE, "CLASSIFIED", 2, 1)]
    assert _order(results, {1: 50, 2: 50}) == [2, 1]


def test_only_a_classified_feature_race_finish_counts():
    """A sprint win, a disqualification from first and a qualifying pole count for nothing."""
    results = [
        (1, SPRINT, "CLASSIFIED", 1, 1),
        (1, FEATURE, "DSQ", 1, 2),
        (1, SessionType.FEATURE_QUALIFYING.value, "CLASSIFIED", 1, 2),
        (2, FEATURE, "CLASSIFIED", 5, 1),
    ]
    assert _order(results, {1: 30, 2: 30}) == [2, 1]


def test_participation_then_the_final_tiebreak_settle_what_the_countback_cannot():
    points = {1: 0, 2: 0, 3: 0}
    seats = {1: (0, "Zephyr"), 2: (0, "Alpine"), 3: (1, "Reserve")}
    # 3 raced and 1 and 2 did not: participation first, then the team's name.
    assert _order([], points, participants={3}, seats=seats) == [3, 2, 1]
    # Nobody raced: the reserve team after every named team.
    assert _order([], points, participants=set(), seats=seats) == [2, 1, 3]


def test_teams_are_ordered_by_the_same_countback():
    from leaguebot.results.services.standings.standings_service import order_teams, tally_feature_finishes

    finish_counts, first_finish_rounds = tally_feature_finishes(
        [(10, FEATURE, "CLASSIFIED", 4, 1), (20, FEATURE, "CLASSIFIED", 1, 2)]
    )
    ordered = order_teams(
        [10, 20],
        points={10: 160, 20: 160},
        finish_counts=finish_counts,
        first_finish_rounds=first_finish_rounds,
        team_meta={10: (0, "Alpha"), 20: (0, "Bravo")},
    )
    assert ordered == [20, 10]


# ---------------------------------------------------------------------------
# The snapshot writers on a handed connection (#439)
# ---------------------------------------------------------------------------


async def _snapshot_totals(db, table: str, key: str) -> dict[tuple[int, int], int]:
    """(round, driver or team) -> total points, as *db* sees them."""
    rows = await (await db.execute(f"SELECT round_id, {key}, total_points FROM {table}")).fetchall()
    return {(r["round_id"], int(r[key])): r["total_points"] for r in rows}


async def test_the_on_forms_write_on_the_handed_connection(db_path):
    """A review's save recomputes the standings on its own connection: the writers read the points
    it has just rewritten, write what a rollback takes back, and commit nothing themselves.
    Persisting the same snapshots twice leaves one row per driver and team."""
    from leaguebot.results.services.standings.standings_service import (
        cascade_recompute_from_round_on,
        compute_and_persist_round_on,
        compute_driver_standings_on,
        compute_team_standings_on,
        persist_snapshots_on,
    )

    names = {1: "zulu", 2: "alpha"}
    async with get_connection(db_path) as db:
        div_id, _ = await _bootstrap(db, server_id=97)
        await _seat(db, div_id, "Alpha", [(1, "zulu"), (2, "alpha")], team_id=901)
        r1 = await _round(db, div_id, 1)
        r2 = await _round(db, div_id, 2)
        sr = await _session(db, r1, div_id)
        await _result(db, sr, 1, 1, 25, team=901)
        await _result(db, sr, 2, 2, 18, team=901)
        await db.commit()

    async with get_connection(db_path) as db:
        # The save's own points change, made before the standings are recomputed.
        await db.execute(
            "UPDATE race_session_results SET points_awarded = 10 WHERE driver_user_id = 1"
        )
        await compute_and_persist_round_on(db, r1, div_id, names)
        assert await _snapshot_totals(db, "driver_standings_snapshots", "driver_user_id") == {
            (r1, 1): 10, (r1, 2): 18,
        }

        await cascade_recompute_from_round_on(db, div_id, r1, names)
        assert await _snapshot_totals(db, "driver_standings_snapshots", "driver_user_id") == {
            (r1, 1): 10, (r1, 2): 18, (r2, 1): 10, (r2, 2): 18,
        }
        assert await _snapshot_totals(db, "team_standings_snapshots", "team_instance_id") == {
            (r1, 901): 28, (r2, 901): 28,
        }
        await db.rollback()

    async with get_connection(db_path) as other:
        assert await _snapshot_totals(other, "driver_standings_snapshots", "driver_user_id") == {}
        assert await _snapshot_totals(other, "team_standings_snapshots", "team_instance_id") == {}
        points = await (await other.execute(
            "SELECT points_awarded FROM race_session_results WHERE driver_user_id = 1"
        )).fetchone()
    assert points[0] == 25

    async with get_connection(db_path) as db:
        drivers = await compute_driver_standings_on(db, div_id, r1, names)
        teams = await compute_team_standings_on(db, div_id, r1)
        await persist_snapshots_on(db, drivers, teams)
        await persist_snapshots_on(db, drivers, teams)
        assert await _snapshot_totals(db, "driver_standings_snapshots", "driver_user_id") == {
            (r1, 1): 25, (r1, 2): 18,
        }
        driver_rows = await (await db.execute(
            "SELECT COUNT(*) FROM driver_standings_snapshots")).fetchone()
        team_rows = await (await db.execute(
            "SELECT COUNT(*) FROM team_standings_snapshots")).fetchone()
        await db.rollback()
    assert (driver_rows[0], team_rows[0]) == (2, 1)
