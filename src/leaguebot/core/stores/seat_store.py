"""Every write to who sits where: the seats of a division's teams (`team_seats`), the placements that fill them
(`driver_season_assignments`), and the lineup each round keeps of them (`round_lineups`).

A seat names its driver and a placement names its seat, so what moves a driver writes both. A seat cannot be
deleted while a placement names it, so which of the two is deleted first is the caller's to choose; the two
functions that discard a placement empty its seat first, the placement being how the seat is found.
"""
from __future__ import annotations

from collections.abc import Iterable, Sequence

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


# ── The lineup a round keeps ────────────────────────────────────────────────────────────────────


def uncommitted_seat_excluded(seat_alias: str = "ts") -> str:
    """SQL predicate: the seat *seat_alias* is not held by an uncommitted driver mid-season.

    A driver placed in Ongoing, placements stands outside the championship until placements
    are confirmed: no check-in, no attendance, no results, no standings, no lineup. A reader of the
    championship that walks the seats adds this predicate; `division_seating`, which reads them through the
    placements, states the same in its join.

    Written as the absence of an *uncommitted* placement in a confirmed season, rather than
    the presence of a committed one, so a seat whose occupant holds no placement row reads as
    it always did. In a season still in Placements every placement is uncommitted and nothing
    is being raced, so the predicate leaves those seats alone.
    """
    return (
        "NOT EXISTS (SELECT 1 FROM driver_season_assignments uc "
        "JOIN seasons ucs ON ucs.id = uc.season_id "
        f"WHERE uc.team_seat_id = {seat_alias}.id "
        f"AND uc.driver_profile_id = {seat_alias}.driver_profile_id "
        "AND uc.committed = 0 AND ucs.status = 'ACTIVE')"
    )


async def record_lineup(
    db: aiosqlite.Connection, round_id: int, division_id: int, *, keeping: Sequence[int]
) -> None:
    """Record who holds a seat of a division as a round's lineup, one row for each driver whose placement is
    confirmed. It replaces any lineup the round has but for the rows of the drivers in *keeping*, and those
    marked ``kept`` (`keep_in_lineup`), which stay as they are, team and all."""
    marks = ", ".join("?" for _ in keeping)
    await db.execute(
        "DELETE FROM round_lineups WHERE round_id = ? AND kept = 0 "
        f"AND driver_profile_id NOT IN ({marks})",
        (round_id, *keeping),
    )
    await db.execute(
        f"""
        INSERT INTO round_lineups (round_id, driver_profile_id, team_instance_id)
        SELECT ?, ts.driver_profile_id, ts.team_instance_id
        FROM team_seats ts
        JOIN team_instances ti ON ti.id = ts.team_instance_id
        WHERE ti.division_id = ?
          AND ts.driver_profile_id IS NOT NULL
          AND {uncommitted_seat_excluded("ts")}
        ORDER BY ts.id
        ON CONFLICT (round_id, driver_profile_id) DO NOTHING
        """,
        (round_id, division_id),
    )


async def keep_in_lineup(
    db: aiosqlite.Connection, round_id: int, driver_profile_ids: Sequence[int]
) -> None:
    """Mark drivers of a round's lineup as kept: `record_lineup` leaves their rows alone from then on."""
    marks = ", ".join("?" for _ in driver_profile_ids)
    await db.execute(
        f"UPDATE round_lineups SET kept = 1 WHERE round_id = ? AND driver_profile_id IN ({marks})",
        (round_id, *driver_profile_ids),
    )


async def put_in_lineup(
    db: aiosqlite.Connection, round_id: int, team_of_account: Iterable[tuple[int, int]]
) -> None:
    """Put each driver of *team_of_account*, pairs of (account, team instance), in a round's lineup under that
    team, whichever of their accounts it names."""
    await db.executemany(
        "INSERT INTO round_lineups (round_id, driver_profile_id, team_instance_id) "
        "SELECT ?, driver_profile_id, ? FROM driver_accounts WHERE discord_user_id = ? "
        "ON CONFLICT (round_id, driver_profile_id) "
        "DO UPDATE SET team_instance_id = excluded.team_instance_id",
        [(round_id, team_id, str(account)) for account, team_id in team_of_account],
    )


async def hand_over_lineups(db: aiosqlite.Connection, kept_id: int, absorbed_id: int) -> None:
    """Hand the driver *absorbed_id*'s place in every round's lineup to the driver *kept_id*, as the two are
    merged."""
    await db.execute(
        "UPDATE round_lineups SET driver_profile_id = ? WHERE driver_profile_id = ?",
        (kept_id, absorbed_id),
    )
