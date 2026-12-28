"""Every write to the divisions of a season (`divisions`): what each is, how it stands, its two channels, and
where its lineup and its calendar are posted. Its forecast channel is weather's column.
"""
from __future__ import annotations

import json
from collections.abc import Sequence

import aiosqlite

from leaguebot.framework.db.database import inserted_id


async def insert_division(
    db: aiosqlite.Connection, season_id: int, *, name: str, role_id: int, tier: int
) -> int:
    """Add a division, in Setup, to a season; its id."""
    cursor = await db.execute(
        "INSERT INTO divisions (season_id, name, mention_role_id, tier) VALUES (?, ?, ?, ?)",
        (season_id, name, role_id, tier),
    )
    return inserted_id(cursor)


async def rename(db: aiosqlite.Connection, division_id: int, name: str) -> None:
    """Give a division another name."""
    await db.execute("UPDATE divisions SET name = ? WHERE id = ?", (name, division_id))


async def amend(
    db: aiosqlite.Connection, division_id: int, *, name: str, tier: int, role_id: int
) -> None:
    """Set a division's name, tier and role together."""
    await db.execute(
        "UPDATE divisions SET name = ?, tier = ?, mention_role_id = ? WHERE id = ?",
        (name, tier, role_id, division_id),
    )


async def set_lineup_channel(
    db: aiosqlite.Connection, division_id: int, channel_id: int | None
) -> None:
    """Set the channel a division's lineup is posted in."""
    await db.execute(
        "UPDATE divisions SET lineup_channel_id = ? WHERE id = ?", (channel_id, division_id)
    )


async def set_calendar_channel(
    db: aiosqlite.Connection, division_id: int, channel_id: int | None
) -> None:
    """Set the channel a division's calendar is posted in."""
    await db.execute(
        "UPDATE divisions SET calendar_channel_id = ? WHERE id = ?", (channel_id, division_id)
    )


async def record_lineup(
    db: aiosqlite.Connection, division_id: int, message_id: int, channel_id: int | None
) -> None:
    """Record where a division's lineup stands."""
    await db.execute(
        "UPDATE divisions SET lineup_message_id = ?, lineup_message_channel_id = ? WHERE id = ?",
        (message_id, channel_id, division_id),
    )


async def record_calendar(
    db: aiosqlite.Connection, division_id: int, message_ids: Sequence[int], channel_id: int | None
) -> None:
    """Record where a division's calendar stands, every message of it."""
    await db.execute(
        "UPDATE divisions SET calendar_message_ids = ?, calendar_message_channel_id = ? "
        "WHERE id = ?",
        (json.dumps(list(message_ids)), channel_id, division_id),
    )


async def forget_posts(db: aiosqlite.Connection) -> None:
    """Forget every division's lineup and calendar message, as the bot leaves the server."""
    await db.execute(
        "UPDATE divisions SET lineup_message_id = NULL, calendar_message_ids = NULL"
    )


async def activate_season(db: aiosqlite.Connection, season_id: int) -> None:
    """Make active every division of a season still in Setup: one called off meanwhile is left alone."""
    await db.execute(
        "UPDATE divisions SET status = 'ACTIVE' WHERE season_id = ? AND status = 'SETUP'",
        (season_id,),
    )


async def finish(db: aiosqlite.Connection, division_id: int) -> bool:
    """Mark a division finished where it is active; whether it moved."""
    cursor = await db.execute(
        "UPDATE divisions SET status = 'FINISHED' WHERE id = ? AND status = 'ACTIVE'",
        (division_id,),
    )
    return cursor.rowcount > 0


async def cancel(db: aiosqlite.Connection, division_id: int) -> None:
    """Mark a division cancelled, however it stood."""
    await db.execute("UPDATE divisions SET status = 'CANCELLED' WHERE id = ?", (division_id,))


async def delete_division(db: aiosqlite.Connection, division_id: int) -> None:
    """Delete a division's own row, everything that points at it having gone."""
    await db.execute("DELETE FROM divisions WHERE id = ?", (division_id,))


async def delete_season(db: aiosqlite.Connection, season_id: int) -> None:
    """Delete the rows of every division of a season, everything that points at them having gone."""
    await db.execute("DELETE FROM divisions WHERE season_id = ?", (season_id,))
