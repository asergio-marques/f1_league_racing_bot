"""Every write to the stop notices (`stop_notices`), one row for each problem the log channel is told
of: which notice it is, where it stands, what it says and whether it mentioned the admins. A
notice is named for what it is of (`job_notice`, `queue_notice`, `edits_notice`). A queue's and a
channel's rows go once no job of theirs is stopped; a job's outlives its stop, and is deleted where
its tries start afresh.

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
    """The name of the notice of the job *job_id* alone."""
    return f"job:{job_id}"


def queue_notice(queue: str) -> str:
    """The name of the notice of the stuck post of the queue *queue*."""
    return f"queue:{queue}"


def edits_notice(channel_id: int) -> str:
    """The name of the notice of the failed edits of the channel *channel_id*."""
    return f"edits:{channel_id}"


async def record(
    db: aiosqlite.Connection, name: str, *, channel_id: int, message_id: int, words: str,
    mentioned: bool, link: str | None,
) -> None:
    """Record the notice *name* as the message *message_id* of *channel_id*, saying *words*, and
    whether it *mentioned* the league admins."""
    await db.execute(
        "INSERT OR REPLACE INTO stop_notices "
        "(name, channel_id, message_id, words, mentioned, link) VALUES (?, ?, ?, ?, ?, ?)",
        (name, channel_id, message_id, words, int(mentioned), link),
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
