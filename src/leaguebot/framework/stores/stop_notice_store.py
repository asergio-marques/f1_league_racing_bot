"""Every write to the stop notices (`stop_notices`), one row for each problem the log channel is told
of: which notice it is, where it stands and what it says. A notice
is named for what it is of (`job_notice`). Its row outlives the stop, as the record of where the
notice stood; it is deleted where the job's tries start afresh.

Each write is made on the caller's connection, inside the caller's transaction, and none commits. The
change queue reads the rows itself (`queue_order`, `stop_notice`), as does `queue_records`, through
which a restore and a pack empty the table. The store imports no service.
"""
from __future__ import annotations

import sqlite3

import aiosqlite

#: Every notice, forgotten: by a pack, and from a restored database, whose jobs are gone.
_CLEAR = "DELETE FROM stop_notices"


def job_notice(job_id: int) -> str:
    """The name of the notice of the job *job_id*."""
    return f"job:{job_id}"


async def record(
    db: aiosqlite.Connection, name: str, *, channel_id: int, message_id: int, words: str
) -> None:
    """Record the notice *name* as the message *message_id* of *channel_id*, saying *words*."""
    await db.execute(
        "INSERT OR REPLACE INTO stop_notices (name, channel_id, message_id, words) "
        "VALUES (?, ?, ?, ?)",
        (name, channel_id, message_id, words),
    )


async def forget(db: aiosqlite.Connection, name: str) -> None:
    """Delete the notice *name*, where there is one."""
    await db.execute("DELETE FROM stop_notices WHERE name = ?", (name,))


async def clear(db: aiosqlite.Connection) -> None:
    """Delete every notice."""
    await db.execute(_CLEAR)


def clear_sync(db: sqlite3.Connection) -> None:
    """Delete every notice from a database about to take the live one's place."""
    db.execute(_CLEAR)
