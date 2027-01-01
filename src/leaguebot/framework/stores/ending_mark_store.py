"""Every write to the marks of what is being ended (`ending_marks`), one row for each name, with the
words a save about it is refused with (#1206). A mark is made with the change that begins an ending
and lifted by `queue_records.clear_ending`; a pack and a restore clear the table, so that no mark
outlives the job that would lift it. The framework reads no meaning into a name [ARC-LAY-006].

Each write is made on the caller's connection, inside the caller's transaction, and none commits.
The store imports no service.
"""
from __future__ import annotations

import sqlite3

import aiosqlite

#: Every mark, forgotten: by a pack, and from a restored database, whose jobs are gone.
_CLEAR = "DELETE FROM ending_marks"


async def record(db: aiosqlite.Connection, name: str, words: str) -> None:
    """Mark *name* as being ended, a save about it to be refused with *words*."""
    await db.execute(
        "INSERT OR REPLACE INTO ending_marks (name, words) VALUES (?, ?)", (name, words)
    )


async def words_of(db: aiosqlite.Connection, name: str) -> str | None:
    """The words a save about *name* is refused with, or None where it is not marked."""
    cursor = await db.execute("SELECT words FROM ending_marks WHERE name = ?", (name,))
    row = await cursor.fetchone()
    return None if row is None else str(row["words"])


async def forget(db: aiosqlite.Connection, name: str) -> None:
    """Lift the mark of *name*, where there is one."""
    await db.execute("DELETE FROM ending_marks WHERE name = ?", (name,))


async def clear(db: aiosqlite.Connection) -> None:
    """Delete every mark."""
    await db.execute(_CLEAR)


def clear_sync(db: sqlite3.Connection) -> None:
    """Delete every mark from a database about to take the live one's place."""
    db.execute(_CLEAR)
