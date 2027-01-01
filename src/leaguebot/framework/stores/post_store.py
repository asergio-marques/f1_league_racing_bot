"""Every write to the posts (`posts`), one row for each time a post is issued, and what is read of
them. Each write is made on the caller's connection, inside the caller's transaction, and none
commits. The store imports no service.
"""
from __future__ import annotations

import json
from datetime import datetime

import aiosqlite

from leaguebot.framework.models.posts import PostRecord, PostState


def _moment(stored: str | None) -> datetime | None:
    return None if stored is None else datetime.fromisoformat(stored)


async def of_kind(db: aiosqlite.Connection, kind: str) -> list[PostRecord]:
    """Every issue of every post of *kind*, oldest first."""
    cursor = await db.execute(
        "SELECT id, kind, subject, queue, channel_id, message_ids, facts, due_at, first_up_at, "
        "state FROM posts WHERE kind = ? ORDER BY id", (kind,))
    return [
        PostRecord(
            id=row["id"], kind=row["kind"], subject=row["subject"], queue=row["queue"],
            channel_id=row["channel_id"],
            message_ids=tuple(json.loads(row["message_ids"])),
            facts=json.loads(row["facts"]), due_at=_moment(row["due_at"]),
            first_up_at=_moment(row["first_up_at"]), state=PostState(row["state"]),
        )
        for row in await cursor.fetchall()
    ]


async def message_ids(db: aiosqlite.Connection) -> frozenset[int]:
    """The ids of every message of every post recorded, whatever its state."""
    cursor = await db.execute("SELECT message_ids FROM posts")
    return frozenset(
        int(message) for row in await cursor.fetchall() for message in json.loads(row[0]))


async def clear(db: aiosqlite.Connection) -> None:
    """Delete every post."""
    await db.execute("DELETE FROM posts")
