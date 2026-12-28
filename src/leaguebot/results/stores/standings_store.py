"""Every write to the championships as they stood after each round: the drivers' (`driver_standings_snapshots`) and
the teams' (`team_standings_snapshots`).

Where a round's standings are posted is `results_post_store`'s, kept apart so that a recomputation, which reorders
and drops these rows, never loses a message.
"""
from __future__ import annotations

import json
from collections.abc import Sequence

import aiosqlite

from leaguebot.results.models.standings_snapshot import DriverStandingsSnapshot, TeamStandingsSnapshot


async def record_driver(
    db: aiosqlite.Connection, snap: DriverStandingsSnapshot, driver_profile_id: int | None
) -> None:
    """Record a driver's place after a round, in place of the one recorded before for the same account.
    *driver_profile_id* is the driver's own, which *snap* need not carry."""
    await db.execute(
        """
        INSERT INTO driver_standings_snapshots
            (round_id, division_id, driver_user_id, standing_position, total_points,
             finish_counts, first_finish_rounds, driver_profile_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(round_id, division_id, driver_user_id)
        DO UPDATE SET
            standing_position = excluded.standing_position,
            total_points = excluded.total_points,
            finish_counts = excluded.finish_counts,
            first_finish_rounds = excluded.first_finish_rounds,
            driver_profile_id = excluded.driver_profile_id
        """,
        (
            snap.round_id,
            snap.division_id,
            snap.driver_user_id,
            snap.standing_position,
            snap.total_points,
            json.dumps(snap.finish_counts),
            json.dumps(snap.first_finish_rounds),
            driver_profile_id,
        ),
    )


async def record_team(db: aiosqlite.Connection, snap: TeamStandingsSnapshot) -> None:
    """Record a team's place after a round, in place of the one recorded before."""
    await db.execute(
        """
        INSERT INTO team_standings_snapshots
            (round_id, division_id, team_instance_id, standing_position, total_points,
             finish_counts, first_finish_rounds)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(round_id, division_id, team_instance_id)
        DO UPDATE SET
            standing_position = excluded.standing_position,
            total_points = excluded.total_points,
            finish_counts = excluded.finish_counts,
            first_finish_rounds = excluded.first_finish_rounds
        """,
        (
            snap.round_id,
            snap.division_id,
            snap.team_instance_id,
            snap.standing_position,
            snap.total_points,
            json.dumps(snap.finish_counts),
            json.dumps(snap.first_finish_rounds),
        ),
    )


async def drop_accounts(
    db: aiosqlite.Connection, round_id: int, division_id: int, user_ids: Sequence[int]
) -> None:
    """Drop the places after a round of *user_ids*, accounts their drivers have since left."""
    marks = ",".join("?" for _ in user_ids)
    await db.execute(
        "DELETE FROM driver_standings_snapshots WHERE round_id = ? AND division_id = ? "
        f"AND driver_user_id IN ({marks})",  # noqa: S608
        (round_id, division_id, *user_ids),
    )


async def delete_rounds(db: aiosqlite.Connection, round_ids: Sequence[int]) -> None:
    """Delete both championships as they stood after each of *round_ids*."""
    marks = ", ".join("?" for _ in round_ids)
    await db.execute(
        f"DELETE FROM driver_standings_snapshots WHERE round_id IN ({marks})",  # noqa: S608
        tuple(round_ids),
    )
    await db.execute(
        f"DELETE FROM team_standings_snapshots WHERE round_id IN ({marks})",  # noqa: S608
        tuple(round_ids),
    )


# ── The drivers they name ───────────────────────────────────────────────────────────────────────


async def let_go_of_drivers(
    db: aiosqlite.Connection, driver_profile_ids: Sequence[int]
) -> None:
    """Take *driver_profile_ids* off the places that name them, as the drivers are deleted. The places keep
    naming them by account."""
    marks = ",".join("?" * len(driver_profile_ids))
    await db.execute(
        "UPDATE driver_standings_snapshots SET driver_profile_id = NULL "
        f"WHERE driver_profile_id IN ({marks})",  # noqa: S608
        tuple(driver_profile_ids),
    )


async def hand_over(db: aiosqlite.Connection, kept_id: int, absorbed_id: int) -> None:
    """Hand every place of the driver *absorbed_id* to the driver *kept_id*, as the two are merged."""
    await db.execute(
        "UPDATE driver_standings_snapshots SET driver_profile_id = ? WHERE driver_profile_id = ?",
        (kept_id, absorbed_id),
    )
