"""Every write to the amendment of a season's points: whether amendment mode is on and its working copy differs
(`season_amendment_state`), and the working copy itself (`season_modification_entries`, `season_modification_fl`).

What an approval makes of the working copy, the season's own points, is `season_points_store`'s.
"""
from __future__ import annotations

import aiosqlite

# ── The mode ────────────────────────────────────────────────────────────────────────────────────


async def begin(db: aiosqlite.Connection, season_id: int) -> None:
    """Switch amendment mode on for a season, with nothing staged. The working copy is `refill`'s."""
    await db.execute(
        "INSERT OR REPLACE INTO season_amendment_state "
        "(season_id, amendment_active, modified_flag) VALUES (?, 1, 0)",
        (season_id,),
    )


async def end(db: aiosqlite.Connection, season_id: int) -> None:
    """Switch amendment mode off for a season and empty its working copy, whether the mode was turned off or its
    changes approved. An approval has the season take the working copy first."""
    await _empty(db, season_id)
    await db.execute(
        "UPDATE season_amendment_state SET amendment_active = 0, modified_flag = 0 "
        "WHERE season_id = ?",
        (season_id,),
    )


async def set_modified(db: aiosqlite.Connection, season_id: int, modified: bool) -> None:
    """Set whether a season's working copy has changes staged."""
    await db.execute(
        "UPDATE season_amendment_state SET modified_flag = ? WHERE season_id = ?",
        (int(modified), season_id),
    )


# ── The working copy ────────────────────────────────────────────────────────────────────────────


async def _empty(db: aiosqlite.Connection, season_id: int) -> None:
    await db.execute("DELETE FROM season_modification_entries WHERE season_id = ?", (season_id,))
    await db.execute("DELETE FROM season_modification_fl WHERE season_id = ?", (season_id,))


async def refill(db: aiosqlite.Connection, season_id: int) -> None:
    """Empty a season's working copy and fill it from the points the season scores on."""
    await _empty(db, season_id)
    await db.execute(
        """
        INSERT INTO season_modification_entries (season_id, config_name, session_type, position, points)
        SELECT season_id, config_name, session_type, position, points
        FROM season_points_entries WHERE season_id = ?
        """,
        (season_id,),
    )
    await db.execute(
        """
        INSERT INTO season_modification_fl (season_id, config_name, session_type, fl_points, fl_position_limit)
        SELECT season_id, config_name, session_type, fl_points, fl_position_limit
        FROM season_points_fl WHERE season_id = ?
        """,
        (season_id,),
    )


async def stage_points(
    db: aiosqlite.Connection, season_id: int, config_name: str, session_type: str, position: int,
    points: int,
) -> None:
    """Stage what one position of a session pays."""
    await db.execute(
        "INSERT OR REPLACE INTO season_modification_entries "
        "(season_id, config_name, session_type, position, points) VALUES (?, ?, ?, ?, ?)",
        (season_id, config_name, session_type, position, points),
    )


async def stage_fastest_lap(
    db: aiosqlite.Connection, season_id: int, config_name: str, session_type: str, points: int,
    position_limit: int | None,
) -> None:
    """Stage a race session's fastest-lap bonus and its position limit, both together: a caller keeping one hands
    it back as it stands."""
    await db.execute(
        """
        INSERT INTO season_modification_fl (season_id, config_name, session_type, fl_points, fl_position_limit)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT (season_id, config_name, session_type)
        DO UPDATE SET fl_points = excluded.fl_points, fl_position_limit = excluded.fl_position_limit
        """,
        (season_id, config_name, session_type, points, position_limit),
    )


async def delete_season(db: aiosqlite.Connection, season_id: int) -> None:
    """Delete a season's amendment mode and its working copy."""
    await db.execute("DELETE FROM season_modification_fl WHERE season_id = ?", (season_id,))
    await db.execute("DELETE FROM season_modification_entries WHERE season_id = ?", (season_id,))
    await db.execute("DELETE FROM season_amendment_state WHERE season_id = ?", (season_id,))
