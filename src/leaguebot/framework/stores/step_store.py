"""Every write to the timed steps (`timed_steps`), one row for each moment reached. Each write is
made on the caller's connection, inside the caller's transaction, and none commits. The store
imports no service.
"""
from __future__ import annotations

from collections.abc import Collection, Iterable
from datetime import datetime

import aiosqlite

from leaguebot.framework.models.posts import StepMark, StepState


def _marks(rows: Iterable[aiosqlite.Row]) -> list[StepMark]:
    return [
        StepMark(
            kind=row["kind"], subject=row["subject"],
            due_at=datetime.fromisoformat(row["due_at"]), state=StepState(row["state"]))
        for row in rows
    ]


async def of_kind(db: aiosqlite.Connection, kind: str) -> list[StepMark]:
    """Every moment reached of *kind*, each subject's in the order due."""
    cursor = await db.execute(
        "SELECT kind, subject, due_at, state FROM timed_steps WHERE kind = ? "
        "ORDER BY subject, due_at", (kind,))
    return _marks(await cursor.fetchall())


async def reached(db: aiosqlite.Connection) -> list[StepMark]:
    """Every moment reached and not yet dealt with, in the order due."""
    cursor = await db.execute(
        "SELECT kind, subject, due_at, state FROM timed_steps WHERE state = ? "
        "ORDER BY kind, subject", (StepState.REACHED.value,))
    return sorted(_marks(await cursor.fetchall()), key=lambda mark: mark.due_at)


async def state_of(
    db: aiosqlite.Connection, kind: str, subject: str, due_at: datetime
) -> StepState | None:
    """What became of the moment *due_at*; None where it is not marked."""
    cursor = await db.execute(
        "SELECT state FROM timed_steps WHERE kind = ? AND subject = ? AND due_at = ?",
        (kind, subject, due_at.isoformat()))
    row = await cursor.fetchone()
    return None if row is None else StepState(row["state"])


async def record(
    db: aiosqlite.Connection, kind: str, subject: str, due_at: datetime, state: StepState
) -> None:
    """Mark the moment *due_at* as reached, in *state*."""
    await db.execute(
        "INSERT INTO timed_steps (kind, subject, due_at, state) VALUES (?, ?, ?, ?)",
        (kind, subject, due_at.isoformat(), state.value))


async def set_state(
    db: aiosqlite.Connection, kind: str, subject: str, due_at: datetime, state: StepState
) -> None:
    """Record the moment *due_at* as in *state*."""
    await db.execute(
        "UPDATE timed_steps SET state = ? WHERE kind = ? AND subject = ? AND due_at = ?",
        (state.value, kind, subject, due_at.isoformat()))


async def forget(
    db: aiosqlite.Connection, kind: str, subject: str, due_at: datetime
) -> None:
    """Forget the mark of the moment *due_at*."""
    await db.execute(
        "DELETE FROM timed_steps WHERE kind = ? AND subject = ? AND due_at = ?",
        (kind, subject, due_at.isoformat()))


async def forget_discarded(db: aiosqlite.Connection, subjects: Collection[str]) -> None:
    """Forget the marks of the discarded moments of *subjects*, which then fall due again."""
    await db.executemany(
        "DELETE FROM timed_steps WHERE subject = ? AND state = ?",
        [(subject, StepState.DISCARDED.value) for subject in subjects])


async def forget_discarded_of(db: aiosqlite.Connection, kind: str) -> None:
    """Forget the marks of the discarded moments of *kind*, which then fall due again."""
    await db.execute(
        "DELETE FROM timed_steps WHERE kind = ? AND state = ?", (kind, StepState.DISCARDED.value))


async def forget_subjects(db: aiosqlite.Connection, subjects: Collection[str]) -> None:
    """Forget every mark of *subjects*."""
    await db.executemany(
        "DELETE FROM timed_steps WHERE subject = ?", [(subject,) for subject in subjects])


async def clear(db: aiosqlite.Connection) -> None:
    """Delete every moment reached."""
    await db.execute("DELETE FROM timed_steps")
