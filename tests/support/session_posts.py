"""Where a session's results table, or its cancelled line, is recorded as posted: the one place a
test seeds or reads that record, so that no test but those that pin the record itself names where
it is kept.
"""
from __future__ import annotations

import json
from collections.abc import Sequence
from typing import NamedTuple

import aiosqlite

from leaguebot.framework.db.database import get_connection


class SessionPost(NamedTuple):
    """The first message of a session's posting, every message it occupies (None where no list
    was recorded) and the channel it was posted in (None where none was recorded)."""

    message_id: int
    message_ids: list[int] | None
    channel_id: int | None


async def record_session_post(
    db: aiosqlite.Connection,
    round_id: int,
    division_id: int,
    session_type: str,
    message_id: int,
    *,
    message_ids: Sequence[int] | None = None,
    channel_id: int | None = None,
) -> None:
    """Record a session of a round, its results already seeded, as posted under *message_id*, in
    place of any posting recorded for it before; committing nothing."""
    cursor = await db.execute(
        "INSERT INTO session_results_posts (round_id, division_id, session_type, "
        "results_message_id, results_message_ids, results_message_channel_id) "
        "SELECT round_id, division_id, session_type, ?, ?, ? FROM session_results "
        "WHERE round_id = ? AND division_id = ? AND session_type = ? "
        "ON CONFLICT(round_id, session_type) DO UPDATE SET "
        "results_message_id = excluded.results_message_id, "
        "results_message_ids = excluded.results_message_ids, "
        "results_message_channel_id = excluded.results_message_channel_id",
        (message_id, None if message_ids is None else json.dumps(list(message_ids)), channel_id,
         round_id, division_id, session_type),
    )
    assert cursor.rowcount == 1, f"round {round_id} has no {session_type} to record a posting of"


async def record_session_posts_in(
    db: aiosqlite.Connection, division_id: int, channel_id: int
) -> None:
    """Record every session posting of a division as made in *channel_id*; committing nothing."""
    await db.execute(
        "UPDATE session_results_posts SET results_message_channel_id = ? WHERE division_id = ?",
        (channel_id, division_id),
    )


async def forget_session_posts(db: aiosqlite.Connection) -> None:
    """Drop the record of every session posting, of every round; committing nothing."""
    await db.execute("DELETE FROM session_results_posts")


async def session_post(db_path: str, round_id: int, session_type: str) -> SessionPost | None:
    """What is recorded of a session's posting, or None where nothing is."""
    async with get_connection(db_path) as db:
        row = await (await db.execute(
            "SELECT results_message_id, results_message_ids, results_message_channel_id "
            "FROM session_results_posts WHERE round_id = ? AND session_type = ?",
            (round_id, session_type),
        )).fetchone()
    if row is None:
        return None
    ids = row["results_message_ids"]
    return SessionPost(
        row["results_message_id"], None if ids is None else json.loads(ids),
        row["results_message_channel_id"],
    )
