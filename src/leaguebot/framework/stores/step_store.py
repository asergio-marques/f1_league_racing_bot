"""Every write to the timed steps (`timed_steps`), one row for each moment reached. Each write is
made on the caller's connection, inside the caller's transaction, and none commits. The store
imports no service.
"""
from __future__ import annotations

from datetime import datetime

import aiosqlite

from leaguebot.framework.models.posts import StepMark, StepState


async def of_kind(db: aiosqlite.Connection, kind: str) -> list[StepMark]:
    """Every moment reached of *kind*, each subject's in the order due."""
    cursor = await db.execute(
        "SELECT kind, subject, due_at, state FROM timed_steps WHERE kind = ? "
        "ORDER BY subject, due_at", (kind,))
    return [
        StepMark(
            kind=row["kind"], subject=row["subject"],
            due_at=datetime.fromisoformat(row["due_at"]), state=StepState(row["state"]))
        for row in await cursor.fetchall()
    ]


async def clear(db: aiosqlite.Connection) -> None:
    """Delete every moment reached."""
    await db.execute("DELETE FROM timed_steps")
