"""Every write to the league's drivers: the profile of each (`driver_profiles`), the accounts they have held
(`driver_accounts`), the divisions they took part in (`driver_division_memberships`) and their history of past
seasons (`driver_history_entries`).

The schema's triggers write the other rows of `driver_accounts` and `driver_division_memberships`: an account
as it becomes a driver's, a membership as a placement is committed.
"""
from __future__ import annotations

from collections.abc import Sequence

import aiosqlite

from leaguebot.core.models.driver_profile import DriverState
from leaguebot.framework.db.database import inserted_id

# ── The driver ──────────────────────────────────────────────────────────────────────────────────


async def insert_driver(
    db: aiosqlite.Connection, discord_user_id: str, state: DriverState
) -> int:
    """Give an account a profile, in *state*, never a former driver's; its id."""
    cursor = await db.execute(
        "INSERT INTO driver_profiles (discord_user_id, current_state, former_driver) "
        "VALUES (?, ?, 0)",
        (discord_user_id, state.value),
    )
    return inserted_id(cursor)


async def insert_test_driver(db: aiosqlite.Connection, discord_user_id: str, name: str) -> int:
    """Give a driver of test mode, shown as *name*, a profile, at Not Signed Up; its id."""
    cursor = await db.execute(
        "INSERT INTO driver_profiles "
        "(discord_user_id, current_state, former_driver, is_test_driver, test_display_name) "
        "VALUES (?, ?, 0, 1, ?)",
        (discord_user_id, DriverState.NOT_SIGNED_UP.value, name),
    )
    return inserted_id(cursor)


async def set_state(db: aiosqlite.Connection, driver_profile_id: int, state: DriverState) -> None:
    """Set a driver's state. Whether they may move to it is `driver_service.write_transition`'s to judge, which
    alone calls this."""
    await db.execute(
        "UPDATE driver_profiles SET current_state = ? WHERE id = ?",
        (state.value, driver_profile_id),
    )


async def set_nationality(
    db: aiosqlite.Connection, driver_profile_id: int, nationality: str | None
) -> None:
    """Set a driver's nationality, None clearing it."""
    await db.execute(
        "UPDATE driver_profiles SET nationality = ? WHERE id = ?", (nationality, driver_profile_id)
    )


async def set_former_driver(
    db: aiosqlite.Connection, driver_profile_id: int, former: bool
) -> None:
    """Set whether a driver is a former driver, writing nothing where they hold the value already."""
    await db.execute(
        "UPDATE driver_profiles SET former_driver = ? WHERE id = ? AND former_driver != ?",
        (int(former), driver_profile_id, int(former)),
    )


async def set_current_account(
    db: aiosqlite.Connection, driver_profile_id: int, discord_user_id: str
) -> None:
    """Make an account the driver's current one. A trigger adds it to those they have held."""
    await db.execute(
        "UPDATE driver_profiles SET discord_user_id = ? WHERE id = ?",
        (discord_user_id, driver_profile_id),
    )


async def delete_drivers(db: aiosqlite.Connection, driver_profile_ids: Sequence[int]) -> None:
    """Delete the profiles of *driver_profile_ids*, and by the schema's links their accounts, their
    memberships and their places in rounds' lineups; their history, where it is kept, lets go of them."""
    marks = ",".join("?" for _ in driver_profile_ids)
    await db.execute(
        f"DELETE FROM driver_profiles WHERE id IN ({marks})", tuple(driver_profile_ids)
    )


# ── Their history ───────────────────────────────────────────────────────────────────────────────


async def record_history(
    db: aiosqlite.Connection,
    *,
    discord_user_id: str,
    driver_profile_id: int,
    season_number: int,
    division_name: str,
    division_tier: int,
    final_position: int,
    final_points: int,
    points_gap: int,
    cancelled: bool,
) -> None:
    """Record how a driver ended a division of a season; an entry already there stands. Do not relax it to a
    plain INSERT: a second set would double a driver's history."""
    await db.execute(
        """
        INSERT OR IGNORE INTO driver_history_entries
            (discord_user_id, driver_profile_id, season_number,
             division_name, division_tier, final_position, final_points,
             points_gap_to_winner, cancelled)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            discord_user_id,
            driver_profile_id,
            season_number,
            division_name,
            division_tier,
            final_position,
            final_points,
            points_gap,
            int(cancelled),
        ),
    )


async def reattach_history(
    db: aiosqlite.Connection, discord_user_id: str, driver_profile_id: int
) -> None:
    """Give a driver created by test mode the history an earlier one of the same identifier left.

    A database from before test mode kept its drivers when it ended holds history entries of
    drivers it deleted then, kept unlinked. A driver created again under the same identifier holds
    that history as their own.
    """
    await db.execute(
        "UPDATE driver_history_entries SET driver_profile_id = ? "
        "WHERE discord_user_id = ? AND driver_profile_id IS NULL",
        (driver_profile_id, discord_user_id),
    )


async def delete_history(db: aiosqlite.Connection, driver_profile_ids: Sequence[int]) -> None:
    """Delete every history entry of *driver_profile_ids*."""
    marks = ",".join("?" for _ in driver_profile_ids)
    await db.execute(
        f"DELETE FROM driver_history_entries WHERE driver_profile_id IN ({marks})",
        tuple(driver_profile_ids),
    )


# ── Two drivers merged ──────────────────────────────────────────────────────────────────────────


async def hand_over_memberships(db: aiosqlite.Connection, kept_id: int, absorbed_id: int) -> None:
    """Hand the divisions the driver *absorbed_id* took part in to the driver *kept_id*."""
    await db.execute(
        "UPDATE driver_division_memberships SET driver_profile_id = ? WHERE driver_profile_id = ?",
        (kept_id, absorbed_id),
    )


async def hand_over_history(db: aiosqlite.Connection, kept_id: int, absorbed_id: int) -> None:
    """Hand the history of the driver *absorbed_id* to the driver *kept_id*."""
    await db.execute(
        "UPDATE driver_history_entries SET driver_profile_id = ? WHERE driver_profile_id = ?",
        (kept_id, absorbed_id),
    )


async def hand_over_accounts(db: aiosqlite.Connection, kept_id: int, absorbed_id: int) -> None:
    """Hand the accounts of the driver *absorbed_id* to the driver *kept_id*."""
    await db.execute(
        "UPDATE driver_accounts SET driver_profile_id = ? WHERE driver_profile_id = ?",
        (kept_id, absorbed_id),
    )


async def fill_nationality(db: aiosqlite.Connection, kept_id: int, absorbed_id: int) -> None:
    """Give the driver *kept_id* the nationality of the driver *absorbed_id*, where they hold none."""
    await db.execute(
        "UPDATE driver_profiles SET nationality = "
        "(SELECT nationality FROM driver_profiles WHERE id = ?) "
        "WHERE id = ? AND nationality IS NULL",
        (absorbed_id, kept_id),
    )
