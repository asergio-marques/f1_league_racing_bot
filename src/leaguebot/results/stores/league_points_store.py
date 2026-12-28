"""Every write to the league's points configurations: each one's name (`points_config_store`), what each position of
a session pays in it (`points_config_entries`), and a race session's fastest-lap bonus (`points_config_fl`).

Named for what it holds, the first of its tables being called a store already. What a season copies of a
configuration is `season_points_store`'s.
"""
from __future__ import annotations

import aiosqlite

from leaguebot.results.models.points_config import SessionType


async def insert_config(db: aiosqlite.Connection, config_name: str) -> None:
    """Add a configuration of that name, paying nothing yet. A name already taken raises
    `aiosqlite.IntegrityError`."""
    await db.execute(
        "INSERT INTO points_config_store (config_name) VALUES (?)",
        (config_name,),
    )


async def delete_config(db: aiosqlite.Connection, config_id: int) -> None:
    """Delete a configuration; its points and its fastest-lap bonuses go with it by cascade. A season's link to it
    is a bare name, and does not."""
    await db.execute("DELETE FROM points_config_store WHERE id = ?", (config_id,))


async def set_points(
    db: aiosqlite.Connection, config_id: int, session_type: SessionType, position: int, points: int
) -> None:
    """Set what one position of a session pays."""
    await db.execute(
        """
        INSERT INTO points_config_entries (config_id, session_type, position, points)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(config_id, session_type, position)
        DO UPDATE SET points = excluded.points
        """,
        (config_id, session_type.value, position, points),
    )


async def set_fastest_lap(
    db: aiosqlite.Connection, config_id: int, session_type: SessionType, points: int,
    position_limit: int | None,
) -> None:
    """Set a race session's fastest-lap bonus and its position limit, both together: a caller keeping one hands
    it back as it stands."""
    await db.execute(
        """
        INSERT INTO points_config_fl (config_id, session_type, fl_points, fl_position_limit)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(config_id, session_type)
        DO UPDATE SET fl_points = excluded.fl_points,
                      fl_position_limit = excluded.fl_position_limit
        """,
        (config_id, session_type.value, points, position_limit),
    )
