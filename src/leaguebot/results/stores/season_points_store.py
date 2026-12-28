"""Every write to the points a season scores on: the configurations attached to it (`season_points_links`), and its
own copy of what each pays (`season_points_entries`, `season_points_fl`), taken as it is first confirmed.

A link is a bare name, and nothing ties it to the configuration, so whoever removes a configuration says which
seasons lose it. The copy is replaced only by an approved amendment, from the working copy
`points_amendment_store` writes.
"""
from __future__ import annotations

from collections.abc import Sequence

import aiosqlite

# ── The configurations attached ─────────────────────────────────────────────────────────────────


async def attach(db: aiosqlite.Connection, season_id: int, config_name: str) -> bool:
    """Attach a configuration to a season; False where the season holds it already."""
    cursor = await db.execute(
        "INSERT OR IGNORE INTO season_points_links (season_id, config_name) VALUES (?, ?)",
        (season_id, config_name),
    )
    return cursor.rowcount != 0


async def detach(db: aiosqlite.Connection, season_id: int, config_name: str) -> bool:
    """Detach a configuration from a season; False where the season did not hold it."""
    cursor = await db.execute(
        "DELETE FROM season_points_links WHERE season_id = ? AND config_name = ?",
        (season_id, config_name),
    )
    return cursor.rowcount != 0


async def detach_from(
    db: aiosqlite.Connection, season_ids: Sequence[int], config_name: str
) -> None:
    """Detach a configuration from each of *season_ids*, and from no other season that holds it."""
    marks = ", ".join("?" for _ in season_ids)
    await db.execute(
        "DELETE FROM season_points_links "  # noqa: S608 -- marks are placeholders only
        f"WHERE config_name = ? AND season_id IN ({marks})",
        (config_name, *season_ids),
    )


# ── The season's own copy ───────────────────────────────────────────────────────────────────────


async def copy_config(
    db: aiosqlite.Connection, season_id: int, config_name: str, config_id: int
) -> None:
    """Copy onto a season what the league's configuration *config_id* pays, as it stands now."""
    await db.execute(
        """
        INSERT OR REPLACE INTO season_points_entries
            (season_id, config_name, session_type, position, points)
        SELECT ?, ?, session_type, position, points
        FROM points_config_entries WHERE config_id = ?
        """,
        (season_id, config_name, config_id),
    )
    await db.execute(
        """
        INSERT OR REPLACE INTO season_points_fl
            (season_id, config_name, session_type, fl_points, fl_position_limit)
        SELECT ?, ?, session_type, fl_points, fl_position_limit
        FROM points_config_fl WHERE config_id = ?
        """,
        (season_id, config_name, config_id),
    )


async def take_working_copy(db: aiosqlite.Connection, season_id: int) -> None:
    """Replace a season's points with its amendment's working copy, whole. The caller has judged the working
    copy first: an empty one would leave the season paying nothing."""
    await db.execute("DELETE FROM season_points_entries WHERE season_id = ?", (season_id,))
    await db.execute(
        "INSERT INTO season_points_entries (season_id, config_name, session_type, position, points) "
        "SELECT season_id, config_name, session_type, position, points "
        "FROM season_modification_entries WHERE season_id = ?",
        (season_id,),
    )
    await db.execute("DELETE FROM season_points_fl WHERE season_id = ?", (season_id,))
    await db.execute(
        "INSERT INTO season_points_fl (season_id, config_name, session_type, fl_points, "
        "fl_position_limit) SELECT season_id, config_name, session_type, fl_points, "
        "fl_position_limit FROM season_modification_fl WHERE season_id = ?",
        (season_id,),
    )


async def delete_season(db: aiosqlite.Connection, season_id: int) -> None:
    """Delete a season's own copy of its points and its links."""
    await db.execute("DELETE FROM season_points_fl WHERE season_id = ?", (season_id,))
    await db.execute("DELETE FROM season_points_entries WHERE season_id = ?", (season_id,))
    await db.execute("DELETE FROM season_points_links WHERE season_id = ?", (season_id,))
