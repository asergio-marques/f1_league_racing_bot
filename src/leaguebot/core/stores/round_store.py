"""Every write to the rounds of a division (`rounds`) and to their sessions (`sessions`). The columns weather
keeps on both, and attendance on `rounds`, are their own stores'.
"""
from __future__ import annotations

from collections.abc import Collection, Sequence
from datetime import datetime

import aiosqlite

from leaguebot.core.models.round import RoundFormat, RoundStatus, stored_scheduled_at
from leaguebot.core.models.session import SessionType
from leaguebot.framework.db.database import inserted_id

# ── What a round is ─────────────────────────────────────────────────────────────────────────────


async def insert_round(
    db: aiosqlite.Connection,
    division_id: int,
    *,
    fmt: RoundFormat,
    track_name: str | None,
    scheduled_at: datetime,
    number: int = 0,
) -> int:
    """Add a round to a division; its id. It holds the number 0 where none is given, until its division is
    renumbered."""
    cursor = await db.execute(
        "INSERT INTO rounds (division_id, round_number, format, track_name, scheduled_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (division_id, number, fmt.value, track_name, stored_scheduled_at(scheduled_at)),
    )
    return inserted_id(cursor)


async def amend(
    db: aiosqlite.Connection,
    round_id: int,
    *,
    fmt: RoundFormat,
    track_name: str | None,
    scheduled_at: datetime,
) -> None:
    """Set a round's format, track and moment together."""
    await db.execute(
        "UPDATE rounds SET format = ?, track_name = ?, scheduled_at = ? WHERE id = ?",
        (fmt.value, track_name, stored_scheduled_at(scheduled_at), round_id),
    )


async def set_field(
    db: aiosqlite.Connection, round_id: int, field: str, value: str | None
) -> None:
    """Set one of a round's format, track and moment, *value* being what its column holds. Each has a
    statement naming its column, so that nothing is spliced in."""
    if field == "track_name":
        await db.execute("UPDATE rounds SET track_name = ? WHERE id = ?", (value, round_id))
    elif field == "format":
        await db.execute("UPDATE rounds SET format = ? WHERE id = ?", (value, round_id))
    elif field == "scheduled_at":
        await db.execute("UPDATE rounds SET scheduled_at = ? WHERE id = ?", (value, round_id))
    else:
        raise ValueError(f"Field {field!r} is not amendable")


async def set_number(db: aiosqlite.Connection, round_id: int, number: int) -> None:
    """Set a round's number in its division."""
    await db.execute("UPDATE rounds SET round_number = ? WHERE id = ?", (number, round_id))


async def record_lineup_moment(db: aiosqlite.Connection, round_id: int) -> None:
    """Note that a round's lineup was recorded for the start it is now scheduled at, so that a new start can
    be told from it."""
    await db.execute(
        "UPDATE rounds SET lineup_recorded_for = scheduled_at WHERE id = ?", (round_id,)
    )


async def delete_rounds(db: aiosqlite.Connection, round_ids: Sequence[int]) -> None:
    """Delete rounds' own rows, everything that points at them having gone."""
    marks = ",".join("?" * len(round_ids))
    await db.execute(f"DELETE FROM rounds WHERE id IN ({marks})", tuple(round_ids))


async def delete_divisions(db: aiosqlite.Connection, division_ids: Sequence[int]) -> None:
    """Delete the rows of every round of *division_ids*, everything that points at them having gone."""
    marks = ",".join("?" * len(division_ids))
    await db.execute(f"DELETE FROM rounds WHERE division_id IN ({marks})", tuple(division_ids))


# ── How it stands ───────────────────────────────────────────────────────────────────────────────


async def set_status(
    db: aiosqlite.Connection,
    round_id: int,
    status: RoundStatus,
    *,
    only_from: Collection[str] | None,
) -> bool:
    """Set how a round stands, where it stands in one of *only_from*; whether it moved. None writes however it
    stands, for a caller that has just read it on *db*: a caller that has not names the states, as a settled
    round must never be opened again."""
    if only_from is None:
        cursor = await db.execute(
            "UPDATE rounds SET status = ? WHERE id = ?", (status.value, round_id)
        )
        return cursor.rowcount > 0
    states = sorted(only_from)
    cursor = await db.execute(
        "UPDATE rounds SET status = ? WHERE id = ? "
        f"AND status IN ({', '.join('?' for _ in states)})",
        (status.value, round_id, *states),
    )
    return cursor.rowcount > 0


async def end_not_held(db: aiosqlite.Connection, round_id: int) -> bool:
    """End a round as not held, where it awaits its results or its report verdicts; whether it moved. This is
    the only write of `not_held`, which tells such a round from one called off."""
    cursor = await db.execute(
        "UPDATE rounds SET status = 'CANCELLED', not_held = 1 WHERE id = ? "
        "AND status IN ('AWAITING_RESULTS', 'AWAITING_REPORT_VERDICTS')",
        (round_id,),
    )
    return cursor.rowcount > 0


# ── Its sessions ────────────────────────────────────────────────────────────────────────────────


async def insert_session(
    db: aiosqlite.Connection, round_id: int, session_type: SessionType
) -> int:
    """Give a round a session; its id."""
    cursor = await db.execute(
        "INSERT INTO sessions (round_id, session_type) VALUES (?, ?)",
        (round_id, session_type.value),
    )
    return inserted_id(cursor)


async def delete_sessions(db: aiosqlite.Connection, round_ids: Sequence[int]) -> None:
    """Delete every session of *round_ids*, with what weather keeps on each."""
    marks = ",".join("?" * len(round_ids))
    await db.execute(f"DELETE FROM sessions WHERE round_id IN ({marks})", tuple(round_ids))
