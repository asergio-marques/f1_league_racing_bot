"""Every write to who sits where: the seats of a division's teams (`team_seats`), the placements that fill them
(`driver_season_assignments`), and the lineup each round keeps of them (`round_lineups`).

A seat names its driver and a placement names its seat, so what moves a driver writes both; which goes first is
the caller's, a link stopping the one that would leave the other pointing at nothing.
"""
from __future__ import annotations

from collections.abc import Sequence

import aiosqlite

from leaguebot.framework.db.database import inserted_id

# ── The seats ───────────────────────────────────────────────────────────────────────────────────


async def open_seat(db: aiosqlite.Connection, team_instance_id: int, number: int) -> int:
    """Give a team an empty seat; its id."""
    cursor = await db.execute(
        "INSERT INTO team_seats (team_instance_id, seat_number, driver_profile_id) "
        "VALUES (?, ?, NULL)",
        (team_instance_id, number),
    )
    return inserted_id(cursor)


async def fill_seat(db: aiosqlite.Connection, seat_id: int, driver_profile_id: int) -> None:
    """Seat a driver."""
    await db.execute(
        "UPDATE team_seats SET driver_profile_id = ? WHERE id = ?", (driver_profile_id, seat_id)
    )


async def empty_seat(db: aiosqlite.Connection, seat_id: int) -> None:
    """Empty a seat."""
    await db.execute("UPDATE team_seats SET driver_profile_id = NULL WHERE id = ?", (seat_id,))


async def empty_season_seats(
    db: aiosqlite.Connection, driver_profile_id: int, season_id: int
) -> None:
    """Empty every seat a driver holds in a season. Those of a finished season are its archive, and stand."""
    await db.execute(
        "UPDATE team_seats SET driver_profile_id = NULL "
        "WHERE driver_profile_id = ? AND team_instance_id IN ("
        "    SELECT ti.id FROM team_instances ti "
        "    JOIN divisions d ON d.id = ti.division_id WHERE d.season_id = ?)",
        (driver_profile_id, season_id),
    )


async def empty_drivers_seats(
    db: aiosqlite.Connection, driver_profile_ids: Sequence[int]
) -> None:
    """Empty every seat *driver_profile_ids* hold, in any season."""
    marks = ",".join("?" for _ in driver_profile_ids)
    await db.execute(
        f"UPDATE team_seats SET driver_profile_id = NULL WHERE driver_profile_id IN ({marks})",
        tuple(driver_profile_ids),
    )


async def delete_division_seats(db: aiosqlite.Connection, division_ids: Sequence[int]) -> None:
    """Delete every seat of the teams of *division_ids*."""
    marks = ",".join("?" * len(division_ids))
    await db.execute(
        "DELETE FROM team_seats WHERE team_instance_id IN "
        f"(SELECT id FROM team_instances WHERE division_id IN ({marks}))",
        tuple(division_ids),
    )


async def hand_over_seats(db: aiosqlite.Connection, kept_id: int, absorbed_id: int) -> None:
    """Hand every seat of the driver *absorbed_id* to the driver *kept_id*, as the two are merged."""
    await db.execute(
        "UPDATE team_seats SET driver_profile_id = ? WHERE driver_profile_id = ?",
        (kept_id, absorbed_id),
    )


# ── The placements ──────────────────────────────────────────────────────────────────────────────


async def insert_placement(
    db: aiosqlite.Connection,
    *,
    driver_profile_id: int,
    season_id: int,
    division_id: int,
    seat_id: int,
    committed: bool,
) -> None:
    """Place a driver in a seat of a division, *committed* where the placement is confirmed as it is made."""
    await db.execute(
        "INSERT INTO driver_season_assignments "
        "(driver_profile_id, season_id, division_id, team_seat_id, committed) "
        "VALUES (?, ?, ?, ?, ?)",
        (driver_profile_id, season_id, division_id, seat_id, int(committed)),
    )


async def move_placement(
    db: aiosqlite.Connection, placement_id: int, seat_id: int, *, division_id: int | None = None
) -> None:
    """Move a placement to another seat, and to another division where *division_id* names it."""
    if division_id is None:
        await db.execute(
            "UPDATE driver_season_assignments SET team_seat_id = ? WHERE id = ?",
            (seat_id, placement_id),
        )
        return
    await db.execute(
        "UPDATE driver_season_assignments "
        "SET division_id = ?, team_seat_id = ? "
        "WHERE id = ?",
        (division_id, seat_id, placement_id),
    )


async def commit_placements(db: aiosqlite.Connection, season_id: int) -> int:
    """Commit every placement of a season not yet committed; how many."""
    cursor = await db.execute(
        "UPDATE driver_season_assignments SET committed = 1 "
        "WHERE season_id = ? AND committed = 0",
        (season_id,),
    )
    return cursor.rowcount


async def discard_uncommitted(db: aiosqlite.Connection, season_id: int) -> int:
    """Discard every placement of a season not yet committed, emptying the seat of each; how many. The drivers
    placed stood outside the championship, and earn no history of it."""
    await db.execute(
        "UPDATE team_seats SET driver_profile_id = NULL WHERE id IN ("
        "  SELECT team_seat_id FROM driver_season_assignments "
        "  WHERE season_id = ? AND committed = 0 AND team_seat_id IS NOT NULL)",
        (season_id,),
    )
    cursor = await db.execute(
        "DELETE FROM driver_season_assignments WHERE season_id = ? AND committed = 0",
        (season_id,),
    )
    return cursor.rowcount


async def discard_drivers_uncommitted(
    db: aiosqlite.Connection, driver_profile_id: int, season_id: int
) -> None:
    """Discard every placement of one driver in a season not yet committed, emptying the seat of each."""
    await db.execute(
        "UPDATE team_seats SET driver_profile_id = NULL WHERE id IN ("
        "SELECT team_seat_id FROM driver_season_assignments "
        "WHERE driver_profile_id = ? AND season_id = ? AND committed = 0)",
        (driver_profile_id, season_id),
    )
    await db.execute(
        "DELETE FROM driver_season_assignments "
        "WHERE driver_profile_id = ? AND season_id = ? AND committed = 0",
        (driver_profile_id, season_id),
    )


async def delete_placement(db: aiosqlite.Connection, placement_id: int) -> None:
    """Take a placement away."""
    await db.execute("DELETE FROM driver_season_assignments WHERE id = ?", (placement_id,))


async def delete_season_placements(
    db: aiosqlite.Connection, driver_profile_id: int, season_id: int
) -> None:
    """Take away every placement of a driver in a season."""
    await db.execute(
        "DELETE FROM driver_season_assignments "
        "WHERE driver_profile_id = ? AND season_id = ?",
        (driver_profile_id, season_id),
    )


async def delete_drivers_placements(
    db: aiosqlite.Connection, driver_profile_ids: Sequence[int]
) -> None:
    """Take away every placement of *driver_profile_ids*, in any season."""
    marks = ",".join("?" for _ in driver_profile_ids)
    await db.execute(
        f"DELETE FROM driver_season_assignments WHERE driver_profile_id IN ({marks})",
        tuple(driver_profile_ids),
    )


async def delete_division_placements(
    db: aiosqlite.Connection, division_ids: Sequence[int]
) -> None:
    """Take away every placement in *division_ids*."""
    marks = ",".join("?" * len(division_ids))
    await db.execute(
        f"DELETE FROM driver_season_assignments WHERE division_id IN ({marks})",
        tuple(division_ids),
    )


async def hand_over_placements(db: aiosqlite.Connection, kept_id: int, absorbed_id: int) -> None:
    """Hand every placement of the driver *absorbed_id* to the driver *kept_id*, as the two are merged."""
    await db.execute(
        "UPDATE driver_season_assignments SET driver_profile_id = ? WHERE driver_profile_id = ?",
        (kept_id, absorbed_id),
    )
