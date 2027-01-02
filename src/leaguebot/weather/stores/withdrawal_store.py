"""Every write to `forecast_withdrawals`, what a round's latest amendment changed, and the read of it.
Each write is made on the caller's connection, inside the caller's transaction, and none commits.
"""
from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import datetime
from typing import Any

import aiosqlite

from leaguebot.weather.models.forecast import Withdrawal


async def record(
    db: aiosqlite.Connection, round_id: int, changes: Sequence[Sequence[Any]], *, at: datetime
) -> None:
    """Record that the round's amendment, saved *at*, changed *changes* and owes a new notice."""
    await db.execute(
        "INSERT INTO forecast_withdrawals (round_id, notice, changes, draw_mark, amended_at) "
        "VALUES (?, 1, ?, (SELECT COALESCE(MAX(id), 0) FROM phase_results WHERE round_id = ?), ?) "
        "ON CONFLICT(round_id) DO UPDATE SET notice = notice + 1, changes = excluded.changes, "
        "draw_mark = excluded.draw_mark, amended_at = excluded.amended_at",
        (round_id, json.dumps([list(each) for each in changes]), round_id, at.isoformat()),
    )


async def of_rounds(db: aiosqlite.Connection, round_ids: Sequence[int]) -> dict[int, Withdrawal]:
    """The withdrawal of each of *round_ids* that has one, by round."""
    marks = ",".join("?" * len(round_ids))
    cursor = await db.execute(
        "SELECT round_id, notice, changes, draw_mark, amended_at FROM forecast_withdrawals "
        f"WHERE round_id IN ({marks})",  # noqa: S608
        tuple(round_ids),
    )
    return {
        int(row["round_id"]): Withdrawal(
            notice=int(row["notice"]), changes=json.loads(row["changes"]),
            draw_mark=int(row["draw_mark"]),
            amended_at=datetime.fromisoformat(row["amended_at"]),
        )
        for row in await cursor.fetchall()
    }


async def delete_of(db: aiosqlite.Connection, round_ids: Sequence[int]) -> None:
    """Delete the withdrawals of *round_ids*."""
    marks = ",".join("?" * len(round_ids))
    await db.execute(
        f"DELETE FROM forecast_withdrawals WHERE round_id IN ({marks})",  # noqa: S608
        tuple(round_ids),
    )


async def clear(db: aiosqlite.Connection) -> None:
    """Delete every withdrawal."""
    await db.execute("DELETE FROM forecast_withdrawals")
