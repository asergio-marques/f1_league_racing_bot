"""Every write to the pardons drivers were granted (`attendance_pardons`), each hanging from a driver's
attendance row for a round, and going with it.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import aiosqlite

#: The columns of a pardon: the only names `restore_pardon` writes.
PARDON_COLUMNS = frozenset({
    "id", "attendance_id", "pardon_type", "justification", "granted_by", "granted_at",
})


async def grant_pardon(
    db: aiosqlite.Connection,
    attendance_id: int,
    pardon_type: str,
    justification: str,
    *,
    granted_by: int,
    granted_at: str,
) -> None:
    """Grant a pardon on an attendance row; one of the same kind already there stands as it is."""
    await db.execute(
        "INSERT OR IGNORE INTO attendance_pardons "
        "(attendance_id, pardon_type, justification, granted_by, granted_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (attendance_id, pardon_type, justification, granted_by, granted_at),
    )


async def restore_pardon(db: aiosqlite.Connection, pardon: Mapping[str, Any]) -> None:
    """Put back a pardon as it stood, its id and the time it was granted included: *pardon* is its row, by
    column."""
    if not PARDON_COLUMNS.issuperset(pardon):
        raise ValueError(f"not a pardon's columns: {sorted(set(pardon) - PARDON_COLUMNS)}")
    columns = ", ".join(pardon)
    placeholders = ", ".join("?" for _ in pardon)
    await db.execute(
        f"INSERT INTO attendance_pardons ({columns}) VALUES ({placeholders})",  # noqa: S608
        list(pardon.values()),
    )


async def delete_round_pardons(db: aiosqlite.Connection, round_id: int) -> None:
    """Delete every pardon of a round."""
    await db.execute(
        "DELETE FROM attendance_pardons WHERE attendance_id IN "
        "(SELECT id FROM driver_round_attendance WHERE round_id = ?)",
        (round_id,),
    )
