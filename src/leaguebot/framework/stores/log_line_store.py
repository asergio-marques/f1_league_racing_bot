"""Every write to the log channel's lines waiting to be delivered (`pending_messages`). A row with an empty
``failure_reason`` was never tried (`retry_service`).
"""
from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from datetime import datetime
from typing import Any

import aiosqlite

from leaguebot.framework.db.database import inserted_id

_CLEAR = "DELETE FROM pending_messages"


async def keep_line(
    db: aiosqlite.Connection, channel_id: int | None, content: str, *, failure_reason: str = "", now: datetime
) -> int:
    """Keep a line bound for *channel_id*, queued at *now*, until it is delivered; its id. *failure_reason* is
    why it could not be posted, left out for a line not tried yet."""
    cursor = await db.execute(
        "INSERT INTO pending_messages "
        "(channel_id, content, failure_reason, enqueued_at, retry_count, last_attempted_at) "
        "VALUES (?, ?, ?, ?, 0, NULL)",
        (channel_id, content, failure_reason, now.isoformat()),
    )
    return inserted_id(cursor)


async def forget_line(db: aiosqlite.Connection, line_id: int) -> None:
    """Forget a line, delivered."""
    await db.execute("DELETE FROM pending_messages WHERE id = ?", (line_id,))


async def record_failed_try(
    db: aiosqlite.Connection, line_id: int, *, reason: str | None, now: datetime
) -> None:
    """Count a try of a line that failed at *now*. *reason* replaces the one the row holds, None keeping
    it."""
    await db.execute(
        """
        UPDATE pending_messages
           SET retry_count = retry_count + 1,
               last_attempted_at = ?,
               failure_reason = COALESCE(?, failure_reason)
         WHERE id = ?
        """,
        (now.isoformat(), reason, line_id),
    )


async def clear_lines(db: aiosqlite.Connection) -> int:
    """Forget every line; how many there were."""
    return (await db.execute(_CLEAR)).rowcount


def clear_lines_sync(db: sqlite3.Connection) -> None:
    """`clear_lines`, for a database being put in place before the bot has started."""
    db.execute(_CLEAR)


def restore_lines_sync(db: sqlite3.Connection, rows: Sequence[tuple[Any, ...]]) -> None:
    """Put back *rows*, whole rows in the order of the columns below, in a database being put in place before
    the bot has started."""
    db.executemany(
        "INSERT INTO pending_messages (id, channel_id, content, failure_reason, enqueued_at, "
        "retry_count, last_attempted_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        rows,
    )
