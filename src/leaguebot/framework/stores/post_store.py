"""Every write to the posts (`posts`), one row for each time a post is issued, and what is read of
them. Each write is made on the caller's connection, inside the caller's transaction, and none
commits. The store imports no service.
"""
from __future__ import annotations

import json
from collections.abc import Collection, Iterable, Mapping, Sequence
from datetime import datetime
from typing import Any

import aiosqlite

from leaguebot.framework.db.database import inserted_id
from leaguebot.framework.models.posts import PostRecord, PostState


def _moment(stored: str | None) -> datetime | None:
    return None if stored is None else datetime.fromisoformat(stored)


def _stored(moment: datetime | None) -> str | None:
    return None if moment is None else moment.isoformat()


_COLUMNS = (
    "id, kind, subject, queue, channel_id, message_ids, facts, due_at, first_up_at, state, "
    "in_part")


def _records(rows: Iterable[aiosqlite.Row]) -> list[PostRecord]:
    return [
        PostRecord(
            id=row["id"], kind=row["kind"], subject=row["subject"], queue=row["queue"],
            channel_id=row["channel_id"],
            message_ids=tuple(json.loads(row["message_ids"])),
            facts=json.loads(row["facts"]), due_at=_moment(row["due_at"]),
            first_up_at=_moment(row["first_up_at"]), state=PostState(row["state"]),
            in_part=bool(row["in_part"]),
        )
        for row in rows
    ]


async def of_kind(db: aiosqlite.Connection, kind: str) -> list[PostRecord]:
    """Every issue of every post of *kind*, oldest first."""
    cursor = await db.execute(
        f"SELECT {_COLUMNS} FROM posts WHERE kind = ? ORDER BY id", (kind,))
    return _records(await cursor.fetchall())


async def of_post(db: aiosqlite.Connection, kind: str, subject: str) -> list[PostRecord]:
    """Every issue of the post of *kind* for *subject*, oldest first."""
    cursor = await db.execute(
        f"SELECT {_COLUMNS} FROM posts WHERE kind = ? AND subject = ? ORDER BY id",
        (kind, subject))
    return _records(await cursor.fetchall())


async def of_subject(db: aiosqlite.Connection, subject: str) -> dict[str, list[PostRecord]]:
    """Every issue of every post of *subject*, by kind, each oldest first."""
    cursor = await db.execute(
        f"SELECT {_COLUMNS} FROM posts WHERE subject = ? ORDER BY id", (subject,))
    found: dict[str, list[PostRecord]] = {}
    for record in _records(await cursor.fetchall()):
        found.setdefault(record.kind, []).append(record)
    return found


async def standing_in(
    db: aiosqlite.Connection, channel_id: int, message_ids: Collection[int] | None
) -> list[PostRecord]:
    """The issues up, or gone in part, in *channel_id* that name any of *message_ids* (None: any
    message), oldest first."""
    cursor = await db.execute(
        f"SELECT {_COLUMNS} FROM posts WHERE channel_id = ? AND state IN (?, ?) ORDER BY id",
        (channel_id, PostState.UP.value, PostState.GONE.value))
    return [
        record for record in _records(await cursor.fetchall())
        if record.message_ids
        and (message_ids is None or not set(message_ids).isdisjoint(record.message_ids))
    ]


async def issue(
    db: aiosqlite.Connection, *, kind: str, subject: str, queue: str,
    facts: Mapping[str, Any], due_at: datetime | None, state: PostState,
    channel_id: int | None = None,
) -> int:
    """Record a new issue of a post, with no message of it yet, and give its id. *channel_id* is
    the channel a post being moved is to go to."""
    cursor = await db.execute(
        "INSERT INTO posts (kind, subject, queue, channel_id, message_ids, facts, due_at, state) "
        "VALUES (?, ?, ?, ?, '[]', ?, ?, ?)",
        (kind, subject, queue, channel_id, json.dumps(dict(facts)), _stored(due_at),
         state.value))
    return inserted_id(cursor)


async def reword(
    db: aiosqlite.Connection, post_id: int, *, queue: str, facts: Mapping[str, Any],
    due_at: datetime | None, channel_id: int | None = None,
) -> None:
    """Have the waiting issue *post_id* show *facts*, due at *due_at* in *queue*, and, where it
    is being moved, bound for *channel_id*."""
    await db.execute(
        "UPDATE posts SET queue = ?, facts = ?, due_at = ?, channel_id = ? WHERE id = ?",
        (queue, json.dumps(dict(facts)), _stored(due_at), channel_id, post_id))


async def put_up(
    db: aiosqlite.Connection, post_id: int, *, channel_id: int,
    message_ids: Sequence[int], facts: Mapping[str, Any], at: datetime,
) -> None:
    """Record the issue *post_id* as up, standing in *message_ids* of *channel_id* since *at*."""
    await db.execute(
        "UPDATE posts SET channel_id = ?, message_ids = ?, facts = ?, first_up_at = ?, "
        "state = ? WHERE id = ?",
        (channel_id, json.dumps(list(message_ids)), json.dumps(dict(facts)), _stored(at),
         PostState.UP.value, post_id))


async def shows(
    db: aiosqlite.Connection, post_id: int, *, facts: Mapping[str, Any],
    message_ids: Sequence[int],
) -> None:
    """Record that the issue *post_id*, edited, shows *facts* in *message_ids*."""
    await db.execute(
        "UPDATE posts SET facts = ?, message_ids = ? WHERE id = ?",
        (json.dumps(dict(facts)), json.dumps(list(message_ids)), post_id))


async def mark(
    db: aiosqlite.Connection, post_id: int, state: PostState,
    *, message_ids: Sequence[int] | None = None,
) -> None:
    """Record the issue *post_id* as in *state*, and, where given, the *message_ids* it now
    stands in."""
    await db.execute("UPDATE posts SET state = ? WHERE id = ?", (state.value, post_id))
    if message_ids is not None:
        await db.execute(
            "UPDATE posts SET message_ids = ? WHERE id = ?",
            (json.dumps(list(message_ids)), post_id))


async def gone(db: aiosqlite.Connection, post_id: int, *, left: Sequence[int]) -> None:
    """Record the issue *post_id* as deleted by somebody else, the messages *left* of it still
    standing."""
    await db.execute(
        "UPDATE posts SET state = ?, message_ids = ?, in_part = ? WHERE id = ?",
        (PostState.GONE.value, json.dumps(list(left)), bool(left), post_id))


async def put_last(db: aiosqlite.Connection, post_id: int) -> None:
    """Have the issue *post_id* count as the newest of all, unchanged."""
    await db.execute(
        "UPDATE posts SET id = (SELECT MAX(id) + 1 FROM posts) WHERE id = ?", (post_id,))


async def forget(db: aiosqlite.Connection, post_id: int) -> None:
    """Forget the issue *post_id*."""
    await db.execute("DELETE FROM posts WHERE id = ?", (post_id,))


async def message_ids(db: aiosqlite.Connection) -> frozenset[int]:
    """The ids of every message of every post recorded, whatever its state."""
    cursor = await db.execute("SELECT message_ids FROM posts")
    return frozenset(
        int(message) for row in await cursor.fetchall() for message in json.loads(row[0]))


async def forget_subjects(db: aiosqlite.Connection, subjects: Collection[str]) -> None:
    """Forget every issue of every post of *subjects*."""
    await db.executemany(
        "DELETE FROM posts WHERE subject = ?", [(subject,) for subject in subjects])


async def clear(db: aiosqlite.Connection) -> None:
    """Delete every post."""
    await db.execute("DELETE FROM posts")
