"""Every write to the change queue's own records: the changes asked for (`queued_changes`) and their jobs
(`queued_change_steps`).

What is written, and when, is the queue's to decide (`ChangeQueue`), as is the save it goes in. Where a write
says whether it was made, there may be no row left to take it: a pack or a factory reset removes a change
under the worker.
"""
from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any

import aiosqlite

from leaguebot.framework.db.database import inserted_id
from leaguebot.framework.models.change import ChangeOrigin

# ── Asked for ───────────────────────────────────────────────────────────────────────────────────


async def insert_change(
    db: aiosqlite.Connection,
    *,
    kind: str,
    dedup_key: str,
    payload: Mapping[str, Any],
    origin: ChangeOrigin,
    actor_id: int | None,
    actor_name: str | None,
    actor_display: str | None,
    what: str,
    lane: str,
) -> int:
    """Queue a change, with no job yet (`insert_job`); its id."""
    cursor = await db.execute(
        "INSERT INTO queued_changes (kind, dedup_key, payload, origin, actor_id, "
        "actor_name, actor_display, what, lane) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            kind, dedup_key, json.dumps(payload), origin.value, actor_id, actor_name, actor_display,
            what, lane,
        ),
    )
    return inserted_id(cursor)


async def insert_job(
    db: aiosqlite.Connection, change_id: int, position: int, name: str, payload: Mapping[str, Any]
) -> int:
    """Give a change the job *name* at *position*; its number."""
    cursor = await db.execute(
        "INSERT INTO queued_change_steps (change_id, position, name, payload) "
        "VALUES (?, ?, ?, ?)",
        (change_id, position, name, json.dumps(payload)),
    )
    return inserted_id(cursor)


async def make_room(
    db: aiosqlite.Connection, change_id: int, positions: Sequence[int], places: int
) -> None:
    """Move the jobs of a change at *positions* on by *places*. They are given from the last to the first and
    moved one at a time, since a primary key is checked as each row is updated and not once all are."""
    for position in positions:
        await db.execute(
            "UPDATE queued_change_steps SET position = position + ? "
            "WHERE change_id = ? AND position = ?",
            (places, change_id, position),
        )


async def record_acknowledged(db: aiosqlite.Connection, change_id: int, *, at: datetime) -> None:
    """Record that the member who asked for a change was told so, at *at*."""
    await db.execute(
        "UPDATE queued_changes SET acknowledged_at = ? WHERE id = ?", (at.isoformat(), change_id)
    )
